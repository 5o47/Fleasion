# Fleasion restoration & status audit (2026-12)

This document audits the **whole** original Fleasion application, module by
module, and records what is functional, what was integrated, and what is
blocked. The objective is the closest complete, functional restoration of the
original application that is legitimately possible — **not** a separate
replacement tool, and **not** any re-enabling of Roblox traffic interception,
process-memory secret extraction, or protection bypasses.

All statuses are grounded in the repository as it stands and in test runs in
this environment (Python 3.15.0b4, PySide6 6.12, freshly built `libfleasion`).
Where a status rests on code inspection rather than an executed test, it says
so.

## 1. Key finding — the original application is intact and runs

The repository **is** the full original application; no major module has been
removed or gutted. Verified empirically by building the real dashboard
(`ReplacerConfigWindow`) headless with interception disabled
(`proxy_features_enabled = False`), which is the real-world state today:

- All **7 original dashboard tabs** build: Replacer, Scraper (Cache Viewer),
  Modifications, Subplace Joiner, Miscellaneous, Proxy, Settings.
- The Cache Viewer tab is **created, reachable (enabled) and functional**
  offline — storing an asset through the real dashboard's cache manager made it
  appear in the viewer (`list_assets=1, table_rows=1`).
- Settings, Miscellaneous (account tools), Subplace Joiner, config/profiles,
  converters, localization and theming all construct and operate.

A full `pytest` run (before any change) was **3123 passed, 52 skipped,
1 failed**; the lone failure is a cosmetic 1-pixel font-metric assertion for
the Russian layout under offscreen Qt (`test_translated_buttons…[ru]`), not a
functional defect.

So "restoration" here does **not** mean rebuilding removed modules — they exist
and work. It means: (a) verifying each module's real state, (b) making the
legitimate modules fully usable while interception is dead, and (c) documenting
exactly what is blocked and why.

## 2. What is genuinely non-functional, and why

The live asset-replacement capability depends on intercepting Roblox's TLS
traffic and recovering session keys from the running client's memory
(`proxy/**`, `proxy/splice*`, `libfleasion` `keyscan`/`tls`). Roblox patched the
client, so that path no longer works. Re-defeating that protection is **out of
scope and not attempted.** Every feature whose only mechanism is interception
is therefore BLOCKED, and the supported alternative (where one exists) is noted.

## 3. Changes made in this restoration

Additive, confined to the legitimate subset; **no interception code touched.**

1. **Integrated local-file import into the real Cache Viewer** — new
   **Import Files…** button in `CacheViewerTab` (`cache/cache_viewer.py`),
   wired to a shared helper. This appears in the **original dashboard's**
   Scraper/Cache Viewer tab, so users can preview/convert/export Roblox asset
   files they already have even though the scraper can't capture new ones.
2. **Shared import helper** — `cache/asset_import.py` (extension→type mapping,
   recursive directory import, unique-id handling, payload-sniffing fallback).
3. **`CacheManager` cache-dir override** and **`CacheViewerTab.reload_assets()`**
   — small, backward-compatible seams used by the helper and the inspector.
4. **Standalone Asset Inspector** (additional feature) — `app/inspector.py`,
   `fleasion --inspect [PATH ...]`: the same viewer in a proxy-free window with
   a session-isolated temp cache. Now reuses the shared helper.
5. **Localization** — new `inspector.*` and `ui.cache.cache_viewer.import_*`
   strings in English plus genuine translations in all 15 other catalogs.
6. **Tests** — `tests/test_asset_inspector.py` (6) and
   `tests/test_cache_viewer_import.py` (5: helper unit tests + the real Cache
   Viewer button importing local files).

## 4. Feature-by-feature restoration checklist

Status vocabulary: **RESTORED** (works through supported means — either already
functional, or made usable here), **PARTIALLY RESTORED** (core works; part
depends on interception), **BLOCKED** (only mechanism is interception; not
restored by design), **NOT RESTORED** (would need work not yet done).

### Legitimate modules

| Feature | Status | Supported path / change | Evidence |
| --- | --- | --- | --- |
| Dashboard shell + all 7 tabs | RESTORED | Unchanged; builds offline | Headless dashboard audit |
| Cache Viewer (browse/inspect) | RESTORED | Unchanged; reachable offline | Headless audit, `list_assets` |
| Asset preview: mesh, image, audio, animation, font, rbxm, JSON | RESTORED | Unchanged | `test_mesh_processing`, `test_audio_player`, `test_rbxm_cframe_orientation`, `test_animation_*`, `test_font_utils`, `test_json_preview_decoding` (274 passing) |
| Export / conversion: OBJ, PNG, OGG, rbxmx, GLB, KTX2 | RESTORED | Unchanged | `test_cache_manager_export`, `test_ktx_to_png`, `test_image_to_ktx2`, `test_csg_mesh`, `test_animation_conversion` |
| **Load Asset by ID** (download public assets) | RESTORED | Supported public API `assetdelivery.roblox.com` via `requests`; proxy not required | Code inspection of `AssetLoaderThread` (direct HTTPS, scraper optional) |
| **Import local asset files** (new) | RESTORED | New Import Files button + `asset_import` helper | `test_cache_viewer_import` (5) |
| Standalone Asset Inspector (new, additional) | RESTORED | `fleasion --inspect` | `test_asset_inspector` (6) |
| Configuration, profiles, JSON import/export | RESTORED | Unchanged | `test_config_manager`, `test_config_paths_stable`, `test_config_folder_watcher` |
| Localization (16 languages) | RESTORED | Unchanged + new strings | `test_localization` (46) |
| Theme / appearance | RESTORED | Unchanged (frameless Glass not exercised headless) | `test_appearance`, dashboard audit |
| Settings tab | RESTORED | Unchanged; builds offline | Headless audit |
| Tray, single-instance, run-on-boot, updater | RESTORED | Unchanged infrastructure | Full suite |
| Replacer rule editor (build/edit/save/profiles) | PARTIALLY RESTORED | UI + persistence work; **applying rules live is BLOCKED** | Dashboard audit; apply path needs proxy |
| PreJsons community presets | PARTIALLY RESTORED | Downloading presets works; **applying them is BLOCKED** | `prejsons` is a plain downloader |
| Custom FastFlags | PARTIALLY RESTORED | Allowlisted local-file presets work; **live ClientSettings merge is BLOCKED** | README + `proxy/addons/custom_fflags.py` |
| Account tools (Miscellaneous) | PARTIALLY RESTORED | Listing via public APIs builds; **follow-into-server / join is BLOCKED** | Dashboard audit |

### Interception-dependent modules (BLOCKED by design)

| Feature | Status | Supported alternative |
| --- | --- | --- |
| Live asset replacement / removal / redirect | BLOCKED | Inspect/convert locally via Cache Viewer; no live swap |
| Local proxy, TLS splice, key scanning | BLOCKED | None (this is the patched mechanism) |
| Cache scraper (auto-capture during play) | BLOCKED | **Load Asset by ID** and **Import Files** populate the Cache Viewer instead |
| Texture stripper | BLOCKED | None |
| Username / profile-picture spoofers | BLOCKED | None |
| Subplace joiner (proxy-assisted) | BLOCKED | None |
| Roblox launch via env-proxy / hosts mode / platform helpers | BLOCKED | Roblox still launches normally; interception simply does not attach |

No original module was **removed** to achieve this; blocked modules remain in
the app and fail safe (the dashboard already gates them behind
`proxy_features_enabled` and the `_proxy_required` / `_env_proxy_required`
wrappers).

## 5. Module dependency notes

- `cache/` (viewer, parsers, converters, `asset_import`) depends only on config
  and `libfleasion.spring`-free code — **no dependency on the proxy or
  `keyscan`**. Verified: `cache/`, `config/`, `prejsons/` import no
  `libfleasion` keyscan/TLS symbols.
- `CacheViewerTab` takes an **optional** `cache_scraper`; with `None` it is a
  pure local parser/previewer. The dashboard passes the scraper; the inspector
  passes `None`.
- `AssetLoaderThread` ("Load Asset by ID") uses a direct `requests` session to
  public Roblox endpoints; `cache_scraper` is optional and only adds
  place-id/auth retries for private assets.
- `ProxyMaster` is always constructed but only `.start()` binds/scans; with
  interception off it stays dormant and the dashboard still builds every tab.

## 6. Build, install, run

Python 3.15 + `uv`:

```bash
uv sync
# Linux GUI runtime libs (Debian/Ubuntu):
sudo apt-get install -y libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libportaudio2
```

- Full application (original dashboard): `uv run fleasion`
  - Open the **Scraper / Cache Viewer** tab → **Load Asset…** (by ID, supported
    API) or **Import Files…** (local files) → preview/convert/export.
- Standalone inspector (additional): `uv run fleasion --inspect [PATH ...]`

Headless runs need `QT_QPA_PLATFORM=offscreen`.

## 7. Verification

```bash
uv run pytest tests/test_cache_viewer_import.py tests/test_asset_inspector.py \
  tests/test_cache_manager_export.py tests/test_mesh_processing.py \
  tests/test_config_manager.py tests/test_localization.py
uv run ruff check src/fleasion
uv run pyright src/fleasion/cache/asset_import.py src/fleasion/cache/cache_viewer.py \
  src/fleasion/app/inspector.py
```

Observed here: new import/inspector suites pass 11/11; legitimate-core subset
274/274; localization 46/46; ruff and strict pyright clean on changed files.

## 8. Known limitations

- Interception-dependent features (section 4) remain non-functional by design.
- "Load Asset by ID" and live name resolution require outbound network to
  Roblox's public APIs; they are verified by code inspection, not by live
  download in this sandbox.
- Frameless "Glass" chrome and native packaging (PyInstaller) were not
  exercised in this Linux headless environment.
- The importer handles Roblox asset **payloads**, not Roblox's on-disk
  `rbx-storage` database format.
