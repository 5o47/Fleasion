"""Local-file import in the dashboard Cache Viewer and the shared helper."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog

from fleasion.cache import asset_import, cache_manager as cache_manager_module
from fleasion.cache.cache_manager import CacheManager
from fleasion.cache.cache_viewer import CacheViewerTab

MESH_PAYLOAD = b'version 1.00\n0\n[0,0,0][0,1,0][0,0,0][1,0,0][0,1,0][1,0,0]'
PNG_PAYLOAD = b'\x89PNG\r\n\x1a\n' + (b'\x00' * 24)
OGG_PAYLOAD = b'OggS\x00\x02' + (b'\x00' * 32)


@pytest.fixture
def qt_app() -> QApplication:
    app = QApplication.instance()
    return cast('QApplication', app) if app is not None else QApplication([])


def _manager(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CacheManager:
    monkeypatch.setattr(cache_manager_module, 'CONFIG_DIR', tmp_path)
    return CacheManager(cache_dir=tmp_path / 'cache')


def _write(directory: Path, name: str, data: bytes) -> Path:
    path = directory / name
    path.write_bytes(data)
    return path


# --- shared helper --------------------------------------------------------


def test_helper_classifies_payloads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    manager = _manager(tmp_path, monkeypatch)
    files = [
        _write(tmp_path, 'hat.mesh', MESH_PAYLOAD),
        _write(tmp_path, 'decal.png', PNG_PAYLOAD),
        _write(tmp_path, 'sound.ogg', OGG_PAYLOAD),
    ]
    result = asset_import.import_paths(manager, files)
    assert result.imported == 3
    assert result.failures == []
    names = {a['type_name'] for a in manager.list_assets()}
    assert {'Mesh', 'Image', 'Audio'} <= names


def test_helper_recurses_dirs_and_dedupes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = _manager(tmp_path, monkeypatch)
    nested = tmp_path / 'pack' / 'sub'
    nested.mkdir(parents=True)
    _write(tmp_path / 'pack', 'icon.png', PNG_PAYLOAD)
    _write(nested, 'icon.png', PNG_PAYLOAD)  # same stem+type -> must get unique id
    result = asset_import.import_paths(manager, [tmp_path / 'pack'])
    assert result.imported == 2
    ids = {a['id'] for a in manager.list_assets()}
    assert len(ids) == 2


def test_helper_reports_empty_file_as_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = _manager(tmp_path, monkeypatch)
    empty = _write(tmp_path, 'blank.png', b'')
    result = asset_import.import_paths(manager, [empty])
    assert result.imported == 0
    assert result.failures == ['blank.png']


# --- dashboard tab integration -------------------------------------------


def _build_tab(manager: CacheManager, qt_app: QApplication) -> CacheViewerTab:
    tab = CacheViewerTab(manager, cache_scraper=None, defer_setup=True)
    for _ in tab.build_ui():
        qt_app.processEvents()
    return tab


def test_cache_viewer_button_imports_local_files(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = _manager(tmp_path, monkeypatch)
    tab = _build_tab(manager, qt_app)
    try:
        mesh = _write(tmp_path, 'model.mesh', MESH_PAYLOAD)
        image = _write(tmp_path, 'tex.png', PNG_PAYLOAD)

        # Drive the real button handler; stub only the file picker
        def _pick(*_a: object, **_k: object) -> tuple[list[str], str]:
            return [str(mesh), str(image)], ''

        monkeypatch.setattr(QFileDialog, 'getOpenFileNames', staticmethod(_pick))
        tab._prompt_import_local_files()  # pyright: ignore[reportPrivateUsage]
        for _ in range(30):
            qt_app.processEvents()

        assert len(manager.list_assets()) == 2
        assert tab.table.rowCount() == 2
    finally:
        tab.shutdown()


def test_cache_viewer_import_cancel_is_noop(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = _manager(tmp_path, monkeypatch)
    tab = _build_tab(manager, qt_app)
    try:
        def _pick_none(*_a: object, **_k: object) -> tuple[list[str], str]:
            return [], ''

        monkeypatch.setattr(QFileDialog, 'getOpenFileNames', staticmethod(_pick_none))
        tab._prompt_import_local_files()  # pyright: ignore[reportPrivateUsage]
        for _ in range(5):
            qt_app.processEvents()
        assert manager.list_assets() == []
    finally:
        tab.shutdown()
