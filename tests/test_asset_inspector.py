"""Tests for the standalone, proxy-free asset inspector."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from PySide6.QtWidgets import QApplication

from fleasion.app.inspector import AssetInspectorWindow
from fleasion.config.manager import ConfigManager

# Minimal, well-formed payloads whose headers the cache manager sniffs
MESH_PAYLOAD = b'version 1.00\n0\n[0,0,0][0,1,0][0,0,0][1,0,0][0,1,0][1,0,0]'
PNG_PAYLOAD = b'\x89PNG\r\n\x1a\n' + (b'\x00' * 24)
OGG_PAYLOAD = b'OggS\x00\x02' + (b'\x00' * 32)


@pytest.fixture
def qt_app() -> QApplication:
    app = QApplication.instance()
    return cast('QApplication', app) if app is not None else QApplication([])


def _drive(app: QApplication, times: int = 50) -> None:
    for _ in range(times):
        app.processEvents()


def _write(directory: Path, name: str, data: bytes) -> Path:
    path = directory / name
    path.write_bytes(data)
    return path


def test_inspector_runs_without_a_proxy(qt_app: QApplication) -> None:
    window = AssetInspectorWindow(ConfigManager())
    try:
        # No scraper, no proxy: the viewer is purely a local parser/previewer
        assert window.tab.cache_scraper is None
    finally:
        window.close()


def test_inspector_imports_and_classifies_local_files(
    qt_app: QApplication, tmp_path: Path
) -> None:
    mesh = _write(tmp_path, 'hat.mesh', MESH_PAYLOAD)
    image = _write(tmp_path, 'decal.png', PNG_PAYLOAD)
    audio = _write(tmp_path, 'sound.ogg', OGG_PAYLOAD)

    window = AssetInspectorWindow(ConfigManager())
    try:
        imported = window.import_paths([str(mesh), str(image), str(audio)])
        assert imported == 3

        assets = window.cache_manager.list_assets()
        names = {a['type_name'] for a in assets}
        assert {'Mesh', 'Image', 'Audio'} <= names
        assert len(assets) == 3

        # The table renders the imported rows once the event loop runs
        _drive(qt_app)
        assert window.tab.table.rowCount() == 3
    finally:
        window.close()


def test_inspector_imports_a_directory_recursively(
    qt_app: QApplication, tmp_path: Path
) -> None:
    nested = tmp_path / 'pack' / 'sub'
    nested.mkdir(parents=True)
    _write(tmp_path / 'pack', 'a.png', PNG_PAYLOAD)
    _write(nested, 'b.ogg', OGG_PAYLOAD)

    window = AssetInspectorWindow(ConfigManager())
    try:
        imported = window.import_paths([str(tmp_path / 'pack')])
        assert imported == 2
    finally:
        window.close()


def test_inspector_session_cache_is_isolated_and_cleaned(qt_app: QApplication) -> None:
    window = AssetInspectorWindow(ConfigManager())
    cache_dir = window.session_cache_dir
    session_root = cache_dir.parent

    # The import cache lives in a throwaway directory, never the scraper cache
    assert session_root in cache_dir.parents
    assert cache_dir.exists()

    window.close()
    assert not session_root.exists()


def test_main_routes_inspect_flag_to_the_inspector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fleasion.__main__ as entry
    import fleasion.app.inspector as inspector

    captured: dict[str, list[str]] = {}

    def fake_run(paths: object = ()) -> int:
        captured['paths'] = list(cast('list[str]', paths))
        return 0

    monkeypatch.setattr(inspector, 'run_asset_inspector', fake_run)
    monkeypatch.setattr(entry.sys, 'argv', ['fleasion', '--inspect', 'a.mesh', 'b.png'])

    with pytest.raises(SystemExit) as exit_info:
        entry.main()

    assert exit_info.value.code == 0
    assert captured['paths'] == ['a.mesh', 'b.png']


def test_duplicate_filenames_get_unique_asset_ids(
    qt_app: QApplication, tmp_path: Path
) -> None:
    first = _write(tmp_path, 'icon.png', PNG_PAYLOAD)
    second_dir = tmp_path / 'other'
    second_dir.mkdir()
    second = _write(second_dir, 'icon.png', PNG_PAYLOAD)

    window = AssetInspectorWindow(ConfigManager())
    try:
        assert window.import_paths([str(first), str(second)]) == 2
        assets = window.cache_manager.list_assets()
        ids = {a['id'] for a in assets}
        assert len(ids) == 2
    finally:
        window.close()
