# FSR4Lite On SteamOS

<p align="center">
  <a href="README.md">简体中文</a> · <b>English</b>
</p>

> **Disclaimer:** This is an unofficial open-source fork maintained by [x7c46](https://github.com/x7c46), derived from Steam Machine Life's [drew1522/fsr4-lite-steamos](https://github.com/drew1522/fsr4-lite-steamos) and Rayekkk's [FSR4Injector](https://github.com/Rayekkk/FSR4Injector). It is not affiliated with or endorsed by AMD, Valve, OptiScaler, or Steam Machine Life.

**FSR4Lite On SteamOS** is a **Decky Loader** plugin for **Steam Deck & SteamOS** devices:
- **Windows / Proton games:** one-click **OptiScaler** + **AMD FSR 4.1.2 Lite** (INT8) setup replacing in-game FSR 2 / FSR 3.1 / DLSS / XeSS, with on-demand offline **REFramework** and **OptiPatcher** provisioning.
- **Native Linux Vulkan recompilation games (Full edition):** runs **AMD FSR 4.1.2** natively without Proton via [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) across Steam Deck (`FSR4L-i8`) and AMD RDNA 2 / 3 / 4 GPUs.

---

## Key Differences from Upstream (`drew1522/fsr4-lite-steamos`)

Built on top of Steam Machine Life's upstream plugin with targeted improvements for Steam Deck / SteamOS and native Linux recompilation games (if you prefer automatic periodic background updates, check out the upstream [drew1522/fsr4-lite-steamos](https://github.com/drew1522/fsr4-lite-steamos) repository):

| Area | Upstream (`drew1522/fsr4-lite-steamos`) | This Fork (`FSR4Lite On SteamOS`) |
| --- | --- | --- |
| **Native Linux Vulkan Games** | Proton Windows `.exe` games only | **Full edition** bundles `fsr4up-vk` for native Linux Vulkan recompilation games (*BotW Savage Wind*, *OoT Longshot*, experimental *TotK totk-pc-recomp*) across Steam Deck & AMD RDNA 2/3/4; **Lite edition** also offered |
| **Real-Time Status & Resolution** | Green badge stays on once triggered; no live resolution readout | Handle-aware chronological tracker (~3 s refresh): switches to amber **Upscaler Off** when disabled mid-game, and shows live input, render → display resolution, and quality mode (including Native AA) |
| **UI Language & Typography** | English + Steam-locale Simplified Chinese (since `v2.2.53`, embedded Barlow font) | **Live language picker in Settings** (`Auto / 简体中文 / English`), full frontend & backend bilingual support + SteamOS-native `Motiva Sans` & `Noto Sans CJK SC` typography |
| **Network & Update Policy** | Periodic background checks (1h plugin, 6h OptiScaler, 24h components) | **Zero background polling**; strictly on-demand manual checks under *More* (edition-locked Full/Lite self-updater + one-click manual OptiScaler / OptiPatcher / Compat List update with **automatic historical cache & orphaned file cleanup**) |
| **Compatibility List Engine** | Static snapshot of upscaler inputs & OptiPatcher flags only | **Structured rule engine (`sml_compat.py` + `scripts/sync_compat.py`)**: auto-applies Linux proxy DLLs & stability INI fixes (e.g. *MH Wilds* `Dxgi=false`, *Avowed* `AutoExposure`), shows FSR 4 flicker / `-dx12` / offline tips on cards, and supports on-demand updates |
| **AMD File Source** | GitLab + upstream's Cloudflare R2 fallback | Public GitLab repository (`db1261/fsr4-files`) only, verified by exact size & SHA-256 |
| **Steam Deck Tuning & Fixes** | 2160p default HUD sizing, 256 MB log cap, freeze watcher enabled by default | 800p default HUD sizing, 32 MB log cap, freeze watcher opt-in; adds GTA V Enhanced Story Mode support, RDR2 Vulkan check & pinned proxy protection, quoted multi-entry `WINEDLLOVERRIDES` fix, `lite_ran()` & `sml_watch.py` fixes, and 6 I/O & polling optimizations |

---

## Highlights

1. **Bilingual UI & Backend (`Auto / 简体中文 / English`):** switch language live from Settings; SteamOS-tuned typography (`Motiva Sans` + `Noto Sans CJK SC`, `font-synthesis: none`).
2. **Real-Time Status & Resolution Monitoring (~3 s updates):**
   - Chronological handle-aware lifecycle tracker for both OptiScaler and `fsr4up-vk` displaying live input, render → display resolution, and quality mode (including Native AA detection).
   - Turns the green **Active** pill to amber **Upscaler Off** when upscaling is disabled mid-game, while keeping post-exit session verdicts accurate.
3. **Native Linux Vulkan Recompilation Support (Full Edition):**
   - Declarative profiles for *Breath of the Wild — Savage Wind* (`SAVAGEWIND_FSR4_LIB`), *Ocarina of Time — Longshot* (`drop_in`), *Tears of the Kingdom — totk-pc-recomp* (experimental, excluding setup/helper binaries), and *UltraTears* (clear unsupported notice).
   - Supports all AMD GPUs handled by `fsr4up-vk`: `FSR4L-i8` (Steam Deck / Van Gogh), `FSR4-i8-2` (RDNA 2), `FSR4-i8` (RDNA 3), and `FP8` (RDNA 4).
4. **Zero Background Network Polling + Manual Updates with Auto Cache Cleanup:**
   - No silent periodic update checks; network calls happen only when you click:
     - **Check for plugin update:** edition-locked (**Full only updates to Full; Lite only updates to Lite**), SHA-256 & ZIP structure verified, saved atomically to `~/Downloads`.
     - **Update components & compat list:** updates OptiScaler, OptiPatcher, and the OptiScaler Wiki compatibility list (`compat.json`), **automatically cleans historical cache folders & stale temporary directories**, syncs updated binaries/rules to idle installed games while preserving per-game `OptiScaler.ini` settings, and removes orphaned files from older builds.
5. **Structured Compatibility Rule Engine (681 Games / 161 SteamOS & FSR 4 Rules):**
   - Automatically selects Linux/community-verified proxy DLLs (*Dragon Age: The Veilguard*, *Wild Hearts* → `winmm.dll`; *NFS Unbound*, *Forspoken*, *Metro Redux* → `d3d12.dll`) and verified stability INI fixes (*Monster Hunter Wilds* `Dxgi=false`, *Avowed* / *AC EVO* `AutoExposure=true`, *Atomic Heart* `Fsr2Pattern=true`, *Rune Factory: Guardians of Azuma* `EnableFsr3Inputs=false`).
   - Displays concise bilingual SteamOS hints on game cards: FSR 4 `Non-Linear sRGB/PQ` flicker fixes (~42 games), `-dx12` / `-force-d3d12` guidance to avoid RADV DX11 interop stutter (75 games, including *Palworld*'s Linux crash warning), and offline/anti-cheat cautions.
6. **SteamOS Performance & Bug Fixes:**
   - Properly quotes multi-entry `WINEDLLOVERRIDES` so `/bin/sh` never splits on `;` (critical for OptiScaler + REFramework games).
   - Fixes `lite_ran()` false positives, `sml_watch.py` WebSocket framing/ping buffering, RDR2 Vulkan detection & pinned `winmm.dll` protection, and GTA V Enhanced Story Mode (`-nobattleye`).
   - Six performance optimizations: single-pass DLL scanning, inode cycle deduplication, fast `stat()` repair skip, O(1) cached log polling, 32 MB log cap, and 800p default HUD sizing.

---

## Editions (Full vs. Lite)

Each GitHub Release ships two Decky Loader ZIP packages. Built-in manual plugin updates automatically stay on the same edition:

| Edition | Release Asset | Size | Best For |
| --- | --- | --- | --- |
| **Full** | `FSR4Lite-On-SteamOS-<version>-full.zip` | ~37 MB | **Proton games + Native Linux Vulkan recompilation games** (bundles cross-compiled `amd_fidelityfx_upscaler_vk.so`) |
| **Lite** | `FSR4Lite-On-SteamOS-<version>-lite.zip` | ~14 MB | **Windows / Proton games only** (OptiScaler), without the 69 MB native `.so` |

> Both ZIPs extract to `FSR4Lite/`, so upgrading or switching editions preserves all installed games, settings, and downloaded AMD DLLs.

---

## Installation

1. Download either the **Full** or **Lite** `.zip` from [GitHub Releases](https://github.com/x7c46/FSR4Lite-On-SteamOS/releases/latest).
2. In Gaming Mode, open Quick Access Menu → **Decky Settings → Developer → Install Plugin from ZIP**.
3. Open **FSR4Lite On SteamOS** and click **Accept & download** (fetches official OptiScaler + AMD FSR 4.1.2 DLLs from the public GitLab mirror, strictly SHA-256 verified).
4. Launch a game to its main menu, open the plugin, click **Install FSR 4.1 Lite**, restart the game, and select FSR, DLSS, or XeSS in graphics settings.

---

## Building from Source

Requirements: `Node.js >= 20`, `Python >= 3.10`.

```bash
# 1. Typecheck and bundle TypeScript frontend -> dist/index.js
cd FSR4Lite
npm ci --no-audit --no-fund
npm run typecheck
npm run build

# 2. (Optional) Sync latest compatibility list from OptiScaler Wiki
cd ..
python scripts/sync_compat.py

# 3. Run the complete verification test suite
python -W error scripts/test_all.py

# 4. Package Lite / Full ZIPs (REFramework.zip is auto-fetched & SHA-256 verified if absent)
python scripts/package_zip.py --variant lite
python scripts/package_zip.py --variant full   # requires FSR4Lite/assets/amd_fidelityfx_upscaler_vk.so
```

### Building `amd_fidelityfx_upscaler_vk.so` Yourself
No binary data extracted from AMD's DLL is committed to the Git source tree. To reproduce the `.so` included in Full releases:
1. Clone [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) (base commit `bef010431d77`).
2. Apply `git apply patches/fsr4up-vk-realtime-log.patch` (adds context ID destroy logging & live dispatch resolution logging).
3. Follow `fsr4up-vk`'s build instructions with AMD FidelityFX SDK 2.4.0 and copy `amd_fidelityfx_upscaler_vk.so` into `FSR4Lite/assets/`.

---

## License & Credits

- Plugin code: **BSD-3-Clause** ([LICENSE](FSR4Lite/LICENSE), [NOTICE](FSR4Lite/NOTICE)).
- Maintainer & Contributors:
  - Maintainer & Product Direction: [x7c46](https://github.com/x7c46)
  - Development Assistance: Antigravity (AI coding assistant — assisted with architecture refactoring, native Linux Vulkan integration, real-time status monitoring, automated tests, and bilingual docs)
- Upstream & Open-Source Credits:
  - [Steam Machine Life (`drew1522/fsr4-lite-steamos`)](https://github.com/drew1522/fsr4-lite-steamos) & [Rayekkk (`FSR4Injector`)](https://github.com/Rayekkk/FSR4Injector) (BSD-3-Clause)
  - [OptiScaler](https://github.com/optiscaler/OptiScaler) (GPL-3.0) & [OptiPatcher](https://github.com/optiscaler/OptiPatcher) (MIT)
  - [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) (MIT, Copyright Austin) & AMD FidelityFX SDK 2.4.0 (MIT)
  - [REFramework](https://github.com/praydog/REFramework) (MIT, praydog)
  - [7-Zip](https://www.7-zip.org) (LGPL, Igor Pavlov) & TheRazerMD / `db1261/fsr4-files`
