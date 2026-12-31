# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Steam Machine Life
"""FSR 4.1 Lite's one method: OptiScaler in the game's exe folder, set up the way the FSR 4.1 Lite widget for Windows
sets it up: the game's upscaler goes through FidelityFX, FSR 4 is forced onto
the INT8 Lite model, frame generation stays off, and OptiScaler's log tells whether Lite ran.

Everything here is plain file work on the game's folder, recorded in a manifest so an uninstall puts back exactly
what was there."""
import collections
import functools
import json
import os
import posixpath
import re
import shutil
import threading
import unicodedata

import ds4_compat
import ds4_i18n

# ---- what the widget writes into OptiScaler.ini (InstallConfig.Base) ----
INI_BASE = [
    ("Upscalers", "Dx12Upscaler", "ffx"),
    ("Upscalers", "Dx11Upscaler", "ffx_12"),
    ("Upscalers", "VulkanUpscaler", "ffx_12"),  # Vulkan through OptiScaler's DX12 bridge: its DX12 list puts FSR 4 first
    ("FSR", "Fsr4GpuSupport", "4"),  # INT8 Lite support on RDNA 3 (the Z1 and the Steam Machine alike)
    ("FSR", "Fsr4Model", "3"),  # the INT8 Lite model
    ("FrameGen", "Enabled", "false"),  # upscaling only
    ("Log", "LogToFile", "true"),  # OptiScaler.log next to the exe, fresh each session: how Lite is confirmed
    ("Log", "LogLevel", "2"),
    ("Menu", "DisableSplash", "true"),
    ("Hotfix", "CheckForUpdate", "false"),  # never ping GitHub on game launch
]


# OptiScaler's FPS overlay, sized like the Windows widget (InstallConfig.OverlaySizes / OverlayLookFor): each size is a
# share of the game's output height, about a third bigger than the one before. Until 2.2.36 the plugin used its own
# bigger steps (Large 3.5% of the height) and set FontSize, OptiScaler's font for its whole menu, so the overlay and the
# Insert menu came out huge on the Steam Machine.
OVERLAY_SIZES = {"small": 0.015, "medium": 0.020, "large": 0.026, "xlarge": 0.033, "huge": 0.041, "max": 0.050}
OVERLAY_POSITIONS = {"topleft": "0", "topright": "1", "bottomleft": "2", "bottomright": "3"}
DEFAULT_HEIGHT = 800  # Steam Deck native 1280x800 height until OptiScaler's log reports the real output height
OPTI_BASE_FONT = 14.0  # OptiScaler's menu font, the overlay's when FpsOverlayFontSize isn't there


def overlay_look(size, height, font_known=True):
    """(FpsOverlayFontSize, FpsScale) for an overlay size on a game drawing at height pixels. Builds with
    FpsOverlayFontSize draw the font at the text size itself (8 to 48 px, sharp) and FpsScale only grows it past 48 px;
    older builds only have FpsScale, which multiplies the 14 px menu font."""
    share = OVERLAY_SIZES.get(size, OVERLAY_SIZES["large"])
    target = share * min(max(int(height or DEFAULT_HEIGHT), 480), 4320)
    if font_known:
        font = min(max(round(target), 8), 48)
        return str(font), f"{min(max(round(target / font, 2), 1.0), 3.0):.2f}"
    return "auto", f"{min(max(round(target / OPTI_BASE_FONT, 2), 0.5), 3.0):.2f}"


def overlay_font_known(exe_dir):
    """Whether the game's OptiScaler build has FpsOverlayFontSize (every nightly from November 2026 does; the pinned
    fallback may not): its OptiScaler.ini, copied from the build, documents it ("; FPS Overlay font size in pixels").
    The ini first, not the 26 MB DLL: this runs for every set-up game each time the plugin loads. A game set up with an
    older build keeps its older ini through updates (update_opti leaves it alone), so when the ini doesn't say, the DLL
    is read once and the answer kept in the manifest until the game's build changes. True when neither can be read."""
    try:
        with open(os.path.join(exe_dir, "OptiScaler.ini"), encoding="utf-8-sig", errors="replace") as f:
            if "FPS Overlay font size" in f.read():
                return True
    except OSError:
        return True
    manifest = load_manifest(exe_dir)
    if not manifest or not manifest.get("proxy"):
        return True
    build = manifest.get("opti_build", "")
    kept = manifest.get("overlay_font")
    if isinstance(kept, list) and len(kept) == 2 and kept[0] == build:
        return bool(kept[1])
    dll = os.path.join(exe_dir, manifest["proxy"])
    known = not os.path.isfile(dll) or _has_mark(dll, b"FpsOverlayFontSize")
    manifest["overlay_font"] = [build, known]
    try:
        _save(os.path.join(exe_dir, META), manifest)
    except OSError:
        pass
    return known


def clean_sharpness(value):
    """A sharpness the plugin keeps: a number from 0 to 1 in steps of 0.05, or None for the game's own."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return round(min(max(float(value), 0.0), 1.0) * 20) / 20


def sharpness_ini(sharpness=None):
    """OptiScaler's sharpening for one game. None: the game's own (whatever it sends, all keys back to auto). A number
    from 0 to 1: that strength whichever upscaler the game picks. OptiScaler's own RCAS pass does it (CAS Enabled), so
    it works the same in games that send DLSS, which has had no sharpening of its own since 2.5.1, and in FSR and XeSS
    ones; OverrideSharpness makes it ignore the game's value. 0 is no sharpening at all. OptiScaler caps it at 1.0
    (IFeature_Dx12::Evaluate)."""
    if clean_sharpness(sharpness) is None:
        return [("CAS", "Enabled", "auto"), ("Sharpness", "OverrideSharpness", "auto"),
                ("Sharpness", "Sharpness", "auto")]
    return [("CAS", "Enabled", "true"), ("Sharpness", "OverrideSharpness", "true"),
            ("Sharpness", "Sharpness", f"{clean_sharpness(sharpness):.2f}")]


def non_linear_ini(mode, enabled):
    """Per-game FSR 4 Non-Linear Color Space setting for games that flicker or flash without it.
    Always resets the other two keys to auto so switching or disabling leaves no stale override."""
    if not enabled:
        return [
            ("FSR", "FsrNonLinearColorSpace", "auto"),
            ("FSR", "FsrNonLinearSRGB", "auto"),
            ("FSR", "FsrNonLinearPQ", "auto"),
        ]
    m = (mode or "auto").lower()
    return [
        ("FSR", "FsrNonLinearColorSpace", "true" if m == "auto" else "auto"),
        ("FSR", "FsrNonLinearSRGB", "true" if m == "srgb" else "auto"),
        ("FSR", "FsrNonLinearPQ", "true" if m == "pq" else "auto"),
    ]


def ini_settings(watermark=False, overlay=False, overlay_size="large", overlay_pos="topleft", height=None,
                 font_known=True, sharpness=None, non_linear=None):
    values = list(INI_BASE) + [("FSR", "Fsr4EnableWatermark", "true" if watermark else "false")]
    values += sharpness_ini(sharpness)
    if isinstance(non_linear, (tuple, list)) and len(non_linear) == 2:
        values += non_linear_ini(non_linear[0], bool(non_linear[1]))
    # OptiScaler's FPS overlay, "Simple" layout: FPS with the upscaler ("FSR3 -> FSR 4.1.2") and render -> output
    font, scale = overlay_look(overlay_size, height, font_known)
    values += [
        ("Menu", "ShowFps", "true" if overlay else "auto"),
        ("Menu", "FpsOverlayType", "1" if overlay else "auto"),
        ("Menu", "FpsOverlayShowRatio", "true" if overlay else "auto"),
        ("Menu", "FpsOverlayHorizontal", "false" if overlay else "auto"),
        ("Menu", "FpsOverlayPos", OVERLAY_POSITIONS.get(overlay_pos, "0") if overlay else "auto"),
        ("Menu", "FpsScale", scale if overlay else "auto"),
        ("Menu", "FpsOverlayFontSize", font if overlay else "auto"),
        ("Menu", "FontSize", "auto"),  # OptiScaler's own menu font: 2.2.35 and older set it, which made the menu huge
    ]
    return values


def display_height(log):
    """The game's output height from its OptiScaler.log, or None before it has run with OptiScaler."""
    found = re.findall(r"color_out extents \((\d+),(\d+),(\d+),(\d+)\)", log)
    if found:
        return int(found[-1][3])
    found = re.findall(r"Display Resolution:?\s*(\d+)x(\d+)", log)
    return int(found[-1][1]) if found else None


# ---- game analysis (the widget's GameAnalyzer) ----
UPSCALER_DLLS = {
    "amd_fidelityfx_dx12.dll": "FSR 3.1", "amd_fidelityfx_upscaler_dx12.dll": "FSR 3.1",
    "amd_fidelityfx_loader_dx12.dll": "FSR 3.1", "amd_fidelityfx_vk.dll": "FSR 3.1",
    "ffx_fsr2_api_x64.dll": "FSR 2", "ffx_fsr2_api_dx12_x64.dll": "FSR 2", "ffx_fsr2_api_vk_x64.dll": "FSR 2",
    "nvngx_dlss.dll": "DLSS", "sl.dlss.dll": "DLSS", "libxess.dll": "XeSS", "libxess_dx11.dll": "XeSS",
}
ANTICHEAT_DIRS = {"easyanticheat": "Easy Anti-Cheat", "easyanticheat_eos": "Easy Anti-Cheat", "battleye": "BattlEye",
                  "eaanticheat": "EA Javelin anti-cheat", "gameguard": "nProtect GameGuard", "xigncode": "XIGNCODE3",
                  "anticheatexpert": "Anti-Cheat Expert (ACE)", "equ8": "EQU8"}
ANTICHEAT_FILES = {
    "easyanticheat_x64.dll": "Easy Anti-Cheat", "easyanticheat_eos_setup.exe": "Easy Anti-Cheat",
    "start_protected_game.exe": "Easy Anti-Cheat", "beclient_x64.dll": "BattlEye", "beservice_x64.exe": "BattlEye",
    "beservice.exe": "BattlEye", "eaanticheat.gameservicelauncher.exe": "EA Javelin anti-cheat",
    "eaanticheat.installer.exe": "EA Javelin anti-cheat", "randgrid.sys": "Ricochet anti-cheat",
    "gamemon.des": "nProtect GameGuard", "x3.xem": "XIGNCODE3", "ace-base.sys": "Anti-Cheat Expert (ACE)",
    "mhyprot2.sys": "HoYoverse anti-cheat", "mhyprot3.sys": "HoYoverse anti-cheat",
    "hoyokprotect.sys": "HoYoverse anti-cheat", "pbsvc.exe": "PunkBuster", "pbcl.dll": "PunkBuster",
    "cs2.exe": "Valve Anti-Cheat", "dota2.exe": "Valve Anti-Cheat", "cod.exe": "Ricochet anti-cheat",
    "blackops6.exe": "Ricochet anti-cheat", "modernwarfare.exe": "Ricochet anti-cheat",
    # anti-cheat that lives outside the game folder, recognised by the game's exe (the widget's list)
    "valorant-win64-shipping.exe": "Riot Vanguard", "league of legends.exe": "Riot Vanguard",
    "overwatch.exe": "Blizzard anti-cheat", "genshinimpact.exe": "HoYoverse anti-cheat",
    "starrail.exe": "HoYoverse anti-cheat", "zenlesszonezero.exe": "HoYoverse anti-cheat",
}
NOT_GAME_EXE = ("crashreport", "crashhandler", "crashpad", "unrealcefsubprocess", "cefprocess", "unitycrashhandler",
                "uninst", "setup", "vc_redist", "vcredist", "dxsetup", "ue4prereq", "ueprereq", "easyanticheat",
                "start_protected_game", "redist", "installer", "dotnet", "battleye", "beservice", "launcher")
SKIP_DIRS = {"_commonredist", "__redist", "redist", "redistributables", "directx", "support", "prerequisites",
             "optiscaler", ".deckscale4", ".fsr4lite", "paks", "movies", "content"}
MAX_DEPTH = 8
# Unreal keeps DLSS, Streamline and FSR plugin DLLs deep in Plugins folders, e.g.
# Engine/Plugins/Marketplace/Nvidia/DLSS/Source/Binaries/ThirdParty/Win64 (Phantom Blade Zero). Like the widget's
# GameAnalyzer: a Plugins folder within 3 levels of the game folder is searched 7 folders further down.
PLUGINS_DIR, PLUGINS_WITHIN, PLUGINS_DEPTH = "plugins", 3, 7

# Games the OptiScaler community has a setup for: the loader name they need and a tip (the widget's GameRules)
LOADER_RULES = {"rdr2.exe": "winmm.dll", "enshrouded.exe": "winmm.dll"}
GAME_TIPS = {
    # OptiScaler wiki: works as winmm.dll with FSR 2 inputs on DirectX 12; Vulkan, the game's default, crashes
    "rdr2.exe": "《荒野大镖客 2》请先将游戏内图形 API 设为 DirectX 12（默认 Vulkan 与 OptiScaler 会崩溃），再选择 FSR 2 作为超分方案。",
    # OptiScaler's Compatibility List: DLSS input; the game only lists DLSS after a restart with its upscaler off
    "enshrouded.exe": "《雾锁王国》请在游戏内选择 DLSS。如果列表未出现 DLSS，请先关闭超分并重启游戏后再选 DLSS。",
    # OptiScaler's Compatibility List: "Recommended to disable spoofing" (GAME_INI), so DLSS may not be offered
    "acblackflag.exe": "《刺客信条：黑旗 重制版》请在游戏内选择 FSR 作为超分方案。",
    "acmirage.exe": "《刺客信条：幻景》请在游戏内选择 FSR 或 XeSS 作为超分方案。",
    # UPSCALE_HOSTS: with OptiScaler next to DLSS-IV's helper, its DLSS (what automatic picks then) and its FSR both
    # ran FSR 4.1.2 Lite on the Steam Machine (2026-11-09). XeSS not tried.
    "dlssiv-helper.exe": "FSR 4.1 Lite 会安装到 DLSS-IV 辅助程序旁。请在 GTAIV.exe 旁的 DLSS-IV.cfg 中将 upscaler 设为 automatic、DLSS 或 FSR。",
    # Steam Machine, 2026-11-09 (Nov 9 nightly): any graphics setting applied with OptiScaler loaded ends in a GPU page
    # fault and the game closes. It happens with FSR 4 Lite, FSR 3.1 or no upscaler, with the overlay or FFX inputs
    # off and with amdxc64 not loaded; never without OptiScaler. Playing is fine.
    "crimsondesert.exe": "《红色沙漠》开启插件时修改画质会导致闪退：请先关闭 FSR 4.1 Lite 改好画质再重新开启，并在游戏内选择 AMD FSR Upscaling 4.1。",
}
# Ubisoft Connect games: OptiScaler's overlay (its menu and FPS display) closes them at launch, next to Ubisoft
# Connect's own overlay. Seen on the Steam Machine 2026-11-08 in AC Black Flag Resynced and AC Mirage: the game exits
# 0.1 s after OptiScaler builds its overlay (CreateRenderTargetDx12) and runs with OverlayMenu=false. The list says the
# same for AC Shadows ("Need to disable Ubisoft overlay"). Found by Ubisoft Connect's API loader next to the exe.
GAME_TIPS_EN = {
    "rdr2.exe": "Red Dead Redemption 2: switch Graphics API to DirectX 12 first (Vulkan crashes with OptiScaler), then pick FSR 2.",
    "enshrouded.exe": "Enshrouded: pick DLSS in-game. If DLSS is missing, disable upscaling, restart once, then select DLSS.",
    "acblackflag.exe": "Assassin's Creed Black Flag Resynced: select FSR in-game.",
    "acmirage.exe": "Assassin's Creed Mirage: select FSR or XeSS in-game.",
    "dlssiv-helper.exe": "Installed beside DLSS-IV's helper. Set upscaler to automatic, DLSS, or FSR in DLSS-IV.cfg next to GTAIV.exe.",
    "crimsondesert.exe": "Crimson Desert: changing graphics settings with OptiScaler active crashes the game; disable FSR 4.1 Lite while changing settings, then re-enable and pick AMD FSR Upscaling 4.1.",
}
UBISOFT_FILES = {"upc_r2_loader64.dll", "uplay_r1_loader64.dll", "uplay_r2_loader64.dll"}
UBISOFT_INI = [("Menu", "OverlayMenu", "false")]
UBISOFT_TIP = "育碧 Connect 游戏会自动关闭 OptiScaler 菜单与 FPS 浮层，避免与育碧覆层冲突导致启动闪退。"
UBISOFT_TIP_EN = "Ubisoft Connect game: OptiScaler's menu and FPS overlay are disabled automatically to prevent launch crashes with Ubisoft's overlay."
# OptiScaler.ini values a game needs on SteamOS, by exe name: set at install and on every settings refresh, after the
# player's own settings, so they win.
GAME_INI = {
    # the Compatibility List's "Recommended to disable spoofing"; their FSR 3.1 input runs Lite (Steam Machine, 2026-11-08)
    "acblackflag.exe": [("Spoofing", "Dxgi", "false")],
    "acmirage.exe": [("Spoofing", "Dxgi", "false")],
    # OptiScaler Compatibility List: requires REFramework + Dxgi=false to avoid crashes
    "monsterhunterwilds.exe": [("Spoofing", "Dxgi", "false")],
}
# Capcom RE Engine games where OptiScaler needs REFramework (hooks the engine early, past Capcom's integrity checks):
# the "Requires REFramework" rows of OptiScaler's community Compatibility List
# (github.com/optiscaler/OptiScaler/wiki/Compatibility-List), copied on 2026-11-07. The widget reads the live list;
# the plugin pins it like its downloads. Plus the widget's exe rule for Dragon's Dogma 2 (its row says "Check Wiki").
REFRAMEWORK_GAMES = ("Monster Hunter Wilds", "Onimusha: Way of the Sword", "PRAGMATA", "Resident Evil 9 Requiem",
                     "Devil May Cry 5", "Resident Evil 2 (2019)", "Resident Evil 3 (2020)", "Resident Evil 4 (2023)",
                     "Resident Evil 7 Biohazard", "Resident Evil 8 Village")
REFRAMEWORK_EXES = {"dd2.exe"}
REFRAMEWORK_TIP = "此游戏需要 REFramework 才能加载 OptiScaler，插件会自动一并安装。"
REFRAMEWORK_TIP_EN = "This game requires REFramework for OptiScaler to load; the plugin installs it automatically."
REFRAMEWORK_CONFIG = "re2_fw_config.txt"  # the same name in every game
OPTIPATCHER_INI = [("Plugins", "LoadAsiPlugins", "true")]
OPTIPATCHER_TIP = "在 AMD 显卡上此游戏需搭配 OptiPatcher 才会显示 DLSS，插件已自动配置，进游戏选 DLSS 即可。"
OPTIPATCHER_TIP_EN = "This game needs OptiPatcher to expose DLSS on AMD GPUs; the plugin added it automatically—pick DLSS in-game."
OPTIPATCHER_EXTRA_TIP = "插件已一并配置 OptiPatcher 以在 AMD 上解锁 DLSS；你也可以直接选游戏自带的 {pick}，同样会转为 FSR 4.1 Lite。"
OPTIPATCHER_EXTRA_TIP_EN = "OptiPatcher was also added to expose DLSS on AMD, or you can pick the game's {pick}—both run FSR 4.1 Lite."
RESHADE_DLL, SPECIALK_DLL = "ReShade64.dll", "SpecialK64.dll"
RESHADE_MARK, SPECIALK_MARK = b"crosire's ReShade", b"Kaldaien"
RESHADE_INI = [("Plugins", "LoadReShade", "true")]
LUMA_INI = [
    ("Plugins", "LoadReShade", "true"),
    ("Hotfix", "CreateD3D12DeviceForLuma", "false"),
    ("Dx11withDx12", "DontUseNTShared", "true"),
]
RESHADE_TIP = "检测到此游戏装有 ReShade（HDR Mod），FSR 4.1 Lite 会由 OptiScaler 串联加载以保持两者共存，卸载后会自动恢复原名。"
RESHADE_TIP_EN = "ReShade (HDR mod) detected: OptiScaler chains ReShade64.dll so both work together, and uninstall restores its original name."
LUMA_TIP = "检测到此游戏装有 Luma Mod（*.addon64），已通过 ReShade64.dll 自动串联并写入 OptiScaler v10 安全参数（LoadReShade=true、CreateD3D12DeviceForLuma=false、DontUseNTShared=true）；请确认在 DX11 模式运行并在 Luma 菜单选择 DLSS。"
LUMA_TIP_EN = "Luma Mod (*.addon64) detected: OptiScaler chains ReShade64.dll with v10-safe settings (LoadReShade=true, CreateD3D12DeviceForLuma=false, DontUseNTShared=true). Run in DX11 mode and select DLSS in the Luma overlay."
SPECIALK_TIP = "检测到此游戏装有 Special K（HDR Mod），FSR 4.1 Lite 会使用另一个代理文件名与其共存。"
SPECIALK_TIP_EN = "Special K (HDR mod) detected: FSR 4.1 Lite uses a separate proxy DLL name so both coexist."
UNITY_BRIDGE_REL = os.path.join("OptiScaler", "plugins", "UnityUpscalerBridge.asi")
UNITY_BRIDGE_INI_REL = os.path.join("OptiScaler", "plugins", "UnityUpscalerBridge.ini")
UNITY_BRIDGE_SECTION = "Plugin.UnityUpscalerBridge"
UNITY_BRIDGE_TIP = "检测到 64 位 Unity 游戏（支持 UnityUpscalerBridge），可在下方按需开启实验性 Unity 桥接器接管 TAA 管线。"
UNITY_BRIDGE_TIP_EN = "64-bit Unity game detected (UnityUpscalerBridge eligible). Enable the experimental Unity Bridge toggle below to hook TAA into OptiScaler."
NO_UPSCALER_TIP = "未检测到独立超分 DLL（很多游戏将 FSR 2/3 内置在主程序中）。插件已启用特征扫描（启动会稍慢几秒），安装并重启后在游戏内开启 FSR 即可（FSR 1 无法升级）。"
NO_UPSCALER_TIP_EN = "No standalone upscaler DLL detected (many games build FSR 2/3 into the exe). Pattern scanning is enabled (slightly slower launch); pick FSR in-game (FSR 1 cannot be upgraded)."
# Names OptiScaler can load under, in order of preference (OptiScaler's own setup script order)
PROXY_NAMES = ("dxgi.dll", "winmm.dll", "version.dll", "dbghelp.dll", "d3d12.dll", "wininet.dll", "winhttp.dll")
HDR_LOADER_NAMES = PROXY_NAMES + ("d3d11.dll", "dinput8.dll")  # where ReShade or Special K can sit
SKIP_PACKAGE_FILES = {"setup_windows.bat", "setup_linux.sh", "remove optiscaler.bat", "remove_optiscaler.bat",
                      "streamlined_fetcher_windows.bat"}
SUBFOLDER = "OptiScaler"  # v10 reads the FSR 4 files from here, next to the exe
META = ".deckscale4"  # next to the exe: backups of anything an install replaced
OPTIPATCHER_REL = os.path.join(SUBFOLDER, "plugins", "OptiPatcher.asi")
OLD_OPTIPATCHER_REL = os.path.join("plugins", "OptiPatcher.asi")
DX12_FSR4, VK_FSR4 = "amdxcffx64.dll", "amdvkffx64.dll"


def _walk(root):
    base = root.rstrip(os.sep).count(os.sep)
    seen = set()
    limits = {}  # folder -> how deep (from root) the search may go below it, raised inside Unreal's Plugins folders
    for dirpath, dirs, files in os.walk(root, followlinks=True):
        try:
            st = os.stat(dirpath)
            key = (st.st_dev, st.st_ino) if st.st_ino else os.path.realpath(dirpath)
        except OSError:
            key = os.path.realpath(dirpath)
        if key in seen:
            dirs[:] = []
            continue
        seen.add(key)
        depth = dirpath.count(os.sep) - base
        limit = limits.pop(dirpath, MAX_DEPTH)
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
        if depth >= limit:
            dirs[:] = []
        for d in dirs:
            deeper = depth + 1 + PLUGINS_DEPTH if d.lower() == PLUGINS_DIR and depth + 1 <= PLUGINS_WITHIN else 0
            limits[os.path.join(dirpath, d)] = max(limit, deeper)
        yield dirpath, dirs, files


# Games OptiScaler can't run in on SteamOS, by exe name: installs are blocked with this reason. Each one tested on the
# Steam Machine; the Compatibility List can still say "working" (that's Windows).
NOT_WORKING = {
    # 2026-11-08: closes itself (a clean exit, no crash) about 7 s after its first frames whenever OptiScaler is loaded,
    # with the Oct 24 and Nov 8 nightlies, as dxgi.dll (winmm.dll crashes at once), with OptiScaler's overlay and
    # input hooks, NVIDIA spoofing and DLSS inputs each turned off. Without OptiScaler it runs.
    "doa6lr.exe": "此游戏在 SteamOS 下加载 OptiScaler 后启动几秒就会自动退出，已禁止安装。",
    # 2026-11-10, GTA San Andreas - The Definitive Edition (Unreal Engine 4, DX11): OptiScaler (Nov 10 nightly) loads
    # as dxgi.dll, logs "Init done", and the game exits before it creates a device, then Rockstar's "exited
    # unexpectedly" box. The same alone, next to ReShade (LoadReshade) and with NVIDIA spoofing off. Its Trilogy
    # siblings (GTA III and Vice City, the same engine and launcher) are blocked with it, Steam Machine Life's call.
    **dict.fromkeys(("sanandreas.exe", "vicecity.exe", "libertycity.exe"),
                    "《GTA 三部曲 最终版》在 SteamOS 下加载 OptiScaler 会启动闪退，已禁止安装（HDR Mod 可独立正常运行）。"),
    # 2026-12-16 (upstream 2.2.51): RE2, RE3, RE4 (2023), RE7 and Village have no native DLSS (requiring external
    # PureDark UpscalerBasePlugin + REFramework pd-upscaler branch) and their built-in FSR 2 can't be hooked by
    # OptiScaler. Resident Evil 9 Requiem (re9.exe) works and stays allowed.
    **dict.fromkeys(("re2.exe", "re3.exe", "re4.exe", "re7.exe", "re8.exe"),
                    "此《生化危机》作品需借助插件无法自动安装的额外 Mod（REFramework pd-upscaler 分支与 PureDark UpscalerBasePlugin）"
                    "才能提供 DLSS，且自带的 FSR 2 无法被 OptiScaler 接管，已禁止安装。"),
}


NOT_WORKING_EN = {
    "doa6lr.exe": "This game closes itself a few seconds after launch whenever OptiScaler is loaded on SteamOS, so installs are blocked.",
    **dict.fromkeys(("sanandreas.exe", "vicecity.exe", "libertycity.exe"),
                    "The GTA Definitive Edition games crash on launch when OptiScaler is loaded on SteamOS, so installs are blocked (HDR mods still work on their own)."),
    **dict.fromkeys(("re2.exe", "re3.exe", "re4.exe", "re7.exe", "re8.exe"),
                    "This Resident Evil only gets DLSS via external mods the plugin cannot install (REFramework pd-upscaler + PureDark UpscalerBasePlugin), and its built-in FSR 2 cannot be hooked by OptiScaler, so installs are blocked."),
}

BITS32 = "此游戏为 32 位程序，OptiScaler 仅支持 64 位游戏，已禁止安装。"
BITS32_EN = "This is a 32-bit game; OptiScaler only supports 64-bit games, so installs are blocked."


def bits32_text():
    return ds4_i18n.tr(BITS32, BITS32_EN)
# Mods that do a game's upscaling in their own 64-bit program, in a folder next to the game's exe: OptiScaler goes next
# to that program instead. DLSS-IV (GTA IV with FusionFix, 2026-11-09 on the Steam Machine): GTAIV.exe is 32-bit, the
# mod's DLSSIV/dlssiv-helper.exe is a 64-bit DirectX 12 program that upscales for it. With OptiScaler next to it, the
# helper picks DLSS and OptiScaler turns that into FSR 4.1.2 Lite.
UPSCALE_HOSTS = [(os.path.join("DLSSIV", "dlssiv-helper.exe"), "DLSS-IV")]


def _pe_file_version(path):
    """Extract (major, minor) from a Windows PE VS_FIXEDFILEINFO block inside .rsrc (bounded read), or None."""
    sig = b"\xbd\x04\xef\xfe"  # 0xFEEF04BD little-endian
    try:
        with open(path, "rb") as f:
            head = f.read(64)
            if len(head) < 64 or head[:2] != b"MZ":
                return None
            pe = int.from_bytes(head[0x3C:0x40], "little")
            f.seek(pe)
            hdr = f.read(24)
            if len(hdr) < 24 or hdr[:4] != b"PE\0\0":
                return None
            sections = int.from_bytes(hdr[6:8], "little")
            opt_size = int.from_bytes(hdr[20:22], "little")
            f.seek(pe + 24 + opt_size)
            table = f.read(40 * min(sections, 96))
            chunks = []
            for i in range(0, len(table) - 39, 40):
                sec = table[i:i + 40]
                if sec[:5] == b".rsrc":
                    raw_size = int.from_bytes(sec[16:20], "little")
                    raw_ptr = int.from_bytes(sec[20:24], "little")
                    if raw_ptr and raw_size:
                        f.seek(raw_ptr)
                        chunks.append(f.read(min(raw_size, 2 << 20)))
                        break
            if not chunks:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - (512 << 10)))
                chunks.append(f.read(512 << 10))
            for blob in chunks:
                pos = 0
                while True:
                    idx = blob.find(sig, pos)
                    if idx < 0 or idx + 16 > len(blob):
                        break
                    ms = int.from_bytes(blob[idx + 8:idx + 12], "little")
                    major = (ms >> 16) & 0xFFFF
                    minor = ms & 0xFFFF
                    if (4 <= major <= 6) or (2017 <= major <= 2040) or (6000 <= major <= 6999):
                        return (major, minor)
                    pos = idx + 4
    except (OSError, ValueError, OverflowError):
        return None
    return None


def detect_unity(exe_dir):
    """Detect a 64-bit Windows Unity 2019.4+ game (eligible for UnityUpscalerBridge).
    Returns version string like '2022.3' / '6000.0' / '64-bit', or '' if not eligible (non-Unity, 32-bit, or < 2019.4)."""
    try:
        by_lower = {n.lower(): n for n in os.listdir(exe_dir)}
    except OSError:
        return ""
    player = by_lower.get("unityplayer.dll")
    if not player:
        return ""
    path = os.path.join(exe_dir, player)
    if not os.path.isfile(path) or is_32bit(path):
        return ""
    ver = _pe_file_version(path)
    if ver is None:
        return "64-bit"
    major, minor = ver
    if major >= 6000 or (major, minor) >= (2019, 4):
        return f"{major}.{minor}"
    return ""


def _has_luma_addon(by_lower):
    return any(low.endswith(".addon64") and "luma" in low for low in by_lower)


def is_32bit(path):
    """Whether a Windows exe is 32-bit (its PE header says i386). False when it can't be read."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
            if head[:2] != b"MZ":
                return False
            pe = int.from_bytes(head[0x3C:0x40], "little")
            f.seek(pe)
            sig = f.read(6)
    except OSError:
        return False
    return sig[:4] == b"PE\0\0" and int.from_bytes(sig[4:6], "little") == 0x14C


def upscale_host(exe_dir):
    """(folder, exe, mod name) of a mod's upscaling program next to the game's exe (UPSCALE_HOSTS), or None."""
    for rel, mod in UPSCALE_HOSTS:
        path = os.path.join(exe_dir, rel)
        if os.path.isfile(path):
            return os.path.dirname(path), os.path.basename(path), mod
    return None


def not_working(exe_name):
    """Why OptiScaler can't run in this game on SteamOS (NOT_WORKING), or ""."""
    key = (exe_name or "").lower()
    if ds4_i18n.is_en():
        return NOT_WORKING_EN.get(key, "")
    return NOT_WORKING.get(key, "")


def blocked_message(anticheat):
    """The FSR 4.1 Lite widget's words for a game with anti-cheat."""
    return ds4_i18n.tr(
        f"检测到 {anticheat} 反作弊。注入 OptiScaler 可能导致封号，已自动阻止安装。",
        f"{anticheat} anti-cheat detected. Injecting OptiScaler could trigger a ban, so installs are blocked.",
    )


def _is_game_exe(name):
    low = name.lower()
    return low.endswith(".exe") and not any(p in low for p in NOT_GAME_EXE)


def analyze(install_dir, exe_path=None):
    """{exe_dir, exe_name, unreal, upscalers, anticheat, manual_optiscaler} for one game, or None without an exe."""
    upscalers, anticheat, candidates = set(), None, []
    for dirpath, dirs, files in _walk(install_dir):
        for d in dirs:
            anticheat = anticheat or ANTICHEAT_DIRS.get(d.lower())
        for f in files:
            low = f.lower()
            if low in UPSCALER_DLLS:
                upscalers.add(UPSCALER_DLLS[low])
            anticheat = anticheat or ANTICHEAT_FILES.get(low)
            if _is_game_exe(f):  # (an exe listed above, cs2.exe say, was matched on the line before)
                candidates.append((dirpath, f))
    if exe_path and os.path.isfile(exe_path):
        exe_dir, exe_name = os.path.dirname(exe_path), os.path.basename(exe_path)
    else:
        if not candidates:
            return None
        # Unreal: the root exe only launches <Project>/Binaries/Win64/<Project>-Win64-Shipping.exe, which is where
        # OptiScaler has to go. Otherwise the shallowest real exe, largest first (launchers are small).
        def rank(c):
            path = os.path.join(*c)
            parts = c[0].lower().split(os.sep)
            unreal = parts[-2:] in (["binaries", "win64"], ["binaries", "wingdk"])
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            return (not ("shipping" in c[1].lower() and unreal), not unreal, c[0].count(os.sep), -size)
        exe_dir, exe_name = min(candidates, key=rank)
        # An Unreal folder without a -Shipping exe can hold only tools (Phantom Blade Zero: a 5 MB 8za_v2.exe in
        # Binaries/Win64), with the game elsewhere (its 476 MB platform/steam/PBZ.exe, seen running on the device).
        # Then a far bigger exe is the game.
        if "shipping" not in exe_name.lower():
            def size(c):
                try:
                    return os.path.getsize(os.path.join(*c))
                except OSError:
                    return 0
            biggest = max(candidates, key=size)
            if size(biggest) >= 50 << 20 and size(biggest) >= 10 * size((exe_dir, exe_name)):
                exe_dir, exe_name = biggest
    anticheat = anticheat or ANTICHEAT_FILES.get(exe_name.lower())
    host = upscale_host(exe_dir)
    if host:  # a mod upscales in its own program: OptiScaler goes next to that one
        exe_dir, exe_name = host[0], host[1]
    parts = exe_dir.lower().split(os.sep)
    manual, hdr = _scan_manual_and_hdr(exe_dir)
    unity = detect_unity(exe_dir)
    return {
        "exe_dir": exe_dir, "exe_name": exe_name,
        "unreal": parts[-2:] in (["binaries", "win64"], ["binaries", "wingdk"]),
        "upscalers": sorted(upscalers), "anticheat": anticheat or "",
        "manual_optiscaler": manual,
        "ubisoft": ubisoft_connect(exe_dir),
        "bits32": is_32bit(os.path.join(exe_dir, exe_name)),
        "host": host[2] if host else "",
        "hdr": hdr,
        "unity": unity,
    }


ELSEWHERE = "FSR 4.1 Lite 安装在这款游戏的另一份副本目录里（游戏可能被迁移到了其他磁盘）。请先卸载再重新安装到当前目录。"
ELSEWHERE_EN = "FSR 4.1 Lite is installed in another copy of this game (it may have moved drives). Uninstall and reinstall into the active copy."
LINUX_BUILD = "当前安装的是 Linux 原生版，FSR 4.1 Lite 仅支持通过 Proton 运行的 Windows 版。请在 Steam 游戏属性 → 兼容性 中强制勾选 Proton Experimental 下载 Windows 版后，再到「更多」里重新扫描游戏库。"
LINUX_BUILD_EN = "This Steam game is installed as its native Linux build. For OptiScaler, force Proton Experimental in Steam Properties → Compatibility to download the Windows build, then Rescan library under More."


def elsewhere_text():
    return ds4_i18n.tr(ELSEWHERE, ELSEWHERE_EN)


def linux_build_text():
    return ds4_i18n.tr(LINUX_BUILD, LINUX_BUILD_EN)


def linux_build(install_dir, limit=400):
    """Whether a game folder holds a native Linux build: a Linux program (ELF) or Unity's UnityPlayer.so within two
    folders of the top. Only asked about games analyze found no Windows exe in (Over The Hill, Hollow Knight: Silksong:
    a Steam Deck installs the Linux version when a game has one). At most limit files are looked at."""
    base = install_dir.rstrip(os.sep).count(os.sep)
    seen = 0
    for dirpath, dirs, files in os.walk(install_dir):
        if dirpath.count(os.sep) - base >= 2:
            dirs[:] = []
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
        for f in files:
            low = f.lower()
            if low == "unityplayer.so" or low.endswith((".x86_64", ".x86")):
                return True
            if "." in f:  # Linux programs usually have no extension; this keeps the reads few
                continue
            seen += 1
            if seen > limit:
                return False
            try:
                with open(os.path.join(dirpath, f), "rb") as fh:
                    if fh.read(4) == b"\x7fELF":
                        return True
            except OSError:
                continue
    return False


def _manual_optiscaler(exe_dir):
    """OptiScaler already there from somewhere else (not our install): left alone until the player removes it
    (remove_manual). Any part of it counts (its loader DLL, its ini, its folder), except a log left on its own.
    Short-circuits on cheap filename/directory checks before reading any DLLs."""
    if os.path.isfile(os.path.join(exe_dir, META, "manifest.json")):
        return False
    try:
        by_lower = {n.lower(): n for n in os.listdir(exe_dir)}
    except OSError:
        return False
    for want in MANUAL_FILES:
        wl = want.lower()
        if wl not in _LOGS_ONLY and wl in by_lower and os.path.isfile(os.path.join(exe_dir, by_lower[wl])):
            return True
    for want in MANUAL_DIRS:
        wl = want.lower()
        if wl in by_lower and os.path.isdir(os.path.join(exe_dir, by_lower[wl])):
            return True
    for want in PROXY_NAMES + ("OptiScaler.dll", "OptiScaler.asi"):
        n = by_lower.get(want.lower())
        if n and os.path.isfile(os.path.join(exe_dir, n)) and _has_mark(os.path.join(exe_dir, n), b"OptiScaler"):
            return True
    n = by_lower.get("nvapi64.dll")
    return bool(n and os.path.isfile(os.path.join(exe_dir, n)) and _has_mark(os.path.join(exe_dir, n), b"fakenvapi"))


def _scan_manual_and_hdr(exe_dir):
    """Single-pass scan for both manual_optiscaler and hdr_tool in analyze(), reading each candidate DLL at most once."""
    manifest = load_manifest(exe_dir)
    ours = ((manifest or {}).get("proxy") or "").lower()
    has_manifest = manifest is not None
    try:
        by_lower = {n.lower(): n for n in os.listdir(exe_dir)}
    except OSError:
        return False, ""

    manual = False
    if not has_manifest:
        for want in MANUAL_FILES:
            wl = want.lower()
            if wl not in _LOGS_ONLY and wl in by_lower and os.path.isfile(os.path.join(exe_dir, by_lower[wl])):
                manual = True
                break
        if not manual:
            for want in MANUAL_DIRS:
                wl = want.lower()
                if wl in by_lower and os.path.isdir(os.path.join(exe_dir, by_lower[wl])):
                    manual = True
                    break

    hdr = ""
    hdr_set = {w.lower() for w in HDR_LOADER_NAMES + (RESHADE_DLL.lower(), SPECIALK_DLL.lower())}
    opti_set = {w.lower() for w in PROXY_NAMES + ("optiscaler.dll", "optiscaler.asi")}
    ordered = list(dict.fromkeys(
        [w.lower() for w in HDR_LOADER_NAMES + (RESHADE_DLL.lower(), SPECIALK_DLL.lower())]
        + ["optiscaler.dll", "optiscaler.asi", "nvapi64.dll"]
    ))
    for wl in ordered:
        need_hdr = not hdr and wl in hdr_set and wl != ours
        need_opti = not has_manifest and not manual and wl in opti_set
        need_fake = not has_manifest and not manual and wl == "nvapi64.dll"
        if not (need_hdr or need_opti or need_fake):
            continue
        n = by_lower.get(wl)
        if not n:
            continue
        path = os.path.join(exe_dir, n)
        if not os.path.isfile(path):
            continue
        marks = []
        if need_hdr:
            marks.extend((("specialk", SPECIALK_MARK), ("reshade", RESHADE_MARK)))
        if need_opti:
            marks.append(("opti", b"OptiScaler"))
        if need_fake:
            marks.append(("fakenvapi", b"fakenvapi"))
        hit = _find_marks(path, marks)
        if hit == "specialk":
            hdr = "specialk"
        elif hit == "reshade":
            hdr = "luma" if _has_luma_addon(by_lower) else "reshade"
        elif hit in ("opti", "fakenvapi"):
            manual = True
        if hdr and (has_manifest or manual):
            break
    return manual, hdr


# A manual OptiScaler install, as far as it can be told apart from the game's own files: games ship their own
# amd_fidelityfx_*, libxess and nvngx DLLs, so those stay. A DLL counts as OptiScaler's only with its name inside.
MANUAL_FILES = ("OptiScaler.ini", "OptiScaler.log", "fakenvapi.ini", "fakenvapi.log",
                "dlssg_to_fsr3_amd_is_better.dll", "dlssg_to_fsr3.log")
MANUAL_DIRS = ("OptiScaler", "D3D12_OptiScaler", "D3D12_Optiscaler")
_LOGS_ONLY = {"optiscaler.log", "fakenvapi.log", "dlssg_to_fsr3.log"}
_MARK_CHUNK = 4 * 1024 * 1024


def _find_marks(path, marks):
    """First matching key from marks = ((key, bytes), ...) in path, read once in overlapping chunks."""
    max_len = max((len(m) for _, m in marks), default=0)
    if not max_len:
        return None
    try:
        with open(path, "rb") as f:
            tail = b""
            while True:
                chunk = f.read(_MARK_CHUNK)
                if not chunk:
                    return None
                buf = tail + chunk
                for key, mark in marks:
                    if mark in buf:
                        return key
                tail = chunk[-max_len:]
    except OSError:
        return None


def _has_mark(path, mark):
    """Whether the file contains mark (read in chunks, overlapping so a mark across two isn't missed)."""
    return _find_marks(path, ((True, mark),)) is True


def manual_files(exe_dir):
    """The files and folders of a manual OptiScaler install in exe_dir (names relative to it); [] for our own setup."""
    if os.path.isfile(os.path.join(exe_dir, META, "manifest.json")):
        return []
    try:
        names = os.listdir(exe_dir)
    except OSError:
        return []
    by_lower = {n.lower(): n for n in names}
    found = []
    for want in MANUAL_FILES:
        n = by_lower.get(want.lower())
        if n and os.path.isfile(os.path.join(exe_dir, n)):
            found.append(n)
    for want in MANUAL_DIRS:
        n = by_lower.get(want.lower())
        if n and os.path.isdir(os.path.join(exe_dir, n)) and n not in found:
            found.append(n)
    for want in PROXY_NAMES + ("OptiScaler.dll", "OptiScaler.asi"):
        n = by_lower.get(want.lower())
        if n and os.path.isfile(os.path.join(exe_dir, n)) and _has_mark(os.path.join(exe_dir, n), b"OptiScaler"):
            found.append(n)
    n = by_lower.get("nvapi64.dll")
    if n and _has_mark(os.path.join(exe_dir, n), b"fakenvapi"):
        found.append(n)
    return found


def hdr_tool(exe_dir):
    """("luma", "reshade", or "specialk", file name) for an HDR/Luma mod in exe_dir: ReShade (or Luma + ReShade)
    or Special K under a loader name, or already named ReShade64.dll / SpecialK64.dll. None when there's neither."""
    ours = ((load_manifest(exe_dir) or {}).get("proxy") or "").lower()
    try:
        by_lower = {n.lower(): n for n in os.listdir(exe_dir)}
    except OSError:
        return None
    luma_present = _has_luma_addon(by_lower)
    marks = (("specialk", SPECIALK_MARK), ("reshade", RESHADE_MARK))
    for want in HDR_LOADER_NAMES + (RESHADE_DLL.lower(), SPECIALK_DLL.lower()):
        n = by_lower.get(want)
        if not n or n.lower() == ours or not os.path.isfile(os.path.join(exe_dir, n)):
            continue
        hit = _find_marks(os.path.join(exe_dir, n), marks)
        if hit:
            if hit == "reshade" and luma_present:
                return ("luma", n)
            return (hit, n)
    return None


def remove_manual(exe_dir, backup_dir):
    """A manual OptiScaler install moved out of exe_dir into backup_dir, nothing deleted (a note there says where each
    came from). Returns the moved names; raises InstallError for our own setup or when nothing is found."""
    found = manual_files(exe_dir)
    if not found:
        raise InstallError(ds4_i18n.tr(
            "此游戏目录中未找到其他来源安装的 OptiScaler。",
            "No OptiScaler from another install was found in this game's folder.",
        ))
    os.makedirs(backup_dir, exist_ok=True)
    moved = []
    for name in found:
        try:
            shutil.move(os.path.join(exe_dir, name), os.path.join(backup_dir, name))
        except OSError as e:
            err = e.strerror or e
            raise InstallError(ds4_i18n.tr(
                f"无法从游戏目录移出 {name}（{err}）。此前已有 {len(moved)} 个文件移至 {backup_dir}。",
                f"Couldn't move {name} out of the game's folder ({err}). {len(moved)} other file(s) are already in {backup_dir}.",
            )) from e
        moved.append(name)
    with open(os.path.join(backup_dir, "MOVED-FROM.txt"), "w", encoding="utf-8") as f:
        f.write("FSR 4.1 Lite moved these files out of\n" + exe_dir + "\nTo put them back, move them there again.\n\n"
                + "\n".join(moved) + "\n")
    return moved


_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}
_EDITIONS = ("directors cut", "director's cut", "ultimate edition", "definitive edition", "complete edition",
             "deluxe edition", "game of the year edition", "goty edition", "remastered", "enhanced edition",
             "anniversary edition", "standard edition", "gold edition", "premium edition")


def name_key(name):
    """The widget's CompatList.Key: letters and digits only, lower case, Roman numerals II to IX as numbers."""
    s = re.sub(r"\b(ix|viii|vii|vi|iv|v|iii|ii)\b", lambda m: _ROMAN[m.group(0)], name.lower())
    return "".join(c for c in unicodedata.normalize("NFKD", s) if c.isalnum())


def base_key(name):
    """The widget's CompatList.BaseKey: no edition words, years in brackets or trademark signs."""
    s = re.sub(r"\((19|20)\d\d\)", " ", name.lower().replace("’", "'"))
    for w in _EDITIONS:
        s = s.replace(w, " ")
    return name_key(re.sub("[™®©]", " ", s))


@functools.lru_cache(maxsize=4)
def _name_index(names):
    """Lookup tables for find_name, built once per list: exact keys, loose keys, and names with exactly one number
    keyed without it ("Resident Evil 9 Requiem" -> "residentevilrequiem", "9")."""
    exact, loose, no_number = {}, {}, {}
    for n in names:
        exact.setdefault(name_key(n), n)
        b = base_key(n)
        if len(b) >= 4:
            loose.setdefault(b, n)
        numbers = re.findall(r"\b\d+\b", n)
        if len(numbers) == 1:
            k = base_key(re.sub(r"\b\d+\b", " ", n))
            if len(k) >= 6:
                no_number.setdefault(k, []).append((n, numbers[0]))
    return exact, loose, no_number


def find_name(names, game_name, exe_name=None):
    """The widget's CompatList.Find over a tuple of list names: an exact or loose name match, or a store name without
    the list's number ("Resident Evil Village") when that number is in the exe (re8.exe), so "Forza Horizon 5" never
    finds "Forza Horizon 6". The list's name, or None."""
    key = name_key(game_name or "")
    if not key:
        return None
    exact, loose, no_number = _name_index(names)
    if key in exact:
        return exact[key]
    b = base_key(game_name)
    if len(b) >= 4 and b in loose:
        return loose[b]
    if not exe_name or len(b) < 6 or any(c.isdigit() for c in b) or len(no_number.get(b, [])) != 1:
        return None
    name, number = no_number[b][0]
    return name if number in re.findall(r"\d+", os.path.splitext(exe_name)[0]) else None


def needs_reframework(game_name, exe_name, path=None):
    """The widget's CompatList.NeedsREFramework over the pinned REFramework games, the exe rule, and compat.json."""
    if (exe_name or "").lower() in REFRAMEWORK_EXES or find_name(REFRAMEWORK_GAMES, game_name, exe_name) is not None:
        return True
    return bool(compat_meta(game_name, exe_name, path).get("reframework"))


# ---- OptiScaler's community Compatibility List: compat.json (bundled + optional manual runtime update) ----

BUNDLED_COMPAT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compat.json")
COMPAT_PATH = BUNDLED_COMPAT_PATH
_ACTIVE_COMPAT_PATH = None


def active_compat_path():
    return _ACTIVE_COMPAT_PATH or COMPAT_PATH


def set_compat_path(path=None):
    """Switch active compat.json path (e.g. runtime-updated copy in data_dir) and flush the lookup cache."""
    global _ACTIVE_COMPAT_PATH
    _ACTIVE_COMPAT_PATH = path or None
    _compat_load.cache_clear()


def compat_info(path=None):
    return ds4_compat.compat_info(path or active_compat_path())


@functools.lru_cache(maxsize=4)
def _compat_load(path):
    """(games_table, game_names, bridges_table, bridge_names) from compat.json; empty when unreadable.
    Supports legacy 3/4-element rows, schema v2 5-element rows, and schema v3 'bridges' list."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        games = raw.get("games", [])
        table = {}
        for g in games:
            if not (isinstance(g, list) and len(g) >= 3 and isinstance(g[0], str) and isinstance(g[2], list)):
                continue
            op = len(g) > 3 and g[3] is True
            meta = g[4] if len(g) > 4 and isinstance(g[4], dict) else {}
            table[g[0]] = (g[1], tuple(g[2]), op, meta)
        btable = {}
        for b in raw.get("bridges", []) if isinstance(raw.get("bridges"), list) else []:
            if not (isinstance(b, list) and len(b) >= 2 and isinstance(b[0], str) and isinstance(b[1], str)):
                continue
            info = b[2] if len(b) > 2 and isinstance(b[2], dict) else {}
            btable.setdefault(b[0], (b[1], info))
    except (OSError, ValueError, AttributeError, TypeError):
        table, btable = {}, {}
    return table, tuple(table), btable, tuple(btable)


def _compat(path=None):
    table, names, _, _ = _compat_load(path or active_compat_path())
    return table, names


def compat_bridge(game_name, exe_name=None, path=None):
    """Lookup a game in the Wiki's 3 bridge/mod tables ('unity', 'luma_ue', 'mod'). Returns {kind, info} or {}."""
    _, _, btable, bnames = _compat_load(path or active_compat_path())
    name = find_name(bnames, game_name, exe_name) if bnames else None
    if not name:
        return {}
    kind, info = btable[name]
    return {"kind": kind, "info": dict(info)}


def compat_meta(game_name, exe_name=None, path=None):
    """Structured SteamOS/FSR 4 rules dict from compat.json for one game, or {}."""
    table, names = _compat(path)
    name = find_name(names, game_name, exe_name) if names else None
    return table[name][3] if name else {}


def compat_proxy(game_name, exe_name=None, path=None):
    """Linux/community-recommended proxy DLL name from compat.json, or None."""
    proxy = compat_meta(game_name, exe_name, path).get("proxy")
    return proxy if proxy in PROXY_NAMES else None


def compat_ini(game_name, exe_name=None, path=None):
    """Validated [(section, key, value), ...] INI overrides from compat.json for this game."""
    raw = compat_meta(game_name, exe_name, path).get("ini")
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, (list, tuple)) and len(item) == 3 and all(isinstance(x, str) and x for x in item):
            out.append((item[0], item[1], item[2]))
    return out


def compat_text(game_name, exe_name, path=None):
    """The widget's card line from the Compatibility List: a warning for "not working" or "mixed", else the upscaler
    inputs the community found working; "" for a game the list doesn't have."""
    table, names = _compat(path)
    name = find_name(names, game_name, exe_name) if names else None
    if not name:
        return ""
    state, inputs, _optipatcher, _meta = table[name]
    if state == "not_working":
        return ds4_i18n.tr("OptiScaler 社区反馈：此游戏目前无法运行。", "OptiScaler community list: reported as not working.")
    if state == "mixed":
        return ds4_i18n.tr("OptiScaler 社区反馈：此游戏兼容性表现不一。", "OptiScaler community list: mixed compatibility.")
    if not inputs:
        return ""
    return ds4_i18n.tr("社区实测可用超分：" + "、".join(inputs), "Community-tested inputs: " + ", ".join(inputs))


# Games Steam Machine Life saw run FSR 4.1.2 Lite on a Steam Machine (its OptiScaler log, 2026-11-07 to 11-12; the
# README's "Tested on my Steam Machine"), with the upscaler picked in the game ("" = not noted).
# Store names; find_name matches them like the Compatibility List (editions, trademark signs, numbers).
TESTED = {
    "007 First Light": "FSR", "Assassin's Creed Black Flag Resynced": "FSR", "Assassin's Creed Mirage": "FSR or XeSS",
    "Baldur's Gate 3": "DLSS on DirectX 11", "Black Myth: Wukong": "FSR 4", "Borderlands 4": "FSR", "Control": "DLSS",
    "Crimson Desert": "AMD FSR Upscaling 4.1", "Cyberpunk 2077": "FSR 4", "Dying Light: The Beast": "FSR",
    "God of War": "DLSS", "Grand Theft Auto IV: The Complete Edition": "DLSS-IV's DLSS or FSR",
    "Kingdom Come: Deliverance II": "FSR", "Monster Hunter Wilds": "FSR", "over the hill": "FSR", "Palworld": "DLSS",
    "Palworld / パルワールド": "DLSS", "PAYDAY 3": "FSR", "Phantom Blade Zero": "FSR",
    "Ratchet & Clank: Rift Apart": "FSR", "Red Dead Redemption 2": "FSR 2.0 on DirectX 12",
    "Resident Evil Requiem": "FSR", "STAR WARS Jedi: Survivor": "DLSS", "StupidNeverDies": "DLSS",
    "The Witcher 3: Wild Hunt": "FSR", "UNCHARTED: Legacy of Thieves Collection": "FSR 2", "VOID/BREAKER": "FSR",
}


def tested_text(game_name, exe_name=None):
    """The card's verified-working note, or "" for a game not on the verified list yet."""
    name = find_name(tuple(TESTED), game_name, exe_name)
    if name is None:
        return ""
    pick = TESTED[name]
    return ds4_i18n.tr(
        "实测可运行 FSR 4.1 Lite" + (f"（游戏内选择 {pick}）。" if pick else "。"),
        "Verified working with FSR 4.1 Lite" + (f" (pick {pick} in-game)." if pick else "."),
    )


def needs_optipatcher(game_name, exe_name, path=None):
    """The Compatibility List marks this game as OptiPatcher-supported (the widget's CompatEntry.OptiPatcher)."""
    table, names = _compat(path)
    name = find_name(names, game_name, exe_name) if names else None
    return bool(name and table[name][2])


def reframework_artifacts(exe_dir):
    """REFramework's runtime files next to the exe: its reframework folder and *_fw_config / *_fw_log files."""
    try:
        names = os.listdir(exe_dir)
    except OSError:
        return []
    return sorted(n for n in names if n.lower() == "reframework" or
                  re.match(r"^(re\d*_?framework.*|[a-z0-9]+_fw_(config|log).*)\.(txt|log|json)$", n, re.I))


def ubisoft_connect(exe_dir):
    """Ubisoft Connect's API loader is next to the game's exe (UBISOFT_FILES)."""
    try:
        return any(n.lower() in UBISOFT_FILES for n in os.listdir(exe_dir))
    except OSError:
        return False


def tips(exe_name, upscalers, game_name="", ubisoft=False, hdr="", path=None, unity=""):
    """The widget's game card lines: no upscaler files, REFramework, OptiPatcher, SteamOS/FSR 4 compat hints,
    Wiki bridge hints (Unity/Luma UE/3rd-party mods), and HDR/Luma coexistence tips."""
    en = ds4_i18n.is_en()
    parts = []
    if hdr == "specialk":
        parts.append(SPECIALK_TIP_EN if en else SPECIALK_TIP)
    elif hdr == "luma":
        parts.append(LUMA_TIP_EN if en else LUMA_TIP)
    elif hdr == "reshade":
        parts.append(RESHADE_TIP_EN if en else RESHADE_TIP)
    bridge = compat_bridge(game_name, exe_name, path) if game_name else {}
    if not upscalers:
        if bridge:
            bt = ds4_compat.format_bridge_tip(bridge["kind"], bridge.get("info"))
            if bt:
                parts.append(bt)
        elif unity:
            parts.append(UNITY_BRIDGE_TIP_EN if en else UNITY_BRIDGE_TIP)
        else:
            parts.append(NO_UPSCALER_TIP_EN if en else NO_UPSCALER_TIP)
    elif bridge and bridge["kind"] == "unity" and unity:
        bt = ds4_compat.format_bridge_tip("unity", bridge.get("info"))
        if bt:
            parts.append(bt)
    if needs_reframework(game_name, exe_name, path):
        parts.append(REFRAMEWORK_TIP_EN if en else REFRAMEWORK_TIP)
    if needs_optipatcher(game_name, exe_name, path):
        others = [u for u in ("FSR", "XeSS") if any(x.startswith(u) for x in upscalers or [])]
        if others:
            tpl = OPTIPATCHER_EXTRA_TIP_EN if en else OPTIPATCHER_EXTRA_TIP
            parts.append(tpl.format(pick=" or ".join(others)))
        else:
            parts.append(OPTIPATCHER_TIP_EN if en else OPTIPATCHER_TIP)
    exe_low = (exe_name or "").lower()
    gtip = (GAME_TIPS_EN if en else GAME_TIPS).get(exe_low)
    if gtip:
        parts.append(gtip)
    meta = compat_meta(game_name, exe_name, path)
    if meta:
        parts.extend(ds4_compat.format_meta_tips(
            meta,
            skip_ini_note=exe_low in GAME_TIPS,
            skip_proxy_note=exe_low in LOADER_RULES,
        ))
    if ubisoft:
        parts.append(UBISOFT_TIP_EN if en else UBISOFT_TIP)
    return " ".join(parts)


def exe_imports(path):
    """DLL names a Windows exe imports or delay-loads, lower case (the widget's ExeImports). Read with seeks, so a
    150 MB Unreal exe isn't loaded whole. Never raises: an unreadable or odd file gives an empty set."""
    out = set()
    try:
        with open(path, "rb") as f:
            def at(off, n):
                f.seek(off)
                return f.read(n)

            def u32(b, i):
                return int.from_bytes(b[i:i + 4], "little")

            head = at(0, 64)
            if len(head) < 64 or head[:2] != b"MZ":
                return out
            pe = u32(head, 0x3C)
            hdr = at(pe, 24)
            if len(hdr) < 24 or hdr[:4] != b"PE\0\0":
                return out
            sections, opt_size = int.from_bytes(hdr[6:8], "little"), int.from_bytes(hdr[20:22], "little")
            opt = pe + 24
            dirs = opt + (112 if at(opt, 2) == b"\x0b\x02" else 96)
            table = at(opt + opt_size, 40 * min(sections, 96))
            secs = [(u32(s, 12), max(u32(s, 8), u32(s, 16)), u32(s, 20))
                    for s in (table[i:i + 40] for i in range(0, len(table) - 39, 40))]

            def offset(rva):
                return next((rva - va + raw for va, size, raw in secs if va <= rva < va + size), -1)

            entries = at(dirs, 14 * 8)
            # regular imports: 20-byte descriptors, name RVA at 12; delay-load: 32-byte descriptors, name RVA at 4
            for index, size, name_at in ((1, 20, 12), (13, 32, 4)):
                rva = u32(entries, index * 8)
                start = offset(rva) if rva else -1
                for n in range(512 if start >= 0 else 0):
                    desc = at(start + n * size, size)
                    name_rva = u32(desc, name_at) if len(desc) == size else 0
                    if not name_rva:
                        break
                    o = offset(name_rva)
                    raw = at(o, 256) if o >= 0 else b""
                    end = raw.find(b"\0")
                    if end > 0:
                        out.add(raw[:end].decode("ascii", "replace").lower())
    except (OSError, ValueError, OverflowError):
        pass
    return out


def game_inputs(exe_dir, exe_name, upscalers):
    """Extra OptiScaler input settings from what the scan found (the widget's InstallConfig.Fsr2Inputs):
    no upscaler files at all: Fsr2Pattern/Fsr3Pattern, OptiScaler searches the exe for built-in FSR 2 and 3 (loads a
    little slower, so only for these games); an FSR 2 DLL in a DX11 or Vulkan game: that API's FSR 2 inputs, as
    OptiScaler hooks DX12 FSR 2 by default. The widget reads the API from the running game; the plugin installs before
    the game runs, so it reads it from the exe's imports (no answer when the exe loads its renderer at runtime)."""
    if not upscalers:
        return [("Inputs", "Fsr2Pattern", "true"), ("Inputs", "Fsr3Pattern", "true")]
    if "FSR 2" not in upscalers or not exe_name:
        return []
    imports = exe_imports(os.path.join(exe_dir, exe_name))
    if "d3d12.dll" in imports:
        return []
    if "vulkan-1.dll" in imports:
        return [("Inputs", "UseFsr2VulkanInputs", "true")]
    if "d3d11.dll" in imports:
        return [("Inputs", "UseFsr2Dx11Inputs", "true")]
    return []


def pick_proxy(exe_dir, exe_name, tried=(), remembered=None, game_name=""):
    """The loader name for this game, the first free in the folder and not tried yet (the widget's PickProxyName):
    the SteamOS rule (LOADER_RULES), then the name that worked last time (LoaderMemory), then the Linux/community
    recommendation from compat.json, then the usual order. When a name was already skipped, names the exe imports go
    first: Windows loads those from the game folder at startup, before anything can skip them (OrderForExe)."""
    order = list(PROXY_NAMES)
    if tried and exe_name:
        imports = exe_imports(os.path.join(exe_dir, exe_name))
        order = [n for n in order if n in imports] + [n for n in order if n not in imports]
    c_proxy = compat_proxy(game_name, exe_name) if game_name else None
    first = list(dict.fromkeys(
        n for n in (LOADER_RULES.get((exe_name or "").lower()), remembered, c_proxy) if n in PROXY_NAMES
    ))
    for name in first + [n for n in order if n not in first]:
        if name in tried:
            continue
        if not os.path.exists(os.path.join(exe_dir, name)):
            return name
    return None


# ---- ini (OptiScaler.ini is CRLF, sections in brackets; keys we set are replaced or added in their section) ----

def set_ini(path, values):
    try:
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    nl = "\r\n" if "\r\n" in text or not text else "\n"
    lines = text.splitlines()
    for section, key, value in values:
        start = next((i for i, l in enumerate(lines) if l.strip().lower() == f"[{section.lower()}]"), None)
        if start is None:
            lines += ["", f"[{section}]", f"{key}={value}"]
            continue
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
        for i in range(start + 1, end):
            if re.match(rf"\s*{re.escape(key)}\s*=", lines[i], re.I):
                lines[i] = f"{key}={value}"
                break
        else:
            lines.insert(end, f"{key}={value}")
    new = nl.join(lines) + nl
    if new == text:
        return  # nothing changed: no write (every game's ini is refreshed each time the plugin loads)
    tmp = path + ".ds4-tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(new)
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


# ---- install / uninstall ----

class InstallError(Exception):
    pass


def install(exe_dir, exe_name, package_dir, fsr4_files, settings, proxy=None, upscalers=None, remembered=None,
            reframework=None, build="", ref_build="", game_name=""):
    """Copies OptiScaler (OptiScaler.dll under the proxy name), the FSR 4 files into its subfolder and the settings,
    plus the game's input settings when its upscalers are given (game_inputs), and REFramework's dinput8.dll when its
    path is given (the widget's AddREFramework; a dinput8.dll the game already has is left alone).
    Returns the manifest: created files, backed-up files, proxy name, "reframework" true when it was added, and the
    OptiScaler and REFramework builds it copied (opti_build, ref_build: update_opti brings them up to date).
    ReShade already in the game (hdr_tool) is shared: renamed ReShade64.dll, OptiScaler takes its loader name and loads
    it ("reshade_from" in the manifest, put back at uninstall). Special K keeps its name and OptiScaler takes the next
    free one (pick_proxy skips names that are taken). Rolls back on failure."""
    tool = hdr_tool(exe_dir)
    luma = bool(tool and tool[0] == "luma")
    reshade = bool(tool and tool[0] in ("reshade", "luma"))
    reshade_from = tool[1] if reshade and tool[1].lower() != RESHADE_DLL.lower() else None
    if reshade_from and os.path.lexists(os.path.join(exe_dir, RESHADE_DLL)):
        raise InstallError(ds4_i18n.tr(
            f"此游戏目录存在两份 ReShade（{reshade_from} 与 {RESHADE_DLL}），请保留其中一份后重试。",
            f"ReShade is in this game twice ({reshade_from} and {RESHADE_DLL}). Keep one and try again.",
        ))
    if not proxy and reshade_from and reshade_from.lower() in PROXY_NAMES \
            and not LOADER_RULES.get((exe_name or "").lower()):
        proxy = reshade_from.lower()  # the name the launch options already load
    proxy = proxy or pick_proxy(exe_dir, exe_name, remembered=remembered, game_name=game_name)
    if not proxy:
        raise InstallError(ds4_i18n.tr(
            "此游戏目录中所有可用的代理 DLL 文件名均已被占用。",
            "Every name OptiScaler can load under is already taken in this game's folder.",
        ))
    meta = os.path.join(exe_dir, META)
    manifest = {"proxy": proxy, "created": [], "backups": [], "exe_name": exe_name, "opti_build": build,
                "reshade": reshade, "luma": luma}
    if game_name:
        manifest["game_name"] = game_name
    plan = []
    for dirpath, _dirs, files in os.walk(package_dir):
        for f in files:
            rel = os.path.relpath(os.path.join(dirpath, f), package_dir)
            if f.lower() in SKIP_PACKAGE_FILES or f.startswith("!!"):
                continue
            plan.append((os.path.join(dirpath, f), proxy if rel.lower() == "optiscaler.dll" else rel))
    for src in fsr4_files:
        plan.append((src, os.path.join(SUBFOLDER, os.path.basename(src))))
    if reframework and not os.path.lexists(os.path.join(exe_dir, "dinput8.dll")):
        plan.append((reframework, "dinput8.dll"))
        manifest["reframework"] = True
        manifest["ref_build"] = ref_build
        # REFramework's own files from before (the player's earlier REFramework) are kept at uninstall
        manifest["reframework_preexisting"] = reframework_artifacts(exe_dir)
    try:
        os.makedirs(meta, exist_ok=True)
        if reshade_from:
            manifest["reshade_from"] = reshade_from
            _save(meta, manifest)  # recorded first, so a rollback gives ReShade its name back
            os.replace(os.path.join(exe_dir, reshade_from), os.path.join(exe_dir, RESHADE_DLL))
        for src, rel in plan:
            dst = os.path.join(exe_dir, rel)
            if os.path.lexists(dst):
                backup = os.path.join(meta, "backup", rel)
                os.makedirs(os.path.dirname(backup), exist_ok=True)
                shutil.move(dst, backup)
                manifest["backups"].append(rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            manifest["created"].append(rel)
            _save(meta, manifest)
        ini = os.path.join(exe_dir, "OptiScaler.ini")
        if "OptiScaler.ini" not in manifest["created"]:
            manifest["created"].append("OptiScaler.ini")
        set_ini(ini, ini_settings(**settings, font_known=overlay_font_known(exe_dir)) + game_values(exe_dir, exe_name, game_name) + (
            game_inputs(exe_dir, exe_name, upscalers) if upscalers is not None else []) + (
            LUMA_INI if manifest.get("luma") else RESHADE_INI if manifest["reshade"] else []))
        if manifest.get("reframework") and REFRAMEWORK_CONFIG not in manifest["reframework_preexisting"]:
            # REFramework opens its menu on every launch; with RememberMenuState it starts closed (Insert opens it)
            _set_lines(os.path.join(exe_dir, REFRAMEWORK_CONFIG), {"REFrameworkConfig_RememberMenuState": "true",
                                                                    "REFrameworkConfig_MenuOpen": "false"})
        _save(meta, manifest)
    except OSError as e:
        try:
            uninstall(exe_dir, manifest)
        except OSError:
            pass
        raise InstallError(ds4_i18n.tr(
            f"无法将 OptiScaler 复制到游戏目录（{e.strerror or e}）。",
            f"Couldn't copy OptiScaler into the game folder ({e.strerror or e}).",
        )) from e
    return manifest


def _place(exe_dir, meta, manifest, src, rel):
    """src copied to rel in the game folder, tracked like install's files: a file that isn't ours yet is backed up
    first, so uninstall puts it back."""
    dst = os.path.join(exe_dir, rel)
    changed_meta = False
    if rel not in manifest["created"]:
        if os.path.lexists(dst):
            backup = os.path.join(meta, "backup", rel)
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            shutil.move(dst, backup)
            manifest["backups"].append(rel)
        manifest["created"].append(rel)
        changed_meta = True
    if changed_meta:
        _save(meta, manifest)  # persisted before writing so a mid-update failure never orphans a backup
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".ds4-new"
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    finally:
        if os.path.lexists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def repair(exe_dir, package_dir, fsr4_files, settings, reframework=None, optipatcher=None, upscalers=None,
           game_name="", unity_bridge_asi=None, unity_bridge_ini=None):
    """What a game update or Steam's file check undid, put back: each file the setup made that's gone, and the loader
    DLL when Steam put the game's own file of that name back over it (a different size than OptiScaler's). Leaves a
    game whose folder is gone (uninstalled) alone. Returns the files put back."""
    manifest = load_manifest(exe_dir)
    if not manifest or not manifest.get("proxy") or not os.path.isdir(exe_dir):
        return []
    _move_old_optipatcher(exe_dir, manifest)
    # Fast path: stat only created files + proxy size before walking package_dir (saves disk I/O when healthy).
    created = manifest.get("created", [])
    proxy_rel = manifest["proxy"]
    opti_src = os.path.join(package_dir, "OptiScaler.dll")
    opti_size = os.path.getsize(opti_src) if os.path.isfile(opti_src) else None
    needs_work = False
    for rel in created:
        dst = os.path.join(exe_dir, rel)
        if not os.path.lexists(dst):
            needs_work = True
            break
        if rel == proxy_rel and opti_size is not None and os.path.isfile(dst) and os.path.getsize(dst) != opti_size:
            needs_work = True
            break
    if not needs_work:
        return []
    sources = {}
    for dirpath, _dirs, files in os.walk(package_dir):
        for f in files:
            rel = os.path.relpath(os.path.join(dirpath, f), package_dir)
            if f.lower() in SKIP_PACKAGE_FILES or f.startswith("!!") or rel.lower() == "optiscaler.ini":
                continue
            sources[manifest["proxy"] if rel.lower() == "optiscaler.dll" else rel] = os.path.join(dirpath, f)
    for src in fsr4_files:
        sources[os.path.join(SUBFOLDER, os.path.basename(src))] = src
    if manifest.get("reframework") and reframework and os.path.isfile(reframework):
        sources["dinput8.dll"] = reframework
    if manifest.get("optipatcher") and optipatcher and os.path.isfile(optipatcher):
        sources[OPTIPATCHER_REL] = optipatcher
    if manifest.get("unity_bridge") and unity_bridge_asi and os.path.isfile(unity_bridge_asi):
        sources[UNITY_BRIDGE_REL] = unity_bridge_asi
    if manifest.get("unity_bridge") and unity_bridge_ini and os.path.isfile(unity_bridge_ini):
        sources[UNITY_BRIDGE_INI_REL] = unity_bridge_ini
    put_back = []
    for rel in manifest.get("created", []):
        dst = os.path.join(exe_dir, rel)
        src = sources.get(rel)
        if rel == "OptiScaler.ini":
            if not os.path.isfile(dst):
                template = os.path.join(package_dir, "OptiScaler.ini")
                if os.path.isfile(template):
                    shutil.copyfile(template, dst)
                exe_name = manifest.get("exe_name", "")
                gname = game_name or manifest.get("game_name", "")
                set_ini(dst, ini_settings(**settings, font_known=overlay_font_known(exe_dir)) +
                        game_values(exe_dir, exe_name, gname) +
                        (game_inputs(exe_dir, exe_name, upscalers) if upscalers is not None else []) +
                        (OPTIPATCHER_INI if (manifest.get("optipatcher") or manifest.get("unity_bridge")) else []) +
                        (LUMA_INI if manifest.get("luma") else RESHADE_INI if manifest.get("reshade") else []))
                put_back.append(rel)
            continue
        if rel == UNITY_BRIDGE_INI_REL and not os.path.isfile(dst) and manifest.get("unity_bridge"):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if src and os.path.isfile(src):
                shutil.copyfile(src, dst)
            set_ini(dst, [(UNITY_BRIDGE_SECTION, "ForceTaa", "true" if manifest.get("unity_force_taa") else "false")])
            put_back.append(rel)
            continue
        if not src or not os.path.isfile(src):
            continue
        replaced = rel == manifest["proxy"] and os.path.isfile(dst) and os.path.getsize(dst) != os.path.getsize(src)
        if not os.path.lexists(dst) or replaced:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".ds4-new"
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            put_back.append(rel)
    return put_back


def _move_old_optipatcher(exe_dir, manifest):
    """A 2.2.25 setup's plugins/OptiPatcher.asi (next to the exe, where OptiScaler never looks) moved into
    OptiScaler/plugins, the manifest updated, a file of the player's that was backed up there put back, and the old
    plugins folder removed when it's left empty. The player's other files there stay. True when something moved."""
    if OLD_OPTIPATCHER_REL not in manifest.get("created", []):
        return False
    old, new = os.path.join(exe_dir, OLD_OPTIPATCHER_REL), os.path.join(exe_dir, OPTIPATCHER_REL)
    if os.path.isfile(old):
        os.makedirs(os.path.dirname(new), exist_ok=True)
        os.replace(old, new)
    manifest["created"] = [r for r in manifest["created"] if r != OLD_OPTIPATCHER_REL]
    if os.path.isfile(new) and OPTIPATCHER_REL not in manifest["created"]:
        manifest["created"].append(OPTIPATCHER_REL)
    meta = os.path.join(exe_dir, META)
    if OLD_OPTIPATCHER_REL in manifest.get("backups", []):
        backup = os.path.join(meta, "backup", OLD_OPTIPATCHER_REL)
        if os.path.lexists(backup) and not os.path.lexists(old):
            shutil.move(backup, old)
        manifest["backups"] = [r for r in manifest["backups"] if r != OLD_OPTIPATCHER_REL]
    try:
        os.rmdir(os.path.dirname(old))  # only when empty: the player's own plugins stay
    except OSError:
        pass
    _save(meta, manifest)
    return True


def move_old_optipatcher(exe_dir):
    """_move_old_optipatcher for a set-up game folder. True when something moved."""
    manifest = load_manifest(exe_dir)
    return bool(manifest and _move_old_optipatcher(exe_dir, manifest))


def add_optipatcher(exe_dir, asi, tag):
    """OptiPatcher put next to a set-up game's OptiScaler (plugins/OptiPatcher.asi, LoadAsiPlugins=true), or brought to
    another release. Tracked in the manifest, so uninstall and repair handle it. False when the game isn't set up here
    or already has that release."""
    manifest = load_manifest(exe_dir)
    if not manifest or not manifest.get("proxy") or not tag or not os.path.isfile(asi):
        return False
    _move_old_optipatcher(exe_dir, manifest)
    if manifest.get("optipatcher") == tag and os.path.isfile(os.path.join(exe_dir, OPTIPATCHER_REL)):
        return False
    meta = os.path.join(exe_dir, META)
    _place(exe_dir, meta, manifest, asi, OPTIPATCHER_REL)
    set_ini(os.path.join(exe_dir, "OptiScaler.ini"), OPTIPATCHER_INI)
    manifest["optipatcher"] = tag
    _save(meta, manifest)
    return True


def _track_existing_for_edit(exe_dir, meta, manifest, rel):
    """Ensure rel is tracked in manifest['created'] before modifying it in place.
    If rel already exists on disk and wasn't created by this plugin yet, copy the untouched original to
    .deckscale4/backup/<rel> first so remove_unity_bridge() / uninstall() can restore it losslessly."""
    if rel in manifest["created"]:
        return
    dst = os.path.join(exe_dir, rel)
    if os.path.lexists(dst):
        backup = os.path.join(meta, "backup", rel)
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        shutil.copy2(dst, backup, follow_symlinks=False)
        if rel not in manifest["backups"]:
            manifest["backups"].append(rel)
    manifest["created"].append(rel)
    _save(meta, manifest)


def add_unity_bridge(exe_dir, asi, ini_src, tag, force_taa=False):
    """Place UnityUpscalerBridge.asi (+ UnityUpscalerBridge.ini) into OptiScaler/plugins/ and enable LoadAsiPlugins.
    Tracked in manifest.json (backing up any pre-existing user .asi/.ini before touching them) so remove_unity_bridge()
    and uninstall() restore originals cleanly. Returns True when changed."""
    manifest = load_manifest(exe_dir)
    if not manifest or not manifest.get("proxy") or not tag or not os.path.isfile(asi):
        return False
    meta = os.path.join(exe_dir, META)
    asi_dst = os.path.join(exe_dir, UNITY_BRIDGE_REL)
    ini_dst = os.path.join(exe_dir, UNITY_BRIDGE_INI_REL)
    changed = False
    if manifest.get("unity_bridge") != tag or not os.path.isfile(asi_dst):
        _place(exe_dir, meta, manifest, asi, UNITY_BRIDGE_REL)
        manifest["unity_bridge"] = tag
        changed = True
    if not os.path.isfile(ini_dst):
        if ini_src and os.path.isfile(ini_src):
            _place(exe_dir, meta, manifest, ini_src, UNITY_BRIDGE_INI_REL)
        else:
            os.makedirs(os.path.dirname(ini_dst), exist_ok=True)
            _track_existing_for_edit(exe_dir, meta, manifest, UNITY_BRIDGE_INI_REL)
        changed = True
    else:
        # User already has UnityUpscalerBridge.ini (not created by us): back up untouched original BEFORE editing.
        _track_existing_for_edit(exe_dir, meta, manifest, UNITY_BRIDGE_INI_REL)
    set_ini(ini_dst, [(UNITY_BRIDGE_SECTION, "ForceTaa", "true" if force_taa else "false")])
    set_ini(os.path.join(exe_dir, "OptiScaler.ini"), OPTIPATCHER_INI)
    if manifest.get("unity_force_taa") != bool(force_taa):
        manifest["unity_force_taa"] = bool(force_taa)
        changed = True
    _save(meta, manifest)
    return changed


def set_unity_bridge_ini(exe_dir, force_taa):
    """Update ForceTaa in OptiScaler/plugins/UnityUpscalerBridge.ini for an installed game."""
    manifest = load_manifest(exe_dir)
    if not manifest or not manifest.get("unity_bridge"):
        return False
    meta = os.path.join(exe_dir, META)
    ini_dst = os.path.join(exe_dir, UNITY_BRIDGE_INI_REL)
    os.makedirs(os.path.dirname(ini_dst), exist_ok=True)
    _track_existing_for_edit(exe_dir, meta, manifest, UNITY_BRIDGE_INI_REL)
    set_ini(ini_dst, [(UNITY_BRIDGE_SECTION, "ForceTaa", "true" if force_taa else "false")])
    manifest["unity_force_taa"] = bool(force_taa)
    _save(meta, manifest)
    return True


def remove_unity_bridge(exe_dir):
    """Remove only plugin-tracked UnityUpscalerBridge.asi/.ini and restore any backed-up user originals."""
    manifest = load_manifest(exe_dir)
    if not manifest or not manifest.get("unity_bridge"):
        return False
    meta = os.path.join(exe_dir, META)
    created = set(manifest.get("created", []))
    backups = set(manifest.get("backups", []))
    for rel in (UNITY_BRIDGE_REL, UNITY_BRIDGE_INI_REL):
        path = os.path.join(exe_dir, rel)
        bk = os.path.join(meta, "backup", rel)
        if rel in backups:
            if not os.path.lexists(bk):
                # Never delete the live file if its original backup is unexpectedly missing
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            try:
                os.replace(bk, path)
            except OSError:
                if os.path.isfile(path) or os.path.islink(path):
                    os.remove(path)
                shutil.move(bk, path)
            manifest["backups"] = [r for r in manifest["backups"] if r != rel]
            manifest["created"] = [r for r in manifest.get("created", []) if r != rel]
        elif rel in created:
            try:
                if os.path.isfile(path) or os.path.islink(path):
                    os.remove(path)
            except OSError:
                pass
            manifest["created"] = [r for r in manifest.get("created", []) if r != rel]
        # Else: untracked user file not created or backed up by this plugin -> leave strictly untouched.
    manifest.pop("unity_bridge", None)
    manifest.pop("unity_force_taa", None)
    if not manifest.get("optipatcher"):
        set_ini(os.path.join(exe_dir, "OptiScaler.ini"), [("Plugins", "LoadAsiPlugins", "auto")])
    _save(meta, manifest)
    return True


def sync_game_components(exe_dir, package_dir, fsr4_files, settings, optipatcher_asi=None, optipatcher_tag=None,
                         upscalers=None, build="", game_name="", ensure_optipatcher=False, refresh_ini=False,
                         unity_bridge_asi=None, unity_bridge_ini=None, unity_bridge_tag=None):
    """Update an already-installed game's OptiScaler (and OptiPatcher when used) to the current local cache,
    preserving OptiScaler.ini user settings and backups while removing orphaned files from older OptiScaler builds.
    When ensure_optipatcher=True (e.g. compat.json newly marks the game), provisions OptiPatcher.asi as well.
    When refresh_ini=True (e.g. compat.json rules updated), re-applies game_values to OptiScaler.ini.
    Returns (changed: bool, freed_bytes: int)."""
    manifest = load_manifest(exe_dir)
    if not manifest or not manifest.get("proxy") or not os.path.isdir(exe_dir):
        return False, 0
    _move_old_optipatcher(exe_dir, manifest)
    meta = os.path.join(exe_dir, META)
    proxy = manifest["proxy"]
    exe_name = manifest.get("exe_name", "")
    gname = game_name or manifest.get("game_name", "")
    if gname and manifest.get("game_name") != gname:
        manifest["game_name"] = gname
        _save(meta, manifest)
    changed = False
    freed = 0

    if build and os.path.isdir(package_dir) and manifest.get("opti_build") != build:
        new_plan = []
        new_rels = set()
        for dirpath, _dirs, files in os.walk(package_dir):
            for f in files:
                rel = os.path.relpath(os.path.join(dirpath, f), package_dir)
                if f.lower() in SKIP_PACKAGE_FILES or f.startswith("!!"):
                    continue
                target_rel = proxy if rel.lower() == "optiscaler.dll" else rel
                new_rels.add(target_rel.lower())
                if rel.lower() == "optiscaler.ini" and os.path.isfile(os.path.join(exe_dir, "OptiScaler.ini")):
                    continue  # Preserve existing OptiScaler.ini (re-applied below)
                new_plan.append((os.path.join(dirpath, f), target_rel))

        # Keep FSR 4 files, REFramework, OptiPatcher, UnityUpscalerBridge, OptiScaler.ini, and backed-up originals
        fsr4_rels = {os.path.join(SUBFOLDER, os.path.basename(s)).lower() for s in (fsr4_files or [])}
        keep_rels = new_rels | fsr4_rels | {
            "optiscaler.ini", "dinput8.dll", OPTIPATCHER_REL.lower(),
            UNITY_BRIDGE_REL.lower(), UNITY_BRIDGE_INI_REL.lower(),
        }
        backups_low = {r.lower() for r in manifest.get("backups", [])}

        for src, rel in new_plan:
            _place(exe_dir, meta, manifest, src, rel)

        # Clean up orphaned files from older OptiScaler versions that no longer exist in the new build
        removed_rels = []
        for rel in list(manifest.get("created", [])):
            rl = rel.lower()
            if rl in keep_rels or rl in backups_low:
                continue
            path = os.path.join(exe_dir, rel)
            try:
                if os.path.isfile(path) or os.path.islink(path):
                    freed += os.lstat(path).st_size
                    os.remove(path)
                removed_rels.append(rel)
            except OSError:
                pass
        if removed_rels:
            rem_set = set(removed_rels)
            manifest["created"] = [r for r in manifest.get("created", []) if r not in rem_set]
            for rel in removed_rels:
                d = os.path.dirname(os.path.join(exe_dir, rel))
                while d.startswith(exe_dir + os.sep):
                    try:
                        os.rmdir(d)
                    except OSError:
                        break
                    d = os.path.dirname(d)

        manifest["opti_build"] = build
        manifest.pop("overlay_font", None)
        _save(meta, manifest)
        ini = os.path.join(exe_dir, "OptiScaler.ini")
        set_ini(
            ini,
            ini_settings(**settings, font_known=overlay_font_known(exe_dir))
            + game_values(exe_dir, exe_name, gname)
            + (game_inputs(exe_dir, exe_name, upscalers) if upscalers is not None else [])
            + (LUMA_INI if manifest.get("luma") else RESHADE_INI if manifest.get("reshade") else [])
            + (OPTIPATCHER_INI if (manifest.get("optipatcher") or manifest.get("unity_bridge")) else []),
        )
        changed = True
    elif refresh_ini and os.path.isfile(os.path.join(exe_dir, "OptiScaler.ini")):
        ini = os.path.join(exe_dir, "OptiScaler.ini")
        with open(ini, encoding="utf-8-sig", errors="replace") as f:
            before = f.read()
        set_ini(
            ini,
            ini_settings(**settings, font_known=overlay_font_known(exe_dir))
            + game_values(exe_dir, exe_name, gname)
            + (LUMA_INI if manifest.get("luma") else RESHADE_INI if manifest.get("reshade") else [])
            + (OPTIPATCHER_INI if (manifest.get("optipatcher") or manifest.get("unity_bridge")) else []),
        )
        with open(ini, encoding="utf-8-sig", errors="replace") as f:
            after = f.read()
        if after != before:
            changed = True

    if optipatcher_asi and optipatcher_tag and (manifest.get("optipatcher") or ensure_optipatcher):
        if add_optipatcher(exe_dir, optipatcher_asi, optipatcher_tag):
            changed = True

    if unity_bridge_asi and unity_bridge_tag and manifest.get("unity_bridge"):
        if add_unity_bridge(exe_dir, unity_bridge_asi, unity_bridge_ini, unity_bridge_tag,
                            force_taa=bool(manifest.get("unity_force_taa"))):
            changed = True

    return changed, freed


def _set_lines(path, values):
    """key=value lines in a plain config file, replaced or added."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    for key, value in values.items():
        i = next((n for n, line in enumerate(lines) if line.startswith(key + "=")), None)
        if i is None:
            lines.append(f"{key}={value}")
        else:
            lines[i] = f"{key}={value}"
    tmp = path + ".ds4-tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _save(meta, manifest):
    tmp = os.path.join(meta, "manifest.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(manifest, f)
    os.replace(tmp, os.path.join(meta, "manifest.json"))


def load_manifest(exe_dir):
    try:
        with open(os.path.join(exe_dir, META, "manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) and isinstance(m.get("created"), list) else None
    except (OSError, ValueError):
        return None


def _cleanup_error(e):
    err = e.strerror or e
    return InstallError(ds4_i18n.tr(
        f"未能移除全部已安装文件（{err}）。安装记录和剩余备份已保留，请修复文件权限后重试。",
        f"Couldn't remove all installed files ({err}). The setup record and remaining backups were kept. Fix the file access problem and try again.",
    ))


def _prune_empty_dirs(root):
    """Remove only empty directories under root (bottom-up, never following symlinks and never deleting any files).
    Protects user-installed mods placed inside reframework/ after plugin installation."""
    for dirpath, _dirs, _files in os.walk(root, topdown=False, followlinks=False):
        try:
            os.rmdir(dirpath)
        except OSError:
            pass


def uninstall(exe_dir, manifest=None):
    """Remove installed files and restore backups. A damaged record or an I/O failure aborts cleanup with the
    setup metadata kept for diagnosis and another attempt."""
    if manifest is None:
        manifest = load_manifest(exe_dir)
        if manifest is None:
            raise InstallError(ds4_i18n.tr(
                "安装记录丢失或已损坏，已保留游戏文件与备份。请先打开「检查配置」确认后再试。",
                "The setup record is missing or damaged. Installed files and backups were left in place. Use Check setup before trying again.",
            ))
    meta = os.path.join(exe_dir, META)
    for rel in manifest.get("backups", []):
        if not os.path.lexists(os.path.join(meta, "backup", rel)):
            raise InstallError(ds4_i18n.tr(
                f"缺少 {rel} 的原始备份文件，已保留当前文件与安装记录。请先恢复备份后再试。",
                f"A backup of {rel} is missing. Installed files and the setup record were left in place. Restore the backup before trying again.",
            ))
    if manifest.get("reframework"):
        # Clean up REFramework's root config/log files when they didn't pre-exist, and only prune empty folders inside
        # reframework/ (never shutil.rmtree) so any third-party mods the user added later are strictly preserved.
        keep = set(manifest.get("reframework_preexisting", []))
        for name in reframework_artifacts(exe_dir):
            if name in keep:
                continue
            path = os.path.join(exe_dir, name)
            try:
                if os.path.isdir(path) and not os.path.islink(path):
                    _prune_empty_dirs(path)
                else:
                    os.remove(path)
            except OSError as e:
                raise _cleanup_error(e) from e
    for path in manifest.get("extra", []):  # FSR 4 files put where OptiScaler looked for them (add_fsr4_copy)
        try:
            if os.path.isfile(path) or os.path.islink(path):
                os.remove(path)
            os.rmdir(os.path.dirname(path))  # the OptiScaler subfolder, when nothing else is in it
        except OSError:
            pass
    for rel in manifest.get("created", []) + ["OptiScaler.log"]:
        path = os.path.join(exe_dir, rel)
        try:
            if os.path.isfile(path) or os.path.islink(path):
                os.remove(path)
        except OSError as e:
            raise _cleanup_error(e) from e
    for rel in list(manifest.get("backups", [])):
        src, dst = os.path.join(meta, "backup", rel), os.path.join(exe_dir, rel)
        try:
            if not os.path.lexists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
            manifest["backups"] = [r for r in manifest.get("backups", []) if r != rel]
            _save(meta, manifest)
        except OSError as e:
            raise _cleanup_error(e) from e
    if manifest.get("reshade_from"):  # ReShade gets its loader name back, now that OptiScaler's DLL is gone
        shared, own = os.path.join(exe_dir, RESHADE_DLL), os.path.join(exe_dir, manifest["reshade_from"])
        try:
            if os.path.isfile(shared) and not os.path.lexists(own):
                os.replace(shared, own)
        except OSError as e:
            raise _cleanup_error(e) from e
    # empty folders the package created (the OptiScaler subfolder tree), deepest first
    dirs = sorted({os.path.dirname(os.path.join(exe_dir, r)) for r in manifest.get("created", [])},
                  key=lambda d: -d.count(os.sep))
    for d in dirs:
        while d.startswith(exe_dir + os.sep):
            try:
                os.rmdir(d)
            except OSError:
                break
            d = os.path.dirname(d)
    try:
        shutil.rmtree(meta)
    except OSError as e:
        raise _cleanup_error(e) from e


def apply_settings(exe_dir, settings, game_name=None):
    ini = os.path.join(exe_dir, "OptiScaler.ini")
    manifest = load_manifest(exe_dir)
    if game_name and manifest and manifest.get("game_name") != game_name:
        manifest["game_name"] = game_name
        try:
            _save(os.path.join(exe_dir, META), manifest)
        except OSError:
            pass
    if os.path.isfile(ini):
        extra = (LUMA_INI if (manifest or {}).get("luma") else RESHADE_INI if (manifest or {}).get("reshade") else [])
        set_ini(ini, ini_settings(**settings, font_known=overlay_font_known(exe_dir)) +
                game_values(exe_dir, game_name=game_name) + extra)


# ---- launch options ----

_QUOTED = r"""(?:"[^"]*"|'[^']*')"""
_OVERRIDES_RE = re.compile(rf"""(?<!\S)WINEDLLOVERRIDES=((?:{_QUOTED}|[^\s"'])*)""")


def _override_entries(value):
    return [e.strip() for e in re.sub("[\"']", "", value).split(";") if e.strip()]


def _format_overrides(entries):
    value = ";".join(entries)
    return f'WINEDLLOVERRIDES="{value}"' if ";" in value else f"WINEDLLOVERRIDES={value}"


def override_word(proxy):
    return f"WINEDLLOVERRIDES={os.path.splitext(proxy)[0]}=n,b"


def has_override(options, proxy):
    """Whether launch options load this file name from the game's folder (WINEDLLOVERRIDES with <name>=n,b or n),
    alone or next to other overrides, quoted or not."""
    name = re.escape(os.path.splitext(proxy)[0])
    return bool(re.search(rf"""WINEDLLOVERRIDES=["']?([^\s"']*[;,])?{name}(,[^;="']*)*=n\b""", options or "", re.I))


# Why a session without OptiScaler left the setup as it was (issue 6: a player whose script swaps launch options and
# settings between a docked eGPU, without Lite, and handheld, with it; the plugin kept moving OptiScaler to new names)
SKIPPED_NO_OVERRIDE = "本次启动未使用 FSR 4.1 Lite 的启动选项，因此 OptiScaler 未加载，原配置已保留。"
SKIPPED_NO_OVERRIDE_EN = "This session launched without FSR 4.1 Lite's launch options, so OptiScaler did not load; your setup was kept."
SKIPPED_PROVEN = "本次 OptiScaler 未加载，但此前该代理名曾在此游戏成功加载，配置已保留。若持续发生请打开「检查配置」。"
SKIPPED_PROVEN_EN = "OptiScaler did not load this session, but this loader name worked previously so your setup was kept. Use Check setup if this persists."


def skipped_no_override_text():
    return ds4_i18n.tr(SKIPPED_NO_OVERRIDE, SKIPPED_NO_OVERRIDE_EN)


def skipped_proven_text():
    return ds4_i18n.tr(SKIPPED_PROVEN, SKIPPED_PROVEN_EN)


def with_override(options, proxy):
    """Steam launch options with OptiScaler's override added (merged in place into an existing WINEDLLOVERRIDES,
    preserving spaces/quotes in other arguments, repairing previously unquoted multi-DLL overrides, and quoting
    whenever semicolons are present so /bin/sh never splits on ';')."""
    options = (options or "").strip()
    name = os.path.splitext(proxy)[0]
    found = _OVERRIDES_RE.search(options)
    if found:
        entries = _override_entries(found[1])
        already = any(name.lower() in (d.lower() for d in e.partition("=")[0].split(",")) for e in entries)
        if already:
            if ";" not in re.sub(_QUOTED, "", found[1]):
                return options
        else:
            entries.append(f"{name}=n,b")
        return options[:found.start()] + _format_overrides(entries) + options[found.end():]
    if "%command%" in options.split():
        return f"{override_word(proxy)} {options}"
    return f"{override_word(proxy)} %command% {options}".strip()


def without_override(options, proxy, original=None):
    """Takes our override back out in place (preserving spaces/quotes in other launch arguments); returns the user's
    own options (the original when nothing else changed). An override the player's own options already had before the
    install stays (ReShade for HDR loads as dxgi.dll too)."""
    name = os.path.splitext(proxy)[0]
    if original and re.search(rf"""WINEDLLOVERRIDES=["']?([^\s"']*[;,])?{re.escape(name)}(,[^;="']*)*=""", original, re.I):
        return options
    result = (options or "").strip()
    for found in reversed(list(_OVERRIDES_RE.finditer(result))):
        kept = []
        for e in _override_entries(found[1]):
            dlls, sep, mode = e.partition("=")
            rest = [d for d in dlls.split(",") if d and not (d.lower() == name.lower() and mode.lower() == "n,b")]
            if rest:
                kept.append(",".join(rest) + sep + mode)
        before, after = result[:found.start()], result[found.end():]
        result = before + _format_overrides(kept) + after if kept else before + after.lstrip()
    result = result.strip()
    if original is not None and result in ("%command%", "") and (original or "").strip() in ("", "%command%"):
        return original
    return result


def without_argument(options, argument, original=None):
    """Take out an argument added by the plugin, while preserving one the player already had."""
    if argument in (original or "").split():
        return options
    result = " ".join(w for w in (options or "").split() if w != argument)
    if original is not None and result.strip() in ("%command%", "") and (original or "").strip() in ("", "%command%"):
        return original
    return result


# ---- the session: OptiScaler.log (the widget's LoadedModules.Check, from the file alone) ----

# Some games make OptiScaler log one line thousands of times a second: 007 First Light asks for AMD's driver extension
# every frame and each ask is logged ("IAmdExtD3DFactory queried", Info level, Nov 2026 nightlies), 1 GB in three
# minutes. The line that proves Lite ran sits near the top, under all of it. So the log is read whole once, then only
# what's new, with each message kept only its first LOG_REPEATS times; and while the game runs, a log that takes more
# than LOG_TRIM on disk is emptied (trim_log), what was read staying here.
LOG_REPEATS = 20
LOG_TRIM = 32 * 1024 * 1024  # 32 MB cap to protect Steam Deck SSD/microSD write endurance
LOG_KEEP = 6 * 1024 * 1024  # kept from the start and from the end of a session, each
_LOG_CHUNK = 8 * 1024 * 1024
_logs = {}  # OptiScaler.log path -> _LogState, the few last read
_log_lock = threading.Lock()


_RE_DLL_ERR = re.compile(r"fail|can't|cannot|not found|missing", re.I)
_RE_IGNORE_HANDLE = re.compile(
    r"(?:DLSSG(?:\s+feature)?\s+with\s+HandleId:|Native\s+CreateFeature\s+success,\s*HandleId:)\s*(\d+)", re.I)
_RE_CREATE_HANDLE = re.compile(
    r"(?:Creating OptiScaler feature,\s*HandleId:|(?:^|[\s:])Handle:|(?<![A-Za-z0-9_])HandleId:)\s*(\d+)")
_RE_RELEASE_HANDLE = re.compile(r"releasing feature with id\s+(\d+)", re.I)
_RE_RES = re.compile(r"Render Resolution:\s*(\d+)x(\d+),\s*Display Resolution\s*(\d+)x(\d+)")
_RE_FAIL_INIT = re.compile(r"Feature\s+'.*?'\s+failed to initialize", re.I)
_RE_DRIVER_CTX = re.compile(r"Created driver upscaler context", re.I)
_RE_DRIVER_ERR = re.compile(r"result:\s*(?!FFX_API_RETURN_OK\b|0\b)(?:FFX_API_RETURN_ERROR|FAIL|ERROR)", re.I)
_RE_XESS_CTX = re.compile(r"xessD3D1[12]CreateContext|xessVKCreateContext")
_RE_NGX_INIT = re.compile(r"NVSDK_NGX_(D3D12|D3D11|VULKAN)_(CreateFeature|Init)")

PAUSED_DETAIL = "游戏已关闭超分（若重新开启后仍显示此状态，说明游戏未重建超分上下文，建议重启游戏）。"
PAUSED_DETAIL_EN = "Upscaling was turned off in-game (if you turned it back on and still see this, the game did not recreate its upscaler context—restart the game)."


def paused_detail_text():
    return ds4_i18n.tr(PAUSED_DETAIL, PAUSED_DETAIL_EN)


class _LiveTracker:
    """Tracks real-time OptiScaler upscaler lifecycle chronologically across a session's log.
    Fed every raw line before LOG_REPEATS suppression so repeated mid-game Off/On toggles are never lost."""

    def __init__(self):
        self.saw_lite_provider = False
        self.last_dll = {}
        self.ignored_handles = set()
        self.pending_handle = None
        self.active_handles = {}  # handle_id -> (rw, rh, dw, dh) | None
        self.last_active_handle = None
        self.untracked_active = False
        self.ever_started = False
        self.paused = False
        self.last_res = None
        self.saw_fsr2 = False
        self.saw_fsr = False
        self.saw_xess = False
        self.saw_dlss = False

    def feed(self, line):
        if isinstance(line, bytes):
            line = line.decode("utf-8", "replace")
        if not line:
            return
        if "ffxProvider_FSR4Lite_Int8" in line:
            self.saw_lite_provider = True
        if "ffxFsr2ContextCreate" in line:
            self.saw_fsr2 = True
        elif "ffxCreateContext" in line:
            self.saw_fsr = True
        elif _RE_XESS_CTX.search(line):
            self.saw_xess = True
        elif _RE_NGX_INIT.search(line):
            self.saw_dlss = True
        low = line.lower()
        if DX12_FSR4 in low:
            self.last_dll[DX12_FSR4] = low
        if VK_FSR4 in low:
            self.last_dll[VK_FSR4] = low

        m_ign = _RE_IGNORE_HANDLE.search(line)
        if m_ign:
            self.ignored_handles.add(int(m_ign.group(1)))
            return

        m_rel = _RE_RELEASE_HANDLE.search(line)
        if m_rel:
            hid = int(m_rel.group(1))
            if hid == self.pending_handle:
                self.pending_handle = None
            if hid in self.ignored_handles:
                return
            if hid in self.active_handles:
                self.active_handles.pop(hid, None)
                if not self.active_handles:
                    self.paused = True
                else:
                    rem = next(reversed(self.active_handles))
                    self.last_active_handle = rem
                    if self.active_handles[rem] is not None:
                        self.last_res = self.active_handles[rem]
            elif self.untracked_active and not self.active_handles and hid >= 1000000:
                self.untracked_active = False
                self.paused = True
            return

        m_crt = _RE_CREATE_HANDLE.search(line)
        if m_crt:
            hid = int(m_crt.group(1))
            if hid not in self.ignored_handles:
                self.pending_handle = hid

        m_res = _RE_RES.search(line)
        if m_res:
            res = tuple(int(v) for v in m_res.groups())
            self.ever_started = True
            self.last_res = res
            if self.pending_handle is not None:
                self.active_handles[self.pending_handle] = res
                self.last_active_handle = self.pending_handle
                self.untracked_active = False
            elif self.active_handles:
                if self.last_active_handle in self.active_handles:
                    self.active_handles[self.last_active_handle] = res
            else:
                self.untracked_active = True
            self.paused = False
            return

        if _RE_DRIVER_CTX.search(line) and not _RE_DRIVER_ERR.search(line):
            self.ever_started = True
            if self.pending_handle is not None:
                self.active_handles.setdefault(self.pending_handle, self.last_res)
                self.last_active_handle = self.pending_handle
                self.untracked_active = False
            elif not self.active_handles:
                self.untracked_active = True
            self.paused = False
            return

        if _RE_FAIL_INIT.search(line):
            if self.pending_handle is not None:
                self.active_handles.pop(self.pending_handle, None)
                self.pending_handle = None
            elif self.last_active_handle is not None:
                self.active_handles.pop(self.last_active_handle, None)

    def source(self):
        if self.saw_fsr2:
            return "FSR 2"
        if self.saw_fsr:
            return "FSR"
        if self.saw_xess:
            return "XeSS"
        if self.saw_dlss:
            return "DLSS"
        return ""

    def state(self):
        """Return (active, paused, last_res, source) for real-time Lite monitoring."""
        loaded = any(not _RE_DLL_ERR.search(low) for low in self.last_dll.values())
        ever_lite = self.saw_lite_provider and loaded and self.ever_started
        currently_active = bool(self.active_handles) or self.untracked_active
        if ever_lite and currently_active:
            return True, False, self.last_res, self.source()
        if ever_lite and self.paused and not currently_active:
            return False, True, self.last_res, self.source()
        return False, False, self.last_res, self.source()


def _format_res_mode(res, short=False):
    if not res:
        return "", ""
    rw, rh, dw, dh = res
    ratio = dw / rw if rw else 0
    if short:
        modes = MODES_SHORT_EN if ds4_i18n.is_en() else MODES_SHORT
    else:
        modes = MODES_EN if ds4_i18n.is_en() else MODES
    mode = next((m for r, m in modes if abs(ratio - r) < 0.06), f"{ratio:.2f}x")
    return f"{rw}×{rh} → {dw}×{dh}", mode


def format_live_detail(source, res):
    res_str, mode = _format_res_mode(res)
    parts = [p for p in (source, res_str, mode) if p]
    if ds4_i18n.is_en():
        if parts:
            return f"FSR 4.1.2 Lite active ({', '.join(parts)})."
        return "FSR 4.1.2 Lite active."
    if parts:
        return f"FSR 4.1.2 Lite 正在运行（{'，'.join(parts)}）。"
    return "FSR 4.1.2 Lite 正在运行。"


def format_live_summary(source, res):
    """Compact single-line toast body that never truncates on SteamOS's narrow notification banner."""
    head = f"{source} → FSR4" if source else "FSR4"
    res_str, mode = _format_res_mode(res, short=True)
    if res_str:
        return f"{head} · {res_str} ({mode})"
    return head


def format_live_telemetry(source, res):
    """Structured {source, render, display, mode} dict for the 2-line stacked telemetry card."""
    if not res:
        return {"source": source or "", "render": "", "display": "", "mode": ""} if source else None
    rw, rh, dw, dh = res
    _, mode = _format_res_mode(res, short=True)
    return {
        "source": source or "",
        "render": f"{rw}×{rh}",
        "display": f"{dw}×{dh}",
        "mode": mode,
    }


def live_telemetry(exe_dir):
    """O(1) lookup of current live telemetry {source, render, display, mode} from the cached _LogState."""
    path = os.path.join(exe_dir, "OptiScaler.log")
    with _log_lock:
        state = _logs.get(path)
        if state is None:
            return None
        active, _paused, res, source = state.live.state()
    if not active:
        return None
    return format_live_telemetry(source, res)


class _LogState:
    def __init__(self, ino, head):
        self.ino, self.head, self.offset, self.rest = ino, (head or None), 0, b""
        self.start, self.start_size = [], 0
        self.end, self.end_size = collections.deque(), 0
        self.counts, self.left_out, self.trimmed, self.gap = {}, 0, 0, False
        self.live = _LiveTracker()
        self._text_ver = None
        self._text_cache = ""
        self._status_ver = None
        self._status_cache = None
        self._live_ver = None
        self._live_cache = None

    def _version(self):
        return (self.offset, self.trimmed, len(self.rest))

    def add(self, line):
        self.live.feed(line)
        cut = line.find(b"] ") if line.startswith(b"[") else -1
        key = line[cut + 2:] if cut > 0 else line  # the message without its time
        seen = self.counts.get(key, 0)
        if seen >= LOG_REPEATS:
            self.left_out += 1
            return
        if seen or len(self.counts) < 200_000:
            self.counts[key] = seen + 1
        self.keep(line)

    def keep(self, line):
        if self.start_size < LOG_KEEP:
            self.start.append(line)
            self.start_size += len(line) + 1
            return
        self.end.append(line)
        self.end_size += len(line) + 1
        while self.end_size > LOG_KEEP:
            self.end_size -= len(self.end.popleft()) + 1
            self.gap = True

    def text(self):
        ver = self._version()
        if self._text_ver == ver:
            return self._text_cache
        gap = [b"[FSR 4.1 Lite: part of the log left out here]"] if self.gap else []
        out = b"\n".join(self.start + gap + list(self.end) + ([self.rest] if self.rest else [])).decode(
            "utf-8", "replace")
        self._text_ver = ver
        self._text_cache = out
        return out


def _next_data(fd, pos):
    """Next non-hole file offset at or after pos via SEEK_DATA (O(1) sparse-hole skip on Linux); None if all hole."""
    seek_data = getattr(os, "SEEK_DATA", None)
    if seek_data is None:
        return pos
    try:
        return os.lseek(fd, pos, seek_data)
    except OSError as e:
        import errno
        if e.errno == errno.ENXIO:
            return None
        return pos


def _log_head(f):
    pos = _next_data(f.fileno(), 0)
    if pos is None:
        return b""
    f.seek(pos)
    return f.read(64).replace(b"\0", b"")[:40]


def _read_new(path):
    """The log's state with what was added since the last read. A new session (another file, or another first line)
    starts over."""
    try:
        f = open(path, "rb")
    except OSError:
        _logs.pop(path, None)
        return None
    with f:
        st = os.fstat(f.fileno())
        head = _log_head(f)
        state = _logs.get(path)
        if (state is None or state.ino != st.st_ino or st.st_size < state.offset
                or (state.head is not None and head[:len(state.head)] != state.head)):
            state = _LogState(st.st_ino, head)
        elif state.head is None and head:
            state.head = head  # the first line written after create or trim_log
        _logs.pop(path, None)
        _logs[path] = state
        while len(_logs) > 4:
            _logs.pop(next(iter(_logs)))
        if state.trimmed and state.offset == 0 and st.st_size > 0:
            data_pos = _next_data(f.fileno(), 0)
            state.offset = st.st_size if data_pos is None else data_pos
        f.seek(state.offset)
        while True:
            chunk = f.read(_LOG_CHUNK)
            if not chunk:
                break
            state.offset += len(chunk)
            if b"\0" in chunk:  # a writer that kept its place after trim_log leaves a hole
                chunk = chunk.replace(b"\0", b"")
            lines = (state.rest + chunk).split(b"\n")
            state.rest = lines.pop()
            for line in lines:
                state.add(line.rstrip(b"\r"))
        return state


def read_log(exe_dir, limit=4 * 1024 * 1024):
    """This session's OptiScaler.log without its floods (see LOG_REPEATS). Longer than limit: its first and last
    halves of limit."""
    with _log_lock:
        state = _read_new(os.path.join(exe_dir, "OptiScaler.log"))
        text = state.text() if state else ""
    if len(text) <= limit:
        return text
    return text[:limit // 2] + "\n[FSR 4.1 Lite: part of the log left out here]\n" + text[-(limit // 2):]


def log_status(exe_dir):
    """Cached (mtime, verdict, detail, lite, summary) for OptiScaler.log.
    When no new bytes arrived since the last poll, returns cached results in O(1) without re-joining or re-scanning."""
    path = os.path.join(exe_dir, "OptiScaler.log")
    lang = ds4_i18n.get_lang()
    mtime = log_time(exe_dir)
    if not mtime:
        return 0.0, "none", _none_detail(), False, ""
    with _log_lock:
        state = _read_new(path)
        if state is None:
            return 0.0, "none", _none_detail(), False, ""
        ver = (state._version(), lang)
        if state._status_ver == ver and state._status_cache is not None:
            v, d, is_lite, summ = state._status_cache
            return mtime, v, d, is_lite, summ
        text = state.text()
    v, d = verdict(text)
    is_lite = v == "lite"
    summ = summary(text) if is_lite else ""
    with _log_lock:
        cur = _logs.get(path)
        if cur is state and (cur._version(), lang) == ver:
            cur._status_ver = ver
            cur._status_cache = (v, d, is_lite, summ)
    return mtime, v, d, is_lite, summ


def live_verdict(log):
    """Stateless real-time (status, detail, summary) for a running session's OptiScaler.log.
    status is one of: active, paused, unsupported, fsr3, fsr4, waiting, none."""
    if not log:
        return "none", _none_detail(), ""
    tracker = _LiveTracker()
    for line in log.splitlines():
        tracker.feed(line)
    active, paused, res, source = tracker.state()
    if active:
        return "active", format_live_detail(source, res), format_live_summary(source, res)
    if paused:
        return "paused", paused_detail_text(), ""
    v, d = verdict(log)
    if v == "lite":
        return "active", format_live_detail(source, res), format_live_summary(source, res)
    return v, d, ""


def live_log_status(exe_dir):
    """Cached real-time (mtime, status, detail, summary) for a running game's OptiScaler.log.
    Uses incremental _LiveTracker on _LogState (immune to LOG_REPEATS suppression & trim_log), O(1) when unchanged."""
    path = os.path.join(exe_dir, "OptiScaler.log")
    lang = ds4_i18n.get_lang()
    mtime = log_time(exe_dir)
    if not mtime:
        return 0.0, "none", _none_detail(), ""
    with _log_lock:
        state = _read_new(path)
        if state is None:
            return 0.0, "none", _none_detail(), ""
        ver = (state._version(), lang)
        if state._live_ver == ver and state._live_cache is not None:
            st, d, summ = state._live_cache
            return mtime, st, d, summ
        active, paused, res, source = state.live.state()
        text = None if (active or paused) else state.text()
    if active:
        st, d, summ = "active", format_live_detail(source, res), format_live_summary(source, res)
    elif paused:
        st, d, summ = "paused", paused_detail_text(), ""
    else:
        v, d = verdict(text)
        if v == "lite":
            st, d, summ = "active", format_live_detail(source, res), format_live_summary(source, res)
        else:
            st, summ = v, ""
    with _log_lock:
        cur = _logs.get(path)
        if cur is state and (cur._version(), lang) == ver:
            cur._live_ver = ver
            cur._live_cache = (st, d, summ)
    return mtime, st, d, summ


def log_note(exe_dir):
    """For the support report: what read_log left out of the last read log."""
    with _log_lock:
        state = _logs.get(os.path.join(exe_dir, "OptiScaler.log"))
    if not state or not (state.left_out or state.trimmed):
        return ""
    return (f"{state.left_out} repeated lines left out" +
            (f", the file emptied {state.trimmed} times past {LOG_TRIM // (1024 * 1024)} MB" if state.trimmed else ""))


def trim_log(exe_dir, cap=LOG_TRIM):
    """While the game runs: its OptiScaler.log emptied once it takes more than cap on disk, after reading it (read_log
    keeps what mattered). OptiScaler keeps writing to the emptied file. True when it was emptied."""
    path = os.path.join(exe_dir, "OptiScaler.log")
    with _log_lock:
        try:
            st = os.stat(path)
        except OSError:
            return False
        used = getattr(st, "st_blocks", 0) * 512 or st.st_size  # a hole left by the writer takes no disk
        if used <= cap:
            return False
        state = _read_new(path)
        if state is None:
            return False
        try:
            os.truncate(path, 0)
        except OSError:
            return False
        if state.rest:
            state.add(state.rest)
        state.keep(f"[FSR 4.1 Lite: the log took over {cap // (1024 * 1024)} MB, so it was emptied here]".encode())
        state.offset, state.head, state.rest = 0, None, b""
        state.trimmed += 1
        return True


def log_time(exe_dir):
    try:
        return os.path.getmtime(os.path.join(exe_dir, "OptiScaler.log"))
    except OSError:
        return 0.0


NO_FSR4_FILE = "OptiScaler 未能加载 AMD 的 FSR 4 文件，游戏已回退到 FSR 3。退出游戏后插件会自动把文件补放到对应目录。"
NO_FSR4_FILE_EN = "OptiScaler could not load AMD's FSR 4 file and fell back to FSR 3. The plugin will place the files in the expected folder after you exit."


def no_fsr4_file_text():
    return ds4_i18n.tr(NO_FSR4_FILE, NO_FSR4_FILE_EN)


def _none_detail():
    return ds4_i18n.tr(
        "OptiScaler 未加载。此游戏可能需要换一个代理文件名，请再试一次。",
        "OptiScaler did not load. This game may need a different proxy DLL name—try launching once more.",
    )


def logged_exe(log):
    """The exe OptiScaler says it runs in ("CheckQuirks Game's Exe: PBZ.exe"), or ""."""
    found = re.findall(r"Game's Exe:\s*(\S.*?\.exe)\s*$", log, re.I | re.M)
    return found[-1].strip() if found else ""


RENDER_MARKERS = ("hkD3D12CreateDevice", "hkD3D11CreateDevice", "hkvkCreateDevice", "WrappedIDXGISwapChain",
                  "CreateRenderTargetDx12", "Render Resolution:")


LAUNCHER_MAX_MB = 50  # analyze's "far bigger exe is the game" line, used the other way round


def small_exe(path):
    """Whether an exe is small enough to be a launcher (under LAUNCHER_MAX_MB). An unreadable one counts as small."""
    try:
        return os.path.getsize(path) < LAUNCHER_MAX_MB << 20
    except OSError:
        return True


def renders(log):
    """Whether OptiScaler saw the process draw: a graphics device, swapchain or upscaler in its log. The widget only
    counts a process with graphics loaded as the game (GameWatcher); a launcher OptiScaler loaded into ends its log
    after start-up (Phantom Blade Zero's steam/PBZ.exe: "Init done", then nothing)."""
    return any(m in log for m in RENDER_MARKERS)


def game_besides(install_dir, helper):
    """The game when helper (an exe that never drew) turned out to be a launcher: an exe of the same name in an Unreal
    Binaries/Win64 (or WinGDK) folder first (Phantom Blade Zero: steam/PBZ.exe starts ProjectPBZ/Binaries/Win64/
    PBZ.exe), then any other exe of that name, then the folder guess when it's somewhere else. None if none."""
    name = os.path.basename(helper).lower()
    same = [os.path.join(d, f) for d, _dirs, files in _walk(install_dir) for f in files
            if f.lower() == name and os.path.normpath(os.path.join(d, f)) != os.path.normpath(helper)]
    unreal = [p for p in same if [s.lower() for s in p.split(os.sep)[-3:-1]] in (["binaries", "win64"], ["binaries", "wingdk"])]
    if unreal or same:
        return sorted(unreal or same)[0]
    guess = analyze(install_dir)
    if guess and os.path.normpath(guess["exe_dir"]) != os.path.normpath(os.path.dirname(helper)):
        return os.path.join(guess["exe_dir"], guess["exe_name"])
    return None


def all_logs(install_dir):
    """Every OptiScaler.log in the game folder, newest first (for the support report)."""
    found = [os.path.join(d, f) for d, _dirs, files in _walk(install_dir) for f in files if f.lower() == "optiscaler.log"]
    return sorted(found, key=lambda p: -log_time(os.path.dirname(p)))


def find_exe(install_dir, name):
    """The one file called name (any letter case) in the game folder, or None when there's none or several."""
    hits = [os.path.join(d, f) for d, _dirs, files in _walk(install_dir) for f in files if f.lower() == name.lower()]
    return hits[0] if len(hits) == 1 else None


def logged_dll_dir(log):
    """The folder OptiScaler looks for AMD's FSR 4 file in (its OptiScaler subfolder), as a Windows path from
    "Setting DllPath to S:\\steamapps\\common\\PBZ\\platform\\steam", or "". Under Proton it can be the folder Steam
    starts the game in rather than the exe's (Phantom Blade Zero: platform\\steam, exe in ProjectPBZ\\Binaries\\Win64)."""
    found = re.findall(r"Setting DllPath to\s+(\S.*?)\s*$", log, re.M)
    return found[-1] if found else ""


def local_dir(install_dir, win_path):
    """A Windows path inside the game's folder ("S:\\steamapps\\common\\PBZ\\platform\\steam") as the folder on this
    machine, matched from steamapps/common/<game folder>/ down in any letter case; None when outside or absent."""
    marker = "/steamapps/common/" + os.path.basename(install_dir.rstrip("/\\")).lower()
    text = win_path.replace("\\", "/").rstrip("/")
    at = text.lower().find(marker)
    if at < 0 or text.lower()[at + len(marker):at + len(marker) + 1] not in ("", "/"):
        return None
    return _resolve(install_dir, text[at + len(marker):], want_dir=True)


def add_fsr4_copy(exe_dir, target_dir, fsr4_files):
    """AMD's FSR 4 files in target_dir's OptiScaler subfolder too, for a game where OptiScaler looks there. Recorded
    in the manifest ("extra") so uninstall removes them; a file already there that isn't ours is left alone. True when
    anything was added."""
    manifest = load_manifest(exe_dir)
    if not manifest:
        return False
    extra, added = manifest.setdefault("extra", []), False
    for src in fsr4_files:
        dst = os.path.join(target_dir, SUBFOLDER, os.path.basename(src))
        if os.path.lexists(dst):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        extra.append(dst)
        added = True
    if added:
        _save(os.path.join(exe_dir, META), manifest)
    return added


def _resolve(root, rel, want_dir=False):
    """root joined with a path from Windows, matching each folder and file name in any letter case; None if absent."""
    path = root
    for part in [p for p in rel.split("/") if p not in ("", ".")]:
        if part == "..":
            return None
        try:
            match = next((n for n in os.listdir(path) if n.lower() == part.lower()), None)
        except OSError:
            return None
        if match is None:
            return None
        path = os.path.join(path, match)
    return path if (os.path.isdir(path) if want_dir else os.path.isfile(path)) else None


GAME_MEMORY_MB = 512  # a game's process uses gigabytes; a launcher (Phantom Blade Zero's steam/PBZ.exe) far less


def _memory_mb(proc, pid):
    try:
        with open(os.path.join(proc, pid, "status"), encoding="utf-8", errors="replace") as f:
            found = re.search(r"^VmRSS:\s*(\d+)\s*kB", f.read(), re.M)
        return int(found.group(1)) // 1024 if found else 0
    except (OSError, ValueError):
        return 0


GRAPHICS_DLLS = ("dxgi.dll", "d3d11.dll", "d3d12.dll", "vulkan-1.dll")  # the widget's GameWatcher.GraphicsDlls


def _rendering(proc, pid):
    """The widget's "rendering" test: the process has loaded a graphics DLL (Wine maps them as files)."""
    try:
        with open(os.path.join(proc, pid, "maps"), encoding="utf-8", errors="replace") as f:
            return any(line.rstrip().lower().endswith(GRAPHICS_DLLS) for line in f)
    except OSError:
        return False


def windows_programs(proc="/proc"):
    """Every running Windows program, for the support report: how it was started (its .exe argument as given), its
    working folder, memory and whether graphics are loaded. Shows how a game was really started when the plugin's
    matching misses it."""
    out = []
    try:
        pids = sorted((p for p in os.listdir(proc) if p.isdigit()), key=int)
    except OSError:
        return out
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, "cmdline"), "rb") as f:
                args = [a.decode("utf-8", "replace") for a in f.read(64 * 1024).split(b"\0")]
        except OSError:
            continue
        exe = next((a for a in args if a.lower().endswith(".exe")), None)
        if not exe or os.path.basename(exe.replace("\\", "/")).lower() in ("steam.exe", "services.exe", "winedevice.exe",
                                                                          "plugplay.exe", "svchost.exe", "explorer.exe",
                                                                          "rpcss.exe", "tabtip.exe", "conhost.exe"):
            continue
        try:
            cwd = os.readlink(os.path.join(proc, pid, "cwd"))
        except OSError:
            cwd = "?"
        out.append({"pid": int(pid), "exe": exe[:300], "cwd": cwd[:300], "mb": _memory_mb(proc, pid),
                    "graphics": _rendering(proc, pid)})
    return out


def game_exes(install_dir):
    """Every .exe in the game folder with its size in MB, for the support report."""
    found = []
    for d, _dirs, files in _walk(install_dir):
        for f in files:
            if f.lower().endswith(".exe"):
                p = os.path.join(d, f)
                try:
                    found.append((os.path.relpath(p, install_dir).replace(os.sep, "/"), os.path.getsize(p) / 2 ** 20))
                except OSError:
                    pass
    return sorted(found)


def pick_game(processes):
    """(exe, memory in MB) of the process from running_processes that is the game: graphics loaded, most memory."""
    drawing = [p for p in processes if p["graphics"] and not is_32bit(p["path"])]  # OptiScaler can't run in 32-bit
    if not drawing:
        return None, 0
    best = max(sorted(drawing, key=lambda p: p["path"]), key=lambda p: p["mb"])
    return best["path"], best["mb"]


def running_processes(install_dir, proc="/proc"):
    """Every running exe from the game's folder: [{path, mb, graphics}], one per exe (its largest process). A path is
    matched from steamapps/common/<game folder>/ down; one given relative to the process's working folder is joined
    to it first."""
    marker = "/steamapps/common/" + os.path.basename(install_dir.rstrip("/\\")).lower() + "/"
    found = {}
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return []
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, "cmdline"), "rb") as f:
                args = f.read(64 * 1024).split(b"\0")
        except OSError:
            continue
        for arg in args:
            text = arg.decode("utf-8", "replace").replace("\\", "/")
            low = text.lower()
            if not low.endswith(".exe"):
                continue
            if marker not in low and not re.match(r"^[a-z]:/|^/", low):  # relative: from the working folder
                try:
                    text = os.readlink(os.path.join(proc, pid, "cwd")).rstrip("/") + "/" + text
                except OSError:
                    continue
                low = text.lower()
            at = low.find(marker)
            if at < 0:
                continue
            # "..\" steps that stay inside the game folder are tidied first: a launcher can start the game as
            # S:\...\PBZ\steam\..\ProjectPBZ\Binaries\Win64\PBZ.exe. A path that leaves the folder stays refused.
            rel = posixpath.normpath(text[at + len(marker):])
            if rel == ".." or rel.startswith("../"):
                continue
            path = _resolve(install_dir, rel)
            if path and _is_game_exe(os.path.basename(path)):
                mb, graphics = _memory_mb(proc, pid), _rendering(proc, pid)
                old = found.get(path)
                if not old or (graphics, mb) > (old["graphics"], old["mb"]):
                    found[path] = {"path": path, "mb": mb, "graphics": graphics}
                break
    return sorted(found.values(), key=lambda p: p["path"])


def running_folders(proc="/proc"):
    """The steamapps/common/<folder> names (lower case) any running process was started from: one look at the process
    list for every set-up game at once (the 5-minute repair check used to read it once per game)."""
    found = set()
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return found
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, "cmdline"), "rb") as f:
                text = f.read(64 * 1024).decode("utf-8", "replace").replace("\\", "/").lower()
        except OSError:
            continue
        for part in text.split("/steamapps/common/")[1:]:
            found.add(part.split("/", 1)[0].split("\0", 1)[0])
        if "/steamapps/common/" not in text and ".exe" in text:
            try:  # a relative exe path: its working folder says which game
                cwd = os.readlink(os.path.join(proc, pid, "cwd")).lower()
            except OSError:
                continue
            if "/steamapps/common/" in cwd:
                found.add(cwd.split("/steamapps/common/", 1)[1].split("/", 1)[0])
    return found


def exe_running(exe, proc="/proc"):
    """True when a process runs this exact exe (a non-Steam game's shortcut target, anywhere on disk). Under Proton
    the path shows as Z:\\home\\deck\\Games\\...\\Game.exe, so it's compared from the first folder down."""
    want = posixpath.normpath(exe.replace("\\", "/")).lower().lstrip("/")
    if not want.endswith(".exe"):
        return False
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return False
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, "cmdline"), "rb") as f:
                args = f.read(64 * 1024).split(b"\0")
        except OSError:
            continue
        for arg in args:
            text = arg.decode("utf-8", "replace").replace("\\", "/").lower()
            if text == want or text.endswith("/" + want) or text.endswith(":/" + want):
                return True
    return False


def opti_dll_path(exe_dir):
    """OptiScaler's OptiDllPath for a game: its OptiScaler folder as a full Windows path. OptiScaler works the folder
    out from its own location, which under Proton can come out as the folder Steam starts the game in, where AMD's
    FSR 4 file isn't (Phantom Blade Zero). Proton maps Z: to /, so the full path always points at the right folder;
    if it ever didn't exist, OptiScaler falls back to its own folder as before."""
    path = os.path.abspath(os.path.join(exe_dir, SUBFOLDER))
    return "Z:" + path.replace("/", "\\") if path.startswith("/") else path


def game_values(exe_dir, exe_name=None, game_name=None):
    """The settings every set-up game gets for its folder, plus compat.json community INI fixes and SteamOS overrides
    (GAME_INI). Without exe_name/game_name, falls back to the setup manifest."""
    manifest = None
    if exe_name is None or game_name is None:
        manifest = load_manifest(exe_dir) or {}
    if exe_name is None:
        exe_name = manifest.get("exe_name", "")
    if game_name is None:
        game_name = manifest.get("game_name", "")
    c_ini = compat_ini(game_name, exe_name) if game_name else []
    return (
        [("Libraries", "OptiDllPath", opti_dll_path(exe_dir))]
        + c_ini
        + GAME_INI.get((exe_name or "").lower(), [])
        + (UBISOFT_INI if ubisoft_connect(exe_dir) else [])
    )


MODES = ((1.0, "原生抗锯齿"), (1.5, "质量"), (1.7, "平衡"), (2.0, "性能"), (3.0, "超级性能"))
MODES_SHORT = ((1.0, "原生AA"), (1.5, "质量"), (1.7, "平衡"), (2.0, "性能"), (3.0, "极速"))
MODES_EN = ((1.0, "Native AA"), (1.5, "Quality"), (1.7, "Balanced"), (2.0, "Performance"), (3.0, "Ultra Performance"))
MODES_SHORT_EN = ((1.0, "Native AA"), (1.5, "Quality"), (1.7, "Balanced"), (2.0, "Perf"), (3.0, "Ultra Perf"))


def upscaler_input(log):
    """The upscaler the game asked for, from the calls OptiScaler logs at its normal level (seen on the Steam Machine,
    2026-11-11): FSR 2's ffxFsr2ContextCreate (Red Dead Redemption 2, Uncharted), the FidelityFX API's
    ffxCreateContext (Cyberpunk 2077, PAYDAY 3), XeSS's CreateContext. DLSS logs no call of its own there, only
    NVSDK_NGX_*_Init, and that shows in FSR games too (OptiScaler sets NGX up either way), so it means DLSS only when
    no FSR or XeSS call is in the log (Palworld). "" when the log names none."""
    if "ffxFsr2ContextCreate" in log:
        return "FSR 2"
    if "ffxCreateContext" in log:
        return "FSR"
    if re.search(r"xessD3D1[12]CreateContext|xessVKCreateContext", log):
        return "XeSS"
    if re.search(r"NVSDK_NGX_(D3D12|D3D11|VULKAN)_(CreateFeature|Init)", log):
        return "DLSS"
    return ""


def summary(log):
    """Compact single-line toast body for SteamOS's narrow banner: 'DLSS → FSR4 · 640×360 → 1280×720 (极速)'."""
    source = upscaler_input(log)
    found = re.findall(r"Render Resolution:\s*(\d+)x(\d+),\s*Display Resolution\s*(\d+)x(\d+)", log)
    res = tuple(int(v) for v in found[-1]) if found else None
    return format_live_summary(source, res)


def lite_ran(log):
    """Whether this session's OptiScaler.log shows the Lite model really upscaling. Newer OptiScaler builds name
    ffxProvider_FSR4Lite_Int8 as soon as they load ("Hooked the support check of ..."), even in a session where the
    game never starts an upscaler, so the name alone proves nothing: AMD's FSR 4 file has to be loaded too, and an
    upscaler has to have been created (its resolutions logged, or the driver context created)."""
    if "ffxProvider_FSR4Lite_Int8" not in log:
        return False
    last_dll = {}
    for line in log.splitlines():
        low = line.lower()
        if DX12_FSR4 in low:
            last_dll[DX12_FSR4] = low
        if VK_FSR4 in low:
            last_dll[VK_FSR4] = low
    loaded = any(not re.search(r"fail|can't|cannot|not found|missing", low) for low in last_dll.values())
    started = ("Created driver upscaler context" in log
               or re.search(r"Render Resolution:\s*\d+x\d+,\s*Display Resolution", log) is not None)
    return loaded and started


def verdict(log):
    """(verdict, detail) from one session's OptiScaler.log:
    lite: the Lite model upscaled (lite_ran); fsr4: FSR 4 loaded but Lite wasn't confirmed; fsr3: the upscaler ran without
    FSR 4 (also when OptiScaler couldn't load AMD's FSR 4 file); unsupported: OptiScaler says FSR 4 can't run;
    waiting: OptiScaler ran but the game's upscaler didn't start; none: no log (OptiScaler didn't load)."""
    if not log:
        return "none", _none_detail()
    if lite_ran(log):
        return "lite", ds4_i18n.tr("上次游玩已成功运行 FSR 4.1 Lite。", "FSR 4.1 Lite ran in your last session.")
    if "can't run any FSR 4 model" in log or "doesn't support FSR 4" in log:
        return "unsupported", ds4_i18n.tr(
            "OptiScaler 报告当前环境无法运行 FSR 4。",
            "OptiScaler reported that this GPU/driver cannot run FSR 4.",
        )
    low = log.lower()
    if f"failed to load {DX12_FSR4}" in low or f"failed to load {VK_FSR4}" in low:
        return "fsr3", no_fsr4_file_text()
    if DX12_FSR4 in low or VK_FSR4 in low:
        return "fsr4", ds4_i18n.tr(
            "已加载 FSR 4，但日志未确认运行的是 Lite 模型。",
            "FSR 4 loaded, but the log did not confirm the Lite model.",
        )
    if re.search(r"(render|output|display).{0,40}\d{3,5}\s*x\s*\d{3,5}", low):
        return "fsr3", ds4_i18n.tr(
            "当前运行的是 FSR 3 而非 FSR 4。请在游戏画面设置中选择 FSR、DLSS 或 XeSS。",
            "The game ran FSR 3 instead of FSR 4. Pick FSR, DLSS, or XeSS in the game's graphics settings.",
        )
    return "waiting", ds4_i18n.tr(
        "OptiScaler 已加载，但游戏尚未启用超分。请在游戏画面设置中打开超分选项。",
        "OptiScaler loaded, but no upscaler started yet. Enable upscaling in the game's graphics settings.",
    )
