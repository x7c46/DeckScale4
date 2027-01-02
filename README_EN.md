# DeckScale 4

<p align="center">
  <a href="README.md">简体中文</a> · <b>English</b>
</p>

> **Disclaimer:** **DeckScale 4** is an independent open-source project maintained by [x7c46](https://github.com/x7c46). It is not affiliated with or endorsed by AMD, Valve, or OptiScaler.

**DeckScale 4** is a multi-pipeline **Decky Loader** upscaling toolkit built for **Steam Deck & SteamOS**, enabling **AMD FSR 4.1.2**:
- **Windows / Proton games (Primary stable path):** one-click **OptiScaler** + **AMD FSR 4.1.2 Lite** (INT8) replacing in-game DLSS / FSR 2 / FSR 3.1 / XeSS, with on-demand offline **REFramework** and **OptiPatcher**.
- **Native Linux Vulkan recompilation games (Full edition):** runs **AMD FSR 4.1.2** natively without Proton via [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) across Steam Deck (`FSR4L-i8`) and AMD RDNA 2 / 3 / 4 GPUs.
- **Experimental / Small-Sample Extensions:** Unity TAA bridging, Luma UE coexistence chaining, and 3rd-party upscaler mod chaining are grouped cleanly under the *Experimental Features* section below.

---

## Supported Game Engines & Setup Methods

Enabling **AMD FSR 4.1.2 Lite** requires access to motion vectors and depth buffers (via built-in DLSS / FSR 2+ / XeSS, or an engine-level bridge). Here is how each major engine works on Steam Deck:

| Engine / Category | Representative Games | Maturity | How to Enable FSR 4.1.2 Lite |
| --- | --- | --- | --- |
| **Any Windows Engine with DLSS 2+ / FSR 2+ / XeSS**<br>(UE4 / UE5, REDengine, Decima, Creation, Anvil, Snowdrop, Northlight, etc.) | *Cyberpunk 2077*, *Death Stranding DC*, *The Witcher 3*, *Starfield*, *Alan Wake 2* | ✅ Stable | 1. Launch the game to its main menu.<br>2. Open DeckScale 4 → **Overview** and click **Install**.<br>3. Restart the game and select **DLSS** (preferred), **XeSS**, or **FSR 2/3** (avoid spatial FSR 1); OptiScaler replaces it with FSR 4.1.2 Lite.<br>· *Tip: For UE4/UE5 DX11 stutter/shimmer on SteamOS, add `-dx12` as flagged by Check setup.* |
| **Capcom RE Engine** | *Monster Hunter Wilds*, *Resident Evil 4*, *Dragon's Dogma 2*, *Devil May Cry 5* | ✅ Stable | Bundles offline **REFramework** (`nightly-01482`) and automatically sets up `dinput8.dll`, proxy DLL, quoted `WINEDLLOVERRIDES`, and verified anti-crash INI rules (e.g. `Dxgi=false` for *MH Wilds*). **Just click Install, restart, and select FSR 2 / FSR 3.1 / DLSS in-game.** |
| **Rockstar RAGE Engine** | *Red Dead Redemption 2*, *GTA V Enhanced* | ✅ Stable | · **RDR2:** Switch graphics API from Vulkan to **DirectX 12** first (*Check setup* inspects `system.xml`), then click Install (auto-pins `winmm.dll`) and select **FSR 2**.<br>· **GTA V Enhanced (Story Mode only):** Install auto-adds `-nobattleye`; restart and pick **DLSS** or **FSR 3** (Online unavailable on SteamOS). |
| **Frostbite & DLSS-Locked Engines** | *Dragon Age: The Veilguard*, *Need For Speed Unbound*, etc. | ✅ Stable | Automatically assigns Linux-verified proxies (`winmm.dll` / `d3d12.dll`) from `compat.json` and fetches **OptiPatcher** on demand to expose DLSS on AMD GPUs; restart and select **DLSS** or **FSR**. |
| **Native Linux Vulkan Recompilations** (Full edition) | *BotW Savage Wind*, *OoT Longshot* | ✅ Stable (per profile) | Install the **Full** edition, add the native `.AppImage` / ELF as a Non-Steam game, and click **Install** in **Overview** (auto-injects `SAVAGEWIND_FSR4_LIB` or deploys drop-in `amd_fidelityfx_upscaler_vk.so` + `FSR4UP_LOG`), then restart and choose **FSR 4** in-game. |
| **Kernel Anti-Cheat Online Games / Legacy Non-MV Games / Static FSR 1/3 Ports** | Online anti-cheat titles, old DX9/DX11 games without mods, *UltraTears* | ⛔ Unsupported | Anti-cheat games are automatically blocked to prevent bans; for legacy games without motion vectors, use SteamOS's built-in Gamescope FSR 1. |

> **Quick troubleshooting:** Under *Per-game tuning* in **Overview**, you can toggle **FSR 4 anti-flicker (Non-Linear)** (~42 titles), one-click **UE DX11 anti-shimmer (`Engine.ini`, auto-backed up)**, or **OptiScaler debug menu (`Insert`)**. If auto-detection picked a launcher, use **Target executable (`.exe`)** in **Check setup** to switch and migrate automatically.

### One-Click Setup vs. Manual Launch Options (by Engine & Platform)

| Tier | Engines / Platforms | Launch-Option Requirements & Notes |
| --- | --- | --- |
| **✅ True One-Click**<br>(No manual launch options) | · **Mainstream Steam Windows/Proton games** (UE4/UE5, REDengine, Decima, Creation, Anvil, Snowdrop, Northlight titles with DLSS/FSR 2+/XeSS)<br>· **Capcom RE Engine** (auto-provisions offline REFramework + quoted `WINEDLLOVERRIDES`)<br>· ***GTA V Enhanced* Story Mode** (auto-appends `-nobattleye`)<br>· **Frostbite & OptiPatcher-unlocked Steam titles**<br>· **Direct Non-Steam `.exe` shortcuts added to Steam (Proton)**<br>· **Supported Native Linux Vulkan recompilations** (*Savage Wind* / *Longshot*, Full edition auto-injects `SAVAGEWIND_FSR4_LIB` or drop-in `.so` + `FSR4UP_LOG`) | Managed automatically by DeckScale 4 via SteamClient—**no manual typing required**, and cleanly restored on uninstall. |
| **⚙️ Extra Backend Flags / Steps**<br>(One-click inside plugin for `-dx12` etc.) | · **Selected UE4/UE5 & dual-backend DX11/DX12 titles** (*Palworld* auto-applies `-dx12` on install; ~75 titles offer one-click `-dx12` or `-force-d3d12` in-plugin)<br>· **Luma UE titles (Experimental)** (one-click `-dx11` in-plugin)<br>· **3rd-party game launchers** (Heroic Games Launcher, Lutris, NonSteamLaunchers, standalone EA App / Ubisoft Connect)<br>· ***Red Dead Redemption 2*** (no manual launch flags, just switch in-game API from Vulkan to **DirectX 12** first) | · **One-click inside DeckScale 4:** For Steam & Non-Steam shortcuts, **Overview** and **Check setup** provide one-click **`-dx12` / `-force-d3d12` / `-dx11`** toggles strictly appended after `%command%`, **preserving Mako (`mako-run`), CheatDeck (including quoted paths with spaces), and LSFG (`ENABLE_LSFG=1` / `~/lsfg`) prefixes byte-for-byte**, and cleanly reverted on uninstall.<br>· **Heroic / Lutris / external launchers:** Steam launch options on the outer launcher rarely propagate to child games. Set `WINEDLLOVERRIDES=dxgi=n,b` (`dxgi=n,b;dinput8=n,b` for RE Engine, `winmm=n,b` for RDR2) in that launcher's per-game environment settings, or add the game's `.exe` directly as a Non-Steam shortcut for one-click control. |
| **⛔ Not Supported via Launch Options** | · **Console emulators** (Cemu, Eden, Ryujinx, RPCS3, Dolphin, etc.)<br>· **Kernel anti-cheat online games** (auto-blocked by plugin)<br>· **Legacy non-MV titles & static FSR 1/3 ports** (e.g., *UltraTears*) | Lack PC motion-vector upscaler hooks or carry ban risk; use SteamOS's built-in Gamescope FSR 1 instead. |

---

## 🧪 Experimental Features (Small Sample / Ongoing Validation)

> To keep core workflows reliable and uncluttered, small-sample and bridge-dependent capabilities are gated behind **Settings → Experimental features** (off by default; already-installed games remain manageable even if toggled off).

1. **Unity Games Without Upscalers — `UnityUpscalerBridge` (Compat DB sample: 89 titles)**
   - **Scope:** 64-bit Unity `2019.4+` titles with no built-in DLSS / FSR / XeSS (TAA or no AA only).
   - **How to enable:** Launch the game, toggle **Enable UnityUpscalerBridge** in **Overview** (fetches 320 KB `.asi` on demand from [cdozdil/UnityUpscalerBridge](https://github.com/cdozdil/UnityUpscalerBridge) with mandatory SHA-256 verification), click Install, restart, and turn on **TAA** in-game. If the game exposes no TAA option, enable **Force TAA (`ForceTaa`)**.
   - **Current limits:** ~85% of community-tested titles currently support **Native AA 1.0x only** (sharper AA without downscaled FPS boost), while a smaller subset supports full downscaled upscaling; game cards display the exact database verdict. Pre-existing user `UnityUpscalerBridge.ini` files are backed up before editing and restored losslessly on disable/uninstall.
2. **Unreal Engine Games Without Upscalers — `Luma Unreal Engine` Chaining (Compat DB sample: 25 titles)**
   - **Scope:** UE4 / UE5 titles without built-in upscaling where the user has installed a community Luma UE mod (`*luma*.addon64` + ReShade).
   - **How to enable:** Install the Luma UE mod first, then click **Install** in DeckScale 4: the plugin automatically chains `ReShade64.dll` and writes OptiScaler v10 safe keys (`LoadReShade=true`, `CreateD3D12DeviceForLuma=false`, `DontUseNTShared=true`). Restart (usually under DX11 as noted on the card) and select DLSS inside Luma's menu.
3. **3rd-Party Single-Game Upscaler Mod Chaining (Compat DB sample: 21 titles)**
   - **Scope:** Older games lacking native upscaling that have community motion-vector mods (e.g., *Sekiro* `SekiroTSR`, *Elden Ring* `ERSS-FG`).
   - **How to enable:** Install the required community mod first (named automatically on the Library card), then install OptiScaler through DeckScale 4 to route its output to FSR 4.1.2 Lite.
4. ***TotK* Native Linux Recompilation Profile (`totk-pc-recomp`, Full edition)**
   - **Scope:** Experimental drop-in profile reserved for `valentderah/totk-pc-recomp` Linux native binaries (automatically excludes `TotK-Setup*.AppImage` installers and helper binaries), requiring an upstream build with external `amd_fidelityfx_upscaler_vk.so` loading enabled. Windows `.exe` + Proton builds use the regular OptiScaler path.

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
| **Full** | `DeckScale4-<version>-full.zip` | ~37 MB | **Proton + Native Linux Vulkan recompilation games** (bundles `amd_fidelityfx_upscaler_vk.so`) |
| **Lite** | `DeckScale4-<version>-lite.zip` | ~15 MB | **Windows / Proton games only** (including experimental Unity/Luma bridges), without the 69 MB native `.so` |

> **Note:** `DeckScale 4` uses its own plugin folder (`DeckScale4/`) and package ID (`deckscale4`). If migrating from an older plugin installation, run *Uninstall from all games* in the older plugin and remove it in Decky before installing `DeckScale 4`.

---

## Installation

1. Download either the **Full** or **Lite** `.zip` from [GitHub Releases](https://github.com/x7c46/DeckScale4/releases/latest).
2. In Gaming Mode, open Quick Access Menu → **Decky Settings → Developer → Install Plugin from ZIP**.
3. Open **DeckScale 4** and click **Accept & download** (fetches official OptiScaler + AMD FSR 4.1.2 DLLs, strictly SHA-256 verified; verified copies pre-placed in `~/Downloads/` are imported offline automatically).
4. Launch a game to its main menu, open **Overview**, click Install, restart the game, and select your in-game upscaler input.

### Security & Clean Uninstall Notes
- **Mandatory SHA-256 Verification:** every downloaded binary (OptiScaler, OptiPatcher, UnityUpscalerBridge, and AMD FSR 4 DLLs) strictly requires a verified 64-hex SHA-256 digest; any asset lacking a valid digest is rejected. AMD FSR 4.1.2 DLLs are hosted via dedicated asset release [x7c46/deckscale4-assets](https://github.com/x7c46/deckscale4-assets/releases/tag/fsr4-4.1.2) with pinned checksums (independently verifiable against official AMD files):
  - `amdxcffx64.dll` (85,684,104 B): `c33a287f3048bf02311cae430b6a977500b94ca7b315cd7bff751e6b03e483e3`
  - `amdvkffx64.dll` (72,497,568 B): `80e761f7c8c0ec8ead7b321df01911baaf917defae51388d29eaecb1d6bc58bd`
- **Mod- & Config-Preserving Uninstall:** uninstalling a game setup only removes plugin-tracked files and empty directories—never recursive `rmtree` over user mods inside `reframework/`. Pre-existing user `UnityUpscalerBridge.ini` files are backed up prior to editing and restored losslessly on disable or uninstall (if a backup is missing, disabling fails loudly instead of silently marking it off). The UE DX11 anti-shimmer toggle keys safety backups by deterministic file-path hash and surgically reverts only `r.NGX.DLSS.DilateMotionVectors` without clobbering later user edits in `Engine.ini`, keeping records intact on any restore error for retry.
- **Switching from Full to Lite:** before replacing the **Full** edition with **Lite**, uninstall any configured native Linux Vulkan games first so `amd_fidelityfx_upscaler_vk.so` and launch env vars do not remain active. If you switched directly, the Lite edition detects leftover native entries and offers a one-click cleanup banner on **Overview**. Automatic update cleanup in `~/Downloads` removes only older ZIPs of the **same edition** (Full or Lite) and never touches the opposite edition.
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
