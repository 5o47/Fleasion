# Fleasion restoration — legitimate subset (2026-12)

This document records a scoped restoration of Fleasion. The goal was **not** to
re-enable Roblox traffic interception, which Roblox has patched and which is
out of scope. It was to verify the project's true state, then make the parts
that do not depend on interception usable and tested on their own.

Everything below is grounded in the repository as it stands and in test runs
performed in this environment (Python 3.15.0b4, PySide6 6.12, a freshly built
`libfleasion`). Where something was not or could not be verified here, it says
so.

## 1. Headline finding: the codebase is not broken as code

The repository builds, imports and tests cleanly. A full `pytest` run before any
change:

```
3123 passed, 52 skipped, 1 failed  (186.55s)
```

The single failure is cosmetic and environment-dependent: a one-pixel font
metric assertion in `tests/test_modifications_localization_layout.py` for the
Russian translation (`assert 121 < 120`) under the offscreen Qt platform. It is
not a functional defect and is unrelated to this work.

What is actually "broken" is narrower than the codebase: the **live
asset-replacement path**. That path works by running a local proxy against
Roblox's connections and recovering TLS session secrets from the running
Roblox process's memory (`src/fleasion/proxy/**`, `src/fleasion/proxy/splice*`,
`libfleasion`'s `keyscan`/`tls`). Roblox patched the client so this no longer
functions, and re-defeating that protection is deliberately **not** attempted
here.

## 2. Feature inventory and compatibility matrix

Classification:

- **Legitimate / standalone** — operates on local files or local config; no
  interception, no process-memory access, no live Roblox traffic.
- **Interception-dependent** — only meaningful while Fleasion can intercept and
  decrypt Roblox traffic. Out of scope; left in place but non-functional
  against the current client.
- **Infrastructure** — app shell, config, i18n, theming, packaging.

| Subsystem / feature | Key paths | Class | State |
| --- | --- | --- | --- |
| Asset cache **parsing & preview** (mesh, texture, audio, animation, model, font, JSON, rbxm) | `src/fleasion/cache/` (`rbxm_parser`, `mesh_processing`, `mesh_rig`, `audio_player`, `animation_viewer`, `font_viewer`, `obj_viewer`, `preview_loaders`, `roblox_document`) | Legitimate | **Works. Tested.** |
| Asset **export / conversion** (OBJ, PNG, OGG, rbxmx, GLB, KTX2) | `cache/cache_manager.py`, `cache/tools/**` (`solidmodel_converter`, `ktx_to_png`, `image_to_ktx2`, `rgba_ktx2`, `orm_compositor`) | Legitimate | **Works. Tested.** |
| **Standalone Asset Inspector** (new) | `src/fleasion/app/inspector.py` | Legitimate | **New. Works. Tested.** |
| Configuration & **profiles**, import/export JSON | `src/fleasion/config/**` | Infrastructure | Works. Tested. |
| **Localization** (16 languages) | `src/fleasion/localization.py`, `src/fleasion/translations/**` | Infrastructure | Works. Tested. |
| Theme / appearance ("Glass") | `src/fleasion/gui/glass/**`, `gui/theme.py` | Infrastructure | Works (tested headless; frameless chrome not exercised here). |
| PreJsons community preset **downloader** | `src/fleasion/prejsons/**` | Legitimate* | Downloader works; the presets it fetches describe asset replacements, which need interception to apply. |
| Replacer rules UI (build/edit/save rules) | `gui/replacer_config.py` | Infrastructure | UI works; applying rules live needs interception. |
| **Live asset replacement / removal / redirect** | `proxy/addons/` (`cache_scraper`, `texture_stripper`), `proxy/asset_*`, `proxy/master.py` | Interception-dependent | Out of scope; non-functional vs current Roblox. |
| Local **proxy / TLS splice / key scan** | `proxy/server.py`, `proxy/splice*.py`, `proxy/h2_transport.py`, `libfleasion/keyscan`, `libfleasion/tls` | Interception-dependent | Out of scope. |
| Custom FastFlags, texture stripper, username / profile-picture spoofers | `proxy/addons/custom_fflags.py`, `texture_stripper.py`, `username_spoofer.py`, `profile_picture_spoofer.py` | Interception-dependent | Out of scope. |
| Subplace joiner, Account Manager "follow into server" | `gui/subplace_joiner_tab.py`, `gui/rando_stuff_tab.py` | Interception-dependent | Out of scope. |
| Roblox launch / env-proxy lifecycle, hosts-file mode, platform helpers | `app/roblox_launch.py`, `proxy/env_lifecycle.py`, `app/elevation.py`, `*_proxy_helper_daemon.py` | Interception-dependent | Out of scope. |

\* PreJsons is a generic JSON downloader; only the *use* of a preset depends on
interception.

The app already anticipates running without a working proxy: a
`proxy_features_enabled` setting and the `_proxy_required` / `_env_proxy_required`
gates in `gui/replacer_config.py` disable the interception surfaces while
leaving the rest of the UI intact. On macOS without the (dormant) Rosemary beta,
`ConfigManager` forces `proxy_features_enabled` off automatically.

## 3. What was changed in this restoration

Small, additive, and confined to the legitimate subset. No interception code was
modified.

1. **New: standalone Asset Inspector** — `src/fleasion/app/inspector.py`.
   A proxy-free window that reuses the existing `CacheViewerTab` with no scraper
   and `set_proxy_features_enabled(False)`. It can open files/folders the user
   already has (`.mesh`, `.rbxm/.rbxmx/.model`, images, `.ogg/.mp3/.wav/.flac`,
   `.ktx/.ktx2`), parse and preview them, and export via the existing tooling.
   Imports land in a per-session temporary cache dir that is deleted on close,
   so the real scraper cache is never touched.

2. **`CacheManager` cache-dir override** — `src/fleasion/cache/cache_manager.py`.
   `__init__` gained an optional keyword-only `cache_dir: Path | None`
   (default unchanged). Used by the inspector for its throwaway session cache.

3. **`CacheViewerTab.reload_assets()`** — `src/fleasion/cache/cache_viewer.py`.
   A thin public wrapper over the existing refresh, so the inspector can
   repopulate after import without touching private methods.

4. **CLI + entry wiring** — `src/fleasion/app/cli.py` (`--inspect [PATH ...]`) and
   `src/fleasion/__main__.py` (an early branch that launches the inspector
   *without* importing the proxy-backed app core).

5. **Localization** — added `inspector.*` strings to English
   (`translations/en.py`) and genuine translations to all 15 other catalogs, so
   the catalog-parity test and placeholder/markup/newline checks still pass.

6. **Tests** — `tests/test_asset_inspector.py` (6 tests): proxy-free
   construction, file import + type classification, recursive directory import,
   session-cache isolation and cleanup, unique IDs for duplicate filenames, and
   `--inspect` CLI routing.

## 4. Root cause of the original "it doesn't work"

- **Confirmed:** the live-replacement path depends on intercepting and
  decrypting Roblox traffic; Roblox changed the client so that path no longer
  works. See the repository's own notes in `docs/research/` and the README's
  patched-status notice.
- **Confirmed:** this is a *capability* break, not a build/runtime break. The
  code itself compiles, imports and passes its tests here.
- **Not addressed by design:** restoring interception would mean defeating the
  protection Roblox added. Out of scope.

## 5. Build, install and run

Requires Python 3.15 and `uv`.

```bash
uv sync
```

Linux needs Qt runtime libraries for the GUI, e.g. on Debian/Ubuntu:

```bash
sudo apt-get install -y libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libportaudio2
```

Run the standalone Asset Inspector (no proxy, no elevation):

```bash
uv run fleasion --inspect
```

Or open specific files/folders directly:

```bash
uv run fleasion --inspect /path/to/asset.mesh /path/to/textures/
```

Inside the window, use **File ▸ Open Files…** to add more. Select an asset to
preview it; use the existing export controls to save conversions.

## 6. Verification

```bash
# Inspector + the legitimate parsing/preview/config/i18n core
uv run pytest tests/test_asset_inspector.py \
  tests/test_cache_manager_export.py tests/test_cache_viewer_metadata.py \
  tests/test_mesh_processing.py tests/test_rbxm_cframe_orientation.py \
  tests/test_audio_player.py tests/test_config_manager.py \
  tests/test_localization.py

# Lint + strict types for the changed code
uv run ruff check src/fleasion
uv run pyright src/fleasion/app/inspector.py src/fleasion/cache/cache_manager.py
```

Headless environments must set `QT_QPA_PLATFORM=offscreen`.

Results observed here: the inspector suite passes 6/6; the legitimate-core
subset passes 274/274; localization passes 46/46; ruff and strict pyright report
no errors on the changed files.

## 7. Known limitations

- **Live asset replacement remains non-functional** and is intentionally not
  restored. The Replacer/Proxy/Scraper/Modifications/Subplace tabs of the full
  dashboard still depend on interception.
- The inspector imports Roblox **asset payloads**, not Roblox's on-disk
  `rbx-storage` cache database format. Opening that DB directly is not
  implemented.
- `.obj` is an export target, not an import/preview format.
- Frameless "Glass" chrome and native packaging (PyInstaller specs for
  Windows/macOS/Linux) were **not** exercised in this Linux headless
  environment; only importable/testable behavior was verified.
- The inspector applies the themed palette but does not enable frameless Glass,
  for cross-platform robustness.
