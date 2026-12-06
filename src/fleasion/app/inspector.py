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

from fleasion.cache import asset_import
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
            asset_import.IMPORT_NAME_FILTER,
        )
        if paths:
            self.import_paths(paths)

    def import_paths(self, paths: Iterable[str]) -> int:
        """Import files or directories into the session cache and refresh.

        Directories are scanned recursively. Returns the number of files that
        were imported successfully.
        """
        result = asset_import.import_paths(
            self._cache_manager, [Path(raw).expanduser() for raw in paths]
        )
        if result.imported:
            self._tab.reload_assets()
        log_buffer.log('Inspector', f'Imported {result.imported} file(s)')

        if result.failures and not result.imported:
            QMessageBox.warning(
                self,
                tr('inspector.import_failed_title'),
                tr('inspector.import_failed_body', names=', '.join(result.failures[:10])),
            )
        return result.imported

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
