"""Standalone Roblox asset inspector.

This is a proxy-free entry point into Fleasion's asset parsing, preview and
export tooling. It reuses :class:`~fleasion.cache.cache_viewer.CacheViewerTab`
without constructing any proxy, interception or memory-scanning machinery, so
it works purely on local files the user already has: Roblox mesh, texture,
audio, animation, model and font payloads.

It exists because the live asset-replacement path depends on intercepting
Roblox's protected traffic, which Fleasion no longer does. The parsing and
preview code, by contrast, is self-contained and keeps working. This window
exposes that legitimate half as a usable tool on its own.
"""

from __future__ import annotations

import contextlib
import logging
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, cast

from PySide6.QtGui import QAction, QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMessageBox,
)

from fleasion.cache.cache_manager import CacheManager
from fleasion.cache.cache_viewer import CacheViewerTab
from fleasion.config.manager import ConfigManager, SettingsLoadError
from fleasion.gui import glass
from fleasion.gui.theme import ThemeManager
from fleasion.localization import apply_language_direction, set_language, tr
from fleasion.utils import APP_NAME, get_icon_path, log_buffer
from fleasion.widgets.style import ButtonOrderStyle

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

log = logging.getLogger(__name__)

# File extension -> Roblox asset type id. Unlisted extensions fall back to the
# generic type and let the cache manager's payload sniffing reclassify image,
# mesh, audio and JSON data automatically
_EXTENSION_TYPES: dict[str, int] = {
    '.png': 1,
    '.jpg': 1,
    '.jpeg': 1,
    '.webp': 1,
    '.ktx': 1,
    '.ktx2': 1,
    '.tga': 1,
    '.ogg': 3,
    '.mp3': 3,
    '.wav': 3,
    '.flac': 3,
    '.mesh': 4,
    '.rbxm': 10,
    '.rbxmx': 10,
    '.model': 10,
}
_GENERIC_ASSET_TYPE = 0

# Dialog filter listing every payload the inspector can import
_IMPORT_FILTER = (
    'Roblox assets (*.mesh *.rbxm *.rbxmx *.model '
    '*.png *.jpg *.jpeg *.webp *.ktx *.ktx2 *.tga '
    '*.ogg *.mp3 *.wav *.flac);;All files (*)'
)


class AssetInspectorWindow(QMainWindow):
    """A proxy-free window hosting the cache and asset viewer.

    Parameters
    ----------
    config_manager
        The loaded configuration, used for appearance and preview preferences.
    """

    def __init__(self, config_manager: ConfigManager) -> None:
        super().__init__()
        self._config_manager = config_manager

        # A per-session cache directory keeps imported files out of the real
        # scraper cache and is removed when the inspector exits
        self._session_dir = tempfile.TemporaryDirectory(prefix='fleasion-inspect-')
        cache_dir = Path(self._session_dir.name) / 'Cache'
        # ConfigManager exposes export_naming as a read-only property, which the
        # CacheManager export protocol cannot express; cast as the proxy core does
        cache_manager_factory = cast('Callable[..., CacheManager]', CacheManager)
        self._cache_manager = cache_manager_factory(
            config_manager=config_manager, cache_dir=cache_dir
        )

        self._used_asset_ids: set[str] = set()

        self.setWindowTitle(tr('inspector.window_title'))
        if icon_path := get_icon_path():
            self.setWindowIcon(QIcon(str(icon_path)))

        # The viewer runs with no scraper and with proxy features disabled: it
        # can parse, preview and export, but offers no interception controls
        self._tab = CacheViewerTab(
            self._cache_manager,
            cache_scraper=None,
            config_manager=config_manager,
            show_preview_title=True,
        )
        self._tab.set_proxy_features_enabled(False)
        self.setCentralWidget(self._tab)

        self._build_menu()
        self.resize(1100, 720)

    @property
    def cache_manager(self) -> CacheManager:
        """The session-local cache manager backing the viewer."""
        return self._cache_manager

    @property
    def tab(self) -> CacheViewerTab:
        """The hosted cache and asset viewer widget."""
        return self._tab

    @property
    def session_cache_dir(self) -> Path:
        """The throwaway directory holding imported files for this session."""
        return self._cache_manager.cache_dir

    def _build_menu(self) -> None:
        menu = self.menuBar().addMenu(tr('inspector.menu_file'))

        open_action = QAction(tr('inspector.open_files'), self)
        open_action.triggered.connect(self._prompt_open_files)
        menu.addAction(open_action)

        menu.addSeparator()

        quit_action = QAction(tr('inspector.quit'), self)
        quit_action.triggered.connect(self.close)
        menu.addAction(quit_action)

    def _prompt_open_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            tr('inspector.open_files'),
            '',
            _IMPORT_FILTER,
        )
        if paths:
            self.import_paths(paths)

    def import_paths(self, paths: Iterable[str]) -> int:
        """Import files or directories into the session cache and refresh.

        Directories are scanned recursively. Returns the number of files that
        were imported successfully.
        """
        files: list[Path] = []
        for raw in paths:
            path = Path(raw).expanduser()
            if path.is_dir():
                files.extend(sorted(p for p in path.rglob('*') if p.is_file()))
            elif path.is_file():
                files.append(path)
            else:
                log.warning('Skipping missing path: %s', path)

        imported = 0
        failures: list[str] = []
        for file_path in files:
            if self._import_one(file_path):
                imported += 1
            else:
                failures.append(file_path.name)

        if imported:
            self._tab.reload_assets()
        log_buffer.log('Inspector', f'Imported {imported}/{len(files)} file(s)')

        if failures and not imported:
            QMessageBox.warning(
                self,
                tr('inspector.import_failed_title'),
                tr('inspector.import_failed_body', names=', '.join(failures[:10])),
            )
        return imported

    def _import_one(self, file_path: Path) -> bool:
        try:
            data = file_path.read_bytes()
        except OSError as exc:
            log.warning('Could not read %s: %s', file_path, exc)
            return False
        if not data:
            return False

        asset_type = _EXTENSION_TYPES.get(file_path.suffix.lower(), _GENERIC_ASSET_TYPE)
        asset_id = self._unique_asset_id(file_path.stem or 'asset')
        return self._cache_manager.store_asset(
            asset_id,
            asset_type,
            data,
            url=file_path.as_uri(),
            metadata={'source_name': file_path.name},
        )

    def _unique_asset_id(self, stem: str) -> str:
        candidate = stem
        suffix = 1
        while candidate in self._used_asset_ids:
            candidate = f'{stem}_{suffix}'
            suffix += 1
        self._used_asset_ids.add(candidate)
        return candidate

    def closeEvent(self, event: QCloseEvent) -> None:  # ruff: ignore[invalid-function-name] - Qt override
        with contextlib.suppress(Exception):
            self._tab.shutdown()
        self._session_dir.cleanup()
        super().closeEvent(event)


def _load_config() -> ConfigManager | None:
    """Load settings without ever rewriting a corrupt file.

    Returns ``None`` when existing settings are unreadable, after telling the
    user, so the caller can exit cleanly instead of destroying saved data.
    """
    try:
        return ConfigManager()
    except SettingsLoadError as error:
        log.warning('Settings could not be loaded: %s', error)
        QMessageBox.critical(
            None,
            tr('app.settings_load_failed.title'),
            tr('inspector.settings_unreadable', path=str(error.path)),
        )
        return None


def run_asset_inspector(paths: Iterable[str] = ()) -> int:
    """Launch the standalone asset inspector and run until the window closes.

    Parameters
    ----------
    paths
        Optional files or directories to import on startup.

    Returns
    -------
    int
        A process exit code.
    """
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication(sys.argv)

    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setStyle(ButtonOrderStyle(app.style().objectName()))
    if icon_path := get_icon_path():
        app.setWindowIcon(QIcon(str(icon_path)))

    config_manager = _load_config()
    if config_manager is None:
        return 1
    set_language(config_manager.language)
    apply_language_direction(app)

    # Apply the configured palette/appearance. Glass (frameless) chrome is left
    # off here for robustness across platforms; the inspector is a plain window
    ThemeManager.apply_from_config(config_manager)
    glass.theme.configure(config_manager)

    window = AssetInspectorWindow(config_manager)
    if paths:
        window.import_paths(paths)
    window.show()

    log_buffer.log('Inspector', 'Standalone asset inspector started')
    return app.exec()
