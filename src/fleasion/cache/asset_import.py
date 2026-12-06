"""Import local Roblox asset files into a cache manager for preview and export.

This is a proxy-free, supported-interface helper: it reads files the user
already has on disk and stores them through the normal cache manager so the
existing preview, conversion and export tooling can act on them. It performs no
traffic interception and no process-memory access.

It is shared by the dashboard's Cache Viewer tab and the standalone asset
inspector, so both import local files the same way.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from fleasion.cache.cache_manager import CacheManager

log = logging.getLogger(__name__)

# File extension -> Roblox asset type id. Unlisted extensions fall back to the
# generic type and let the cache manager's payload sniffing reclassify image,
# mesh, audio and JSON data automatically
EXTENSION_TYPES: dict[str, int] = {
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
GENERIC_ASSET_TYPE = 0

# Qt file-dialog name filter listing every payload the importer understands
IMPORT_NAME_FILTER = (
    'Roblox assets (*.mesh *.rbxm *.rbxmx *.model '
    '*.png *.jpg *.jpeg *.webp *.ktx *.ktx2 *.tga '
    '*.ogg *.mp3 *.wav *.flac);;All files (*)'
)


class ImportResult(NamedTuple):
    """Outcome of an import batch."""

    imported: int
    failures: list[str]


def guess_asset_type(path: Path) -> int:
    """Return the Roblox asset type id implied by a file's extension."""
    return EXTENSION_TYPES.get(path.suffix.lower(), GENERIC_ASSET_TYPE)


def _existing_keys(cache_manager: CacheManager) -> set[str]:
    return {f'{asset["type"]}_{asset["id"]}' for asset in cache_manager.list_assets()}


def _expand(paths: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(sorted(child for child in path.rglob('*') if child.is_file()))
        elif path.is_file():
            files.append(path)
        else:
            log.warning('Skipping missing path: %s', path)
    return files


def import_paths(cache_manager: CacheManager, paths: Iterable[Path]) -> ImportResult:
    """Import files (and directories, recursively) into the cache manager.

    Parameters
    ----------
    cache_manager
        The cache manager that stores and later serves the assets.
    paths
        Files or directories to import.

    Returns
    -------
    ImportResult
        The number of files stored and the names of any that failed.
    """
    used_keys = _existing_keys(cache_manager)
    imported = 0
    failures: list[str] = []

    for file_path in _expand(paths):
        try:
            data = file_path.read_bytes()
        except OSError as exc:
            log.warning('Could not read %s: %s', file_path, exc)
            failures.append(file_path.name)
            continue
        if not data:
            failures.append(file_path.name)
            continue

        asset_type = guess_asset_type(file_path)
        asset_id = _unique_id(file_path.stem or 'asset', asset_type, used_keys)
        if cache_manager.store_asset(
            asset_id,
            asset_type,
            data,
            url=file_path.as_uri(),
            metadata={'source_name': file_path.name},
        ):
            used_keys.add(f'{asset_type}_{asset_id}')
            imported += 1
        else:
            failures.append(file_path.name)

    return ImportResult(imported, failures)


def _unique_id(stem: str, asset_type: int, used_keys: set[str]) -> str:
    candidate = stem
    suffix = 1
    while f'{asset_type}_{candidate}' in used_keys:
        candidate = f'{stem}_{suffix}'
        suffix += 1
    return candidate
