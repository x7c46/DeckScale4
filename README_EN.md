# DeckScale 4

<p align="center">
  <a href="README.md">简体中文</a> · <b>English</b>
</p>

> **Disclaimer:** **DeckScale 4** is an independent open-source project maintained by [x7c46](https://github.com/x7c46). It is not affiliated with or endorsed by AMD, Valve, or OptiScaler.

**DeckScale 4** is a multi-pipeline **Decky Loader** upscaling toolkit built for **Steam Deck & SteamOS**, enabling **AMD FSR 4.1.2** across four execution paths:
- **Windows / Proton games:** one-click **OptiScaler** + **AMD FSR 4.1.2 Lite** (INT8) replacing in-game FSR 2 / FSR 3.1 / DLSS / XeSS, with on-demand offline **REFramework** and **OptiPatcher**.
- **Unity games without upscalers (on-demand bridge):** detects 64-bit Unity 2019.4+ games and fetches [cdozdil/UnityUpscalerBridge](https://github.com/cdozdil/UnityUpscalerBridge) (GPL-3.0, 320 KB) on demand from GitHub Releases with per-game opt-in and `ForceTaa` toggles.
- **Luma UE coexistence:** automatically recognizes installed Luma mods (`*luma*.addon64` + ReShade), chains `ReShade64.dll`, and locks OptiScaler v10 safe keys (`LoadReShade=true`, `CreateD3D12DeviceForLuma=false`, `DontUseNTShared=true`).
- **Native Linux Vulkan recompilation games (Full edition):** runs **AMD FSR 4.1.2** natively without Proton via [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) across Steam Deck (`FSR4L-i8`) and AMD RDNA 2 / 3 / 4 GPUs.

---

## Highlights

1. **SteamOS Tactile Emerald 3-Tab UI:**
   - Single-line `DeckScale 4` header that merges subpage title + `Back` button (plus B-button back), reclaiming vertical space on Steam Deck's 800p screen.
   - Recessed 3-tab segmented bar (`Overview / Library / Settings`), sunken 2-column centered telemetry tray (`Pipeline` & `Upscaling`) with slender downward arrows, per-game RCAS sharpness slider, and concise non-truncating SteamOS Toasts (`FSR 4.1.2 Lite Active` / `DLSS → FSR4 · 640×360 → 1280×720 (Perf)`).
   - Live language switcher (`Auto / 简体中文 / English`), native SteamOS typography (`Motiva Sans` + `Noto Sans CJK SC`), and streamlined 4-step overlay sizing (`Small / Medium / Large / Max`).
2. **Real-Time Handle Monitoring & Handheld-Friendly Check Setup:**
   - Handle-aware ~3 s status tracker that switches to amber **Upscaler Off** when upscaling is disabled mid-game and returns to active green immediately when re-enabled.
   - Echoes exact conflicting launch-option tokens (`mako-run`, `lsfg`, `lsfg-vk`) plus a collapsible full launch-options preview.
   - Folds verbose Wine/Proton paths to `<GameDir>` on screen while keeping full raw paths in exported `~/Downloads/deckscale4-report-<appid>.txt` reports.
   - Built-in RDR2 Vulkan check, SteamOS `-dx12` launch-option audit, Luma chain & Unity Bridge verification.
3. **Schema v3 Compatibility Rule Engine (816 entries):**
   - Covers 681 main OptiScaler Wiki entries + 135 bridge/mod entries (Unity Bridge, Luma UE, 3rd-party mods), applying verified Linux proxy DLLs, stability INI rules, and per-game FSR 4 anti-flicker (`Non-Linear`) toggles automatically.
4. **Zero Background Polling + Auto Cache Cleanup:**
   - Strictly manual checks under *Settings*; edition-locked Full/Lite self-updater verifies SHA-256 and cleans older `~/Downloads` ZIPs; component updates refresh OptiScaler, OptiPatcher, cached Unity Bridge, and the compatibility list while purging old caches automatically.

---

## Editions (Full vs. Lite)

Each GitHub Release publishes two Decky Loader ZIP packages. Built-in manual updates automatically stay on the matching edition:

| Edition | Release Asset | Size | Best For |
| --- | --- | --- | --- |
| **Full** | `DeckScale4-<version>-full.zip` | ~37 MB | **Proton / Unity Bridge + Native Linux Vulkan recompilation games** (bundles `amd_fidelityfx_upscaler_vk.so`) |
| **Lite** | `DeckScale4-<version>-lite.zip` | ~15 MB | **Windows / Proton / Unity Bridge games only**, without the 69 MB native `.so` |

> **Note:** `DeckScale 4` uses its own plugin folder (`DeckScale4/`) and package ID (`deckscale4`). If migrating from an older plugin installation, run *Uninstall from all games* in the older plugin and remove it in Decky before installing `DeckScale 4`.

---

## Installation

1. Download either the **Full** or **Lite** `.zip` from [GitHub Releases](https://github.com/x7c46/DeckScale4/releases/latest).
2. In Gaming Mode, open Quick Access Menu → **Decky Settings → Developer → Install Plugin from ZIP**.
3. Open **DeckScale 4** and click **Accept & download** (fetches official OptiScaler + AMD FSR 4.1.2 DLLs, strictly SHA-256 verified).
4. Launch a game to its main menu, open **Overview**, click Install, restart the game, and select FSR, DLSS, or XeSS (or TAA for Unity Bridge games).

### Security & Clean Uninstall Notes
- **Mandatory SHA-256 Verification:** every downloaded binary (OptiScaler, OptiPatcher, UnityUpscalerBridge, and AMD FSR 4 DLLs) strictly requires a verified 64-hex SHA-256 digest; any asset lacking a valid digest is rejected. Pinned AMD FSR 4.1.2 DLL hashes (independently verifiable against official AMD files):
  - `amdxcffx64.dll` (85,684,104 B): `c33a287f3048bf02311cae430b6a977500b94ca7b315cd7bff751e6b03e483e3`
  - `amdvkffx64.dll` (72,497,568 B): `80e761f7c8c0ec8ead7b321df01911baaf917defae51388d29eaecb1d6bc58bd`
- **Mod- & Config-Preserving Uninstall:** uninstalling a game setup only removes plugin-tracked files and empty directories—never recursive `rmtree` over user mods inside `reframework/`. Pre-existing user `UnityUpscalerBridge.ini` files are backed up prior to editing and restored losslessly on disable or uninstall.
- **Permanently Removing the Plugin:** Decky invokes `_uninstall()` during normal plugin upgrades too, so game setups are intentionally kept across plugin reinstalls. Before permanently removing DeckScale 4, run **Settings → Uninstall from all games** first, then remove the plugin in Decky.

---

## Building from Source

Requirements: `Node.js >= 20`, `Python >= 3.10`.

```bash
# 1. Typecheck and bundle TypeScript frontend -> dist/index.js
cd DeckScale4
npm ci --no-audit --no-fund
npm run typecheck
npm run build

# 2. (Optional) Sync latest compatibility list + 3 bridge tables from OptiScaler Wiki
cd ..
python scripts/sync_compat.py

# 3. Run the complete verification test suite
python -W error scripts/test_all.py

# 4. Package Lite / Full ZIPs (REFramework.zip is auto-fetched & SHA-256 verified if absent)
python scripts/package_zip.py --variant lite
python scripts/package_zip.py --variant full   # requires DeckScale4/assets/amd_fidelityfx_upscaler_vk.so
```

### Building `amd_fidelityfx_upscaler_vk.so` Yourself
No binary data extracted from AMD's DLL is committed to the Git source tree. To reproduce the `.so` included in Full releases:
1. Clone [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) (base commit `bef010431d77`).
2. Apply `git apply patches/fsr4up-vk-realtime-log.patch` (adds context ID destroy logging & live dispatch resolution logging).
3. Follow `fsr4up-vk`'s build instructions with AMD FidelityFX SDK 2.4.0 and copy `amd_fidelityfx_upscaler_vk.so` into `DeckScale4/assets/`.

---

## License & Open-Source Credits

- Plugin code: **BSD-3-Clause** — full copyright and third-party notices in [LICENSE](LICENSE) and [NOTICE](NOTICE).
- Maintainer & Contributors:
  - Maintainer & Product Direction: [x7c46](https://github.com/x7c46)
  - Development Assistance: Antigravity (AI coding assistant)
- Core Open-Source Components:
  - [OptiScaler](https://github.com/optiscaler/OptiScaler) (GPL-3.0), [OptiPatcher](https://github.com/optiscaler/OptiPatcher) (MIT), & [UnityUpscalerBridge](https://github.com/cdozdil/UnityUpscalerBridge) (GPL-3.0)
  - [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) (MIT) & [AMD FidelityFX SDK 2.4.0](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK) (MIT)
  - [REFramework](https://github.com/praydog/REFramework) (MIT, praydog) & [7-Zip](https://www.7-zip.org) (LGPL, Igor Pavlov)
