# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Steam Machine Life
"""FSR 4.1 Lite's one method: OptiScaler in the game's exe folder, set up the way the FSR 4.1 Lite widget for Windows
sets it up: the game's upscaler goes through FidelityFX, FSR 4 is forced onto
the INT8 Lite model, frame generation stays off, and OptiScaler's log tells whether Lite ran.

Everything here is plain file work on the game's folder, recorded in a manifest so an uninstall puts back exactly
what was there."""
import collections
import errno
import functools
import hashlib
import json
import os
import posixpath
import re
import secrets
import shutil
import stat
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
                 font_known=True, sharpness=None, non_linear=None, overlay_menu=None):
    values = list(INI_BASE) + [("FSR", "Fsr4EnableWatermark", "true" if watermark else "false")]
    values += sharpness_ini(sharpness)
    if isinstance(non_linear, (tuple, list)) and len(non_linear) == 2:
        values += non_linear_ini(non_linear[0], bool(non_linear[1]))
    # OptiScaler's FPS overlay, "Simple" layout: FPS with the upscaler ("FSR3 -> FSR 4.1.2") and render -> output
    font, scale = overlay_look(overlay_size, height, font_known)
    values += [
        ("Menu", "OverlayMenu", "auto" if overlay_menu is None else ("true" if overlay_menu else "false")),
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
    "cs2.exe": "Valve Anti-Cheat", "dota2.exe": "Valve Anti-Cheat",
    "tf_win64.exe": "Valve Anti-Cheat", "tf.exe": "Valve Anti-Cheat", "left4dead2.exe": "Valve Anti-Cheat",
    "cod.exe": "Ricochet anti-cheat",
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
    # Server-side anti-cheat (softban risk online) and no native temporal upscaler in vanilla DX11 builds
    "darksoulsremastered.exe": "《黑暗之魂：重制版》存在服务端联机反作弊，注入 DLL 联网有软封风险；搭配第三方超分 Mod 使用时请务必全程保持游戏内离线模式，并避开前置 Mod 占用的代理 DLL（如改用 winmm.dll）。",
    "darksoulsii.exe": "《黑暗之魂 2》存在服务端联机反作弊，注入 DLL 联网有软封风险；搭配第三方超分 Mod 使用时请务必全程保持游戏内离线模式，并避开前置 Mod 占用的代理 DLL（如改用 winmm.dll）。",
    "darksoulsiii.exe": "《黑暗之魂 3》存在服务端联机反作弊，注入 DLL 联网有软封风险；搭配第三方超分 Mod 使用时请务必全程保持游戏内离线模式，并避开前置 Mod 占用的代理 DLL（如改用 winmm.dll）。",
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
    "darksoulsremastered.exe": "Dark Souls: Remastered has server-side anti-cheat and DLL injection online risks a softban. Stay in offline mode when pairing with a 3rd-party upscaler mod, and use a non-conflicting proxy DLL (e.g. winmm.dll).",
    "darksoulsii.exe": "Dark Souls II has server-side anti-cheat and DLL injection online risks a softban. Stay in offline mode when pairing with a 3rd-party upscaler mod, and use a non-conflicting proxy DLL (e.g. winmm.dll).",
    "darksoulsiii.exe": "Dark Souls III has server-side anti-cheat and DLL injection online risks a softban. Stay in offline mode when pairing with a 3rd-party upscaler mod, and use a non-conflicting proxy DLL (e.g. winmm.dll).",
}
# Games known to have no native DLSS / FSR 2+ / XeSS in their vanilla build (suppresses the misleading generic
# NO_UPSCALER_TIP "pick FSR in-game" and surfaces an accurate advisory instead).
NO_NATIVE_UPSCALER_TIPS = {
    "darksoulsremastered.exe": (
        "《黑暗之魂：重制版》原版无内置 DLSS / FSR 2+ / XeSS，无法直接开启 FSR 4（建议用 SteamOS 自带 Gamescope FSR 1）。"
        "此游戏存在服务端联机反作弊，注入 DLL 联网有软封风险；若仅在离线单机下搭配第三方超分 Mod 使用，请务必先切游戏内离线模式并避开前置 Mod 占用的代理 DLL。"
    ),
    "darksoulsii.exe": (
        "《黑暗之魂 2》原版无内置 DLSS / FSR 2+ / XeSS，无法直接开启 FSR 4（建议用 SteamOS 自带 Gamescope FSR 1）。"
        "此游戏存在服务端联机反作弊，注入 DLL 联网有软封风险；若仅在离线单机下搭配第三方超分 Mod 使用，请务必先切游戏内离线模式并避开前置 Mod 占用的代理 DLL。"
    ),
    "darksoulsiii.exe": (
        "《黑暗之魂 3》原版无内置 DLSS / FSR 2+ / XeSS，无法直接开启 FSR 4（建议用 SteamOS 自带 Gamescope FSR 1）。"
        "此游戏存在服务端联机反作弊，注入 DLL 联网有软封风险；若仅在离线单机下搭配第三方超分 Mod 使用，请务必先切游戏内离线模式并避开前置 Mod 占用的代理 DLL。"
    ),
}
NO_NATIVE_UPSCALER_TIPS_EN = {
    "darksoulsremastered.exe": (
        "Dark Souls: Remastered has no native DLSS / FSR 2+ / XeSS, so FSR 4 cannot be enabled on the vanilla game (use SteamOS Gamescope FSR 1 instead). "
        "Server-side anti-cheat risks a softban if DLLs are injected online; only pair with a 3rd-party upscaler mod in offline mode using a non-conflicting proxy DLL."
    ),
    "darksoulsii.exe": (
        "Dark Souls II has no native DLSS / FSR 2+ / XeSS, so FSR 4 cannot be enabled on the vanilla game (use SteamOS Gamescope FSR 1 instead). "
        "Server-side anti-cheat risks a softban if DLLs are injected online; only pair with a 3rd-party upscaler mod in offline mode using a non-conflicting proxy DLL."
    ),
    "darksoulsiii.exe": (
        "Dark Souls III has no native DLSS / FSR 2+ / XeSS, so FSR 4 cannot be enabled on the vanilla game (use SteamOS Gamescope FSR 1 instead). "
        "Server-side anti-cheat risks a softban if DLLs are injected online; only pair with a 3rd-party upscaler mod in offline mode using a non-conflicting proxy DLL."
    ),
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
LINUX_BUILD = "当前安装的是 Linux 原生版，FSR 4.1 Lite 仅支持通过 Proton 运行的 Windows 版。请在 Steam 游戏属性 → 兼容性 中强制勾选 Proton Experimental 下载 Windows 版后，再到「设置」里重新扫描游戏库。"
LINUX_BUILD_EN = "This Steam game is installed as its native Linux build. For OptiScaler, force Proton Experimental in Steam Properties → Compatibility to download the Windows build, then Rescan library under Settings."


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
    if os.path.lexists(os.path.join(exe_dir, META)):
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
    has_meta = os.path.lexists(os.path.join(exe_dir, META))
    try:
        by_lower = {n.lower(): n for n in os.listdir(exe_dir)}
    except OSError:
        return False, ""

    manual = False
    if not has_meta:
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
        need_opti = not has_meta and not manual and wl in opti_set
        need_fake = not has_meta and not manual and wl == "nvapi64.dll"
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
        if hdr and (has_meta or manual):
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
    exe_dir = os.path.normpath(exe_dir)
    if os.path.lexists(os.path.join(exe_dir, META)):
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
    exe_dir = os.path.normpath(exe_dir)
    found = manual_files(exe_dir)
    if not found:
        raise InstallError(ds4_i18n.tr(
            "此游戏目录中未找到其他来源安装的 OptiScaler。",
            "No OptiScaler from another install was found in this game's folder.",
        ))
    try:
        os.makedirs(backup_dir, exist_ok=True)
    except OSError as e:
        raise InstallError(ds4_i18n.tr(
            f"无法创建备份目录 {backup_dir}（{e.strerror or e}）。",
            f"Couldn't create backup folder {backup_dir} ({e.strerror or e}).",
        )) from e

    def _write_moved_note(names):
        note_path = os.path.join(backup_dir, "MOVED-FROM.txt")
        content = (
            "FSR 4.1 Lite moved these files out of\n" + exe_dir
            + "\nTo put them back, move them there again.\n\n" + "\n".join(names) + "\n"
        )
        _write_bytes_atomic(note_path, content.encode("utf-8"))

    moved = []
    for name in found:
        dst = os.path.join(backup_dir, name)
        if os.path.lexists(dst):
            base, ext = os.path.splitext(name)
            n = 1
            while os.path.lexists(dst):
                dst = os.path.join(backup_dir, f"{base}_{n}{ext}")
                n += 1
        try:
            shutil.move(os.path.join(exe_dir, name), dst)
        except OSError as e:
            if moved:
                try:
                    _write_moved_note(moved)
                except OSError:
                    pass
            err = e.strerror or e
            raise InstallError(ds4_i18n.tr(
                f"无法从游戏目录移出 {name}（{err}）。此前已有 {len(moved)} 个文件移至 {backup_dir}。",
                f"Couldn't move {name} out of the game's folder ({err}). {len(moved)} other file(s) are already in {backup_dir}.",
            )) from e
        moved.append(os.path.basename(dst))
    try:
        _write_moved_note(moved)
    except OSError as e:
        raise InstallError(ds4_i18n.tr(
            f"已移出旧版 OptiScaler，但写入说明文件 MOVED-FROM.txt 失败（{e.strerror or e}）。",
            f"Moved old OptiScaler files, but couldn't write MOVED-FROM.txt ({e.strerror or e}).",
        )) from e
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
    exe_low = (exe_name or "").lower()
    bridge = compat_bridge(game_name, exe_name, path) if game_name else {}
    used_no_native_tip = False
    if not upscalers:
        if bridge:
            bt = ds4_compat.format_bridge_tip(bridge["kind"], bridge.get("info"))
            if bt:
                parts.append(bt)
        elif unity:
            parts.append(UNITY_BRIDGE_TIP_EN if en else UNITY_BRIDGE_TIP)
        elif exe_low in NO_NATIVE_UPSCALER_TIPS:
            parts.append((NO_NATIVE_UPSCALER_TIPS_EN if en else NO_NATIVE_UPSCALER_TIPS)[exe_low])
            used_no_native_tip = True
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
    gtip = (GAME_TIPS_EN if en else GAME_TIPS).get(exe_low)
    if gtip and not used_no_native_tip:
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
        if not os.path.lexists(os.path.join(exe_dir, name)):
            return name
    return None


# ---- ini (OptiScaler.ini is CRLF, sections in brackets; keys we set are replaced or added in their section) ----

_TMP_OPEN_FLAGS = (
    os.O_WRONLY | os.O_CREAT | os.O_EXCL
    | getattr(os, "O_CLOEXEC", 0)
    | getattr(os, "O_NOFOLLOW", 0)
)


def _unique_tmp_path(dst):
    parent = os.path.dirname(dst) or "."
    base = os.path.basename(dst)
    return os.path.join(parent, f".{base}.{os.getpid()}.{secrets.token_hex(6)}.ds4-tmp")


def _write_bytes_atomic(path, raw_bytes):
    """Write raw bytes to path via an O_EXCL|O_NOFOLLOW unique temp file + fsync + os.replace; refuses symlink dst."""
    if os.path.islink(path):
        raise OSError(getattr(errno, "ELOOP", errno.EPERM), "symlink refused", path)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = _unique_tmp_path(path)
    try:
        fd = os.open(tmp, _TMP_OPEN_FLAGS, 0o644)
        try:
            f = os.fdopen(fd, "wb")
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        with f:
            f.write(raw_bytes)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _read_ini_text(path):
    """Read an INI file preserving UTF-16LE/BE (with or without BOM) or UTF-8 BOM metadata.
    Returns (text, encoding, bom_bytes)."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", errors="replace"), "utf-16-le", b"\xff\xfe"
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace"), "utf-16-be", b"\xfe\xff"
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace"), "utf-8", b"\xef\xbb\xbf"
    if len(raw) >= 4 and len(raw) % 2 == 0 and b"\x00" in raw:
        sample = raw if len(raw) <= 1_048_576 else raw[:65536]
        if len(sample) % 2:
            sample = sample[:-1]
        even_nul = sample[0::2].count(0)
        odd_nul = sample[1::2].count(0)
        pairs = len(sample) // 2
        if odd_nul >= 2 and odd_nul > even_nul * 3:
            try:
                decoded = raw.decode("utf-16-le")
                if "\x00" not in decoded and (odd_nul >= pairs // 4 or any(c in decoded for c in "[]=\r\n")):
                    return decoded, "utf-16-le", b""
            except UnicodeDecodeError:
                pass
        elif even_nul >= 2 and even_nul > odd_nul * 3:
            try:
                decoded = raw.decode("utf-16-be")
                if "\x00" not in decoded and (even_nul >= pairs // 4 or any(c in decoded for c in "[]=\r\n")):
                    return decoded, "utf-16-be", b""
            except UnicodeDecodeError:
                pass
    return raw.decode("utf-8", errors="replace"), "utf-8", b""


def _section_spans(lines, section):
    """Return list of (start_idx, end_idx) for EVERY [section] block (case-insensitive) in lines."""
    want = f"[{section.lower()}]"
    spans = []
    i, n = 0, len(lines)
    while i < n:
        if lines[i].strip().lower() == want:
            end = next((j for j in range(i + 1, n) if lines[j].strip().startswith("[")), n)
            spans.append((i, end))
            i = end
        else:
            i += 1
    return spans


def set_ini(path, values):
    try:
        text, enc, bom = _read_ini_text(path)
        existed = True
    except FileNotFoundError:
        text, enc, bom, existed = "", "utf-8", b"", False
    nl = "\r\n" if "\r\n" in text or not text else "\n"
    trailing_nl = text.endswith(("\n", "\r")) if existed and text else True
    lines = text.splitlines()
    for section, key, value in values:
        spans = _section_spans(lines, section)
        if not spans:
            lines += ["", f"[{section}]", f"{key}={value}"]
            continue
        key_re = re.compile(rf"\s*{re.escape(key)}\s*=", re.I)
        matched = False
        for start, end in spans:
            for i in range(start + 1, end):
                if key_re.match(lines[i]):
                    lines[i] = f"{key}={value}"
                    matched = True
        if not matched:
            lines.insert(spans[-1][1], f"{key}={value}")
    new = (nl.join(lines) + (nl if (lines and trailing_nl) else ""))
    if existed and new == text:
        return  # nothing changed: no write (every game's ini is refreshed each time the plugin loads)
    _write_bytes_atomic(path, bom + new.encode(enc))


# ---- UE4/UE5 DX11 Engine.ini shimmer fix (backed up before edit, restored losslessly) ----

UE_ENGINE_SECTION = "/Script/Engine.RendererSettings"
UE_DILATE_KEY = "r.NGX.DLSS.DilateMotionVectors"


def find_ue_engine_inis(compat_pfx):
    """Locate UE4/UE5 Engine.ini inside a Proton prefix via strictly bounded paths (no deep walks or symlinks)."""
    if not compat_pfx or not os.path.isdir(compat_pfx):
        return []
    user_dir = os.path.join(compat_pfx, "drive_c", "users", "steamuser")
    roots = (
        os.path.join(user_dir, "AppData", "Local"),
        os.path.join(user_dir, "Documents", "My Games"),
    )
    found = []
    seen = set()
    for base in roots:
        if not os.path.isdir(base) or os.path.islink(base):
            continue
        try:
            entries = sorted(os.listdir(base))
        except OSError:
            continue
        for proj in entries:
            proj_dir = os.path.join(base, proj)
            if not os.path.isdir(proj_dir) or os.path.islink(proj_dir):
                continue
            for plat in ("WindowsNoEditor", "Windows"):
                cand = os.path.join(proj_dir, "Saved", "Config", plat, "Engine.ini")
                if os.path.isfile(cand) and not os.path.islink(cand):
                    rp = os.path.realpath(cand)
                    if rp not in seen:
                        seen.add(rp)
                        found.append(cand)
    return found


def _ue_ini_id(ini_path):
    """Stable deterministic identifier for a UE Engine.ini derived from its canonical path (never list index)."""
    norm = os.path.realpath(ini_path)
    return hashlib.sha256(norm.encode("utf-8", "replace")).hexdigest()[:16]


def _inspect_ini_key_all(text, section, key):
    """Inspect ALL [section] blocks & key=... occurrences.
    Returns (had_section, had_key, last_original_line, occurrences_list)."""
    lines = text.splitlines()
    spans = _section_spans(lines, section)
    if not spans:
        return False, False, None, []
    key_re = re.compile(rf"\s*{re.escape(key)}\s*=", re.I)
    occs = []
    for sec_idx, (start, end) in enumerate(spans):
        key_idx = 0
        for i in range(start + 1, end):
            if key_re.match(lines[i]):
                occs.append({"section_idx": sec_idx, "key_idx": key_idx, "line": lines[i]})
                key_idx += 1
    if occs:
        return True, True, occs[-1]["line"], occs
    return True, False, None, []


def _inspect_ini_key(text, section, key):
    """Inspect whether [section] and key=... already exist in an INI file; return (had_section, had_key, original_line)."""
    had_section, had_key, last_line, _occs = _inspect_ini_key_all(text, section, key)
    return had_section, had_key, last_line


def _copy_atomic(src, dst):
    """Atomically copy a regular file to dst via unique O_EXCL|O_NOFOLLOW temp file + fsync + os.replace."""
    if os.path.islink(dst):
        raise OSError(getattr(errno, "ELOOP", errno.EPERM), "symlink refused", dst)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = _unique_tmp_path(dst)
    try:
        fd = os.open(tmp, _TMP_OPEN_FLAGS, 0o644)
        try:
            wf = os.fdopen(fd, "wb")
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        with wf, open(src, "rb") as rf:
            shutil.copyfileobj(rf, wf, 1024 * 1024)
            wf.flush()
            try:
                os.fsync(wf.fileno())
            except OSError:
                pass
        os.replace(tmp, dst)
    finally:
        if os.path.lexists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def write_ue_journal(backup_dir, records):
    """Persist an atomic local journal alongside UE Engine.ini backups as a crash-recovery safety net."""
    if not backup_dir:
        return
    jpath = os.path.join(backup_dir, "records.json")
    if not records:
        if os.path.lexists(jpath):
            try:
                os.remove(jpath)
            except OSError:
                pass
        return
    os.makedirs(backup_dir, exist_ok=True)
    payload = json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8")
    _write_bytes_atomic(jpath, payload)


def _revert_ini_key(path, section, key, had_section, had_key, original_line, original_occurrences=None):
    """Surgically revert ONLY one key across all matching [section] blocks, preserving encoding/BOM and later user edits."""
    text, enc, bom = _read_ini_text(path)
    nl = "\r\n" if "\r\n" in text else "\n"
    trailing_nl = text.endswith(("\n", "\r"))
    lines = text.splitlines()
    spans = _section_spans(lines, section)
    key_re = re.compile(rf"\s*{re.escape(key)}\s*=", re.I)
    changed = False
    if spans:
        if had_key and (original_occurrences or original_line is not None):
            by_sec = {}
            for occ in (original_occurrences or ()):
                if isinstance(occ, dict) and isinstance(occ.get("line"), str):
                    by_sec.setdefault(int(occ.get("section_idx", 0)), []).append(occ["line"])
            if by_sec:
                for sec_idx in range(len(spans) - 1, -1, -1):
                    start, end = spans[sec_idx]
                    want_lines = by_sec.get(sec_idx, [])
                    match_idxs = [i for i in range(start + 1, end) if key_re.match(lines[i])]
                    for k_i, want_l in enumerate(want_lines):
                        if k_i < len(match_idxs):
                            if lines[match_idxs[k_i]] != want_l:
                                lines[match_idxs[k_i]] = want_l
                                changed = True
                        else:
                            lines.insert(end, want_l)
                            end += 1
                            changed = True
                    for extra_i in reversed(match_idxs[len(want_lines):]):
                        del lines[extra_i]
                        changed = True
            else:
                found_any = False
                for start, end in spans:
                    for i in range(start + 1, end):
                        if key_re.match(lines[i]):
                            found_any = True
                            if lines[i] != original_line:
                                lines[i] = original_line
                                changed = True
                if not found_any and original_line is not None:
                    lines.insert(spans[-1][1], original_line)
                    changed = True
        elif not had_key:
            for start, end in reversed(spans):
                match_idxs = [i for i in range(start + 1, end) if key_re.match(lines[i])]
                for i in reversed(match_idxs):
                    del lines[i]
                    end -= 1
                    changed = True
                if not had_section:
                    body = [l for l in lines[start + 1:end] if l.strip()]
                    if not body:
                        del lines[start:end]
                        if start > 0 and start == len(lines) and lines[start - 1] == "":
                            del lines[start - 1]
                        changed = True
    elif had_key and original_line is not None:
        lines += ["", f"[{section}]", original_line]
        changed = True
    if not changed:
        return False
    new = nl.join(lines) + (nl if (lines and trailing_nl) else "")
    _write_bytes_atomic(path, bom + new.encode(enc))
    return True


def apply_ue_dx11_fix(ini_paths, backup_dir, existing_records=None, persist_cb=None):
    """Transactionally apply r.NGX.DLSS.DilateMotionVectors=0 to each UE Engine.ini:
    1) Pre-flight captures baselines (encoding-safe, across duplicate sections/keys), writes deterministic path-hash
       safety backups atomically, and persists the complete recovery record list BEFORE modifying ANY Engine.ini.
    2) Preserves all pre-existing un-restored records (including legacy numeric-index backups) without overwriting originals.
    3) Cleans newly created backups & journal on Phase 1 failure, and rolls back newly patched files on Phase 2 failure."""
    os.makedirs(backup_dir, exist_ok=True)
    merged = collections.OrderedDict()
    preexisting_records = []
    preexisting_ids = set()
    for rec in existing_records or ():
        if isinstance(rec, dict) and rec.get("path"):
            rid = rec.get("id") or _ue_ini_id(rec["path"])
            copy_rec = dict(rec)
            merged[rid] = copy_rec
            preexisting_records.append(copy_rec)
            preexisting_ids.add(rid)

    def _persist(recs):
        write_ue_journal(backup_dir, recs)
        if persist_cb is not None:
            persist_cb(list(recs))

    # Phase 1: pre-flight inspect & back up every target BEFORE modifying a single Engine.ini
    targets = []
    seen_ids = set()
    created_bks = []
    try:
        for ini_path in ini_paths:
            if not os.path.isfile(ini_path) or os.path.islink(ini_path):
                continue
            fid = _ue_ini_id(ini_path)
            if fid in seen_ids:
                continue
            seen_ids.add(fid)
            prev = merged.get(fid)
            if prev is not None:
                bk = prev.get("backup") or os.path.join(backup_dir, f"{fid}_Engine.ini")
                if "had_key" in prev:
                    had_section = bool(prev["had_section"])
                    had_key = bool(prev["had_key"])
                    original_line = prev.get("original_line")
                    original_occs = prev.get("original_occurrences")
                else:
                    if not bk or not os.path.isfile(bk) or os.path.islink(bk):
                        raise InstallError(ds4_i18n.tr(
                            f"旧版 {os.path.basename(ini_path)} 备份缺失，无法安全覆盖原始记录，请先处理旧备份。",
                            f"Legacy backup for {os.path.basename(ini_path)} is missing; refusing to overwrite baseline.",
                        ))
                    bk_text, _enc, _bom = _read_ini_text(bk)
                    had_section, had_key, original_line, original_occs = _inspect_ini_key_all(
                        bk_text, UE_ENGINE_SECTION, UE_DILATE_KEY
                    )
                rec = {
                    "id": fid,
                    "path": ini_path,
                    "realpath": os.path.realpath(ini_path),
                    "backup": bk,
                    "section": prev.get("section") or UE_ENGINE_SECTION,
                    "key": prev.get("key") or UE_DILATE_KEY,
                    "had_section": had_section,
                    "had_key": had_key,
                    "original_line": original_line,
                    "applied_value": "0",
                }
                if original_occs:
                    rec["original_occurrences"] = original_occs
                merged[fid] = rec
                targets.append((fid, rec))
                continue

            orig_text, _enc, _bom = _read_ini_text(ini_path)
            had_section, had_key, original_line, original_occs = _inspect_ini_key_all(
                orig_text, UE_ENGINE_SECTION, UE_DILATE_KEY
            )
            bk = os.path.join(backup_dir, f"{fid}_Engine.ini")
            if not os.path.lexists(bk):
                _copy_atomic(ini_path, bk)
                created_bks.append(bk)
            rec = {
                "id": fid,
                "path": ini_path,
                "realpath": os.path.realpath(ini_path),
                "backup": bk,
                "section": UE_ENGINE_SECTION,
                "key": UE_DILATE_KEY,
                "had_section": had_section,
                "had_key": had_key,
                "original_line": original_line,
                "applied_value": "0",
            }
            if original_occs:
                rec["original_occurrences"] = original_occs
            merged[fid] = rec
            targets.append((fid, rec))

        if not targets:
            return list(merged.values())

        # Persist ALL planned recovery records BEFORE touching any Engine.ini on disk (crash-safe!)
        all_records = list(merged.values())
        _persist(all_records)
    except (OSError, InstallError):
        for bk in created_bks:
            if os.path.lexists(bk):
                try:
                    os.remove(bk)
                except OSError:
                    pass
        try:
            write_ue_journal(backup_dir, preexisting_records)
        except OSError:
            pass
        raise

    # Phase 2: apply patches; on any mid-way OSError, roll back newly modified files & persist exact remaining state
    newly_patched = []
    try:
        for fid, rec in targets:
            set_ini(rec["path"], [(rec["section"], rec["key"], rec["applied_value"])])
            if fid not in preexisting_ids:
                newly_patched.append((fid, rec))
    except OSError as e:
        rb = restore_ue_dx11_fix([r for _fid, r in newly_patched]) if newly_patched else {
            "restored": [], "remaining": [], "errors": []
        }
        # Clean up unused safety backups created for files that were never modified in Phase 2
        keep_ids = set(preexisting_ids) | {r.get("id") or _ue_ini_id(r["path"]) for r in rb["remaining"]}
        for fid, rec in targets:
            if fid not in keep_ids:
                bk = rec.get("backup", "")
                if bk and os.path.lexists(bk):
                    try:
                        os.remove(bk)
                    except OSError:
                        pass
        final_records = [r for fid, r in merged.items() if fid in keep_ids]
        try:
            _persist(final_records)
        except OSError:
            pass
        err_msg = e.strerror or str(e)
        if rb["remaining"]:
            rb_errs = "; ".join(rb["errors"]) or err_msg
            raise InstallError(ds4_i18n.tr(
                f"写入 Engine.ini 中途失败（{err_msg}），且部分文件回滚失败（{rb_errs}）；已保留未还原文件的恢复记录与备份，请检查权限后重试关闭或修复。",
                f"Failed mid-way while updating Engine.ini ({err_msg}) and rollback was incomplete ({rb_errs}); kept recovery records and backups so you can retry safely.",
            )) from e
        raise InstallError(ds4_i18n.tr(
            f"写入 Engine.ini 失败（{err_msg}），已自动回滚本次修改。",
            f"Failed to update Engine.ini ({err_msg}); automatically rolled back this change.",
        )) from e

    return all_records


def restore_ue_dx11_fix(records):
    """Surgically restore ONLY the plugin-edited UE Engine.ini key (preserving later user edits).
    Never skips missing backups or I/O failures silently; returns {'restored': [...], 'remaining': [...], 'errors': [...]}."""
    restored = []
    remaining = []
    errors = []
    for rec in records or ():
        if not isinstance(rec, dict) or not rec.get("path"):
            continue
        path = rec.get("path", "")
        bk = rec.get("backup", "")
        section = rec.get("section") or UE_ENGINE_SECTION
        key = rec.get("key") or UE_DILATE_KEY
        if os.path.islink(path):
            remaining.append(rec)
            errors.append(f"{os.path.basename(path)}: symlink refused")
            continue
        if not os.path.lexists(path):
            # Game or Proton prefix removed; nothing left modified on disk
            if bk and os.path.lexists(bk):
                try:
                    os.remove(bk)
                except OSError:
                    pass
            restored.append(rec)
            continue
        if "had_key" in rec:
            had_section = bool(rec.get("had_section"))
            had_key = bool(rec.get("had_key"))
            original_line = rec.get("original_line")
            original_occs = rec.get("original_occurrences")
        else:
            # Legacy record without key-level baseline: require non-symlink regular backup snapshot
            if not bk or not os.path.isfile(bk) or os.path.islink(bk):
                remaining.append(rec)
                errors.append(ds4_i18n.tr(
                    f"缺少 {os.path.basename(path)} 的原始备份，无法确认修改前配置",
                    f"missing backup for {os.path.basename(path)}",
                ))
                continue
            try:
                bk_text, _enc, _bom = _read_ini_text(bk)
                had_section, had_key, original_line, original_occs = _inspect_ini_key_all(bk_text, section, key)
            except OSError as e:
                remaining.append(rec)
                errors.append(f"{os.path.basename(path)}: {e.strerror or e}")
                continue
        try:
            _revert_ini_key(path, section, key, had_section, had_key, original_line, original_occs)
        except OSError as e:
            remaining.append(rec)
            errors.append(f"{os.path.basename(path)}: {e.strerror or e}")
            continue
        if bk and os.path.lexists(bk):
            try:
                os.remove(bk)
            except OSError:
                pass
        restored.append(rec)
    return {"restored": restored, "remaining": remaining, "errors": errors}


# ---- install / uninstall ----

class InstallError(Exception):
    pass


def install(exe_dir, exe_name, package_dir, fsr4_files, settings, proxy=None, upscalers=None, remembered=None,
            reframework=None, build="", ref_build="", game_name="", avoid_proxies=None):
    """Copies OptiScaler (OptiScaler.dll under the proxy name), the FSR 4 files into its subfolder and the settings,
    plus the game's input settings when its upscalers are given (game_inputs), and REFramework's dinput8.dll when its
    path is given (the widget's AddREFramework; a dinput8.dll the game already has is left alone).
    Returns the manifest: created files, backed-up files, proxy name, "reframework" true when it was added, and the
    OptiScaler and REFramework builds it copied (opti_build, ref_build: update_opti brings them up to date).
    ReShade already in the game (hdr_tool) is shared: renamed ReShade64.dll, OptiScaler takes its loader name and loads
    it ("reshade_from" in the manifest, put back at uninstall). Special K keeps its name and OptiScaler takes the next
    free one (pick_proxy skips names that are taken). Rolls back on failure."""
    exe_dir = os.path.normpath(exe_dir)
    if not exe_dir or not os.path.isdir(exe_dir) or os.path.islink(exe_dir):
        raise InstallError(ds4_i18n.tr(
            "游戏目录无效或为符号链接，已中止操作。",
            "Game folder is invalid or a symlink; aborted.",
        ))
    meta = os.path.join(exe_dir, META)
    # Pre-flight FIRST: recover any valid incomplete prior install/rollback BEFORE inspecting hdr_tool() or picking a
    # proxy so ReShade renaming and proxy selection always see the clean pre-install disk state!
    if os.path.lexists(meta):
        prev_manifest, prev_issue = _inspect_manifest_state(exe_dir)
        if prev_issue:
            raise InstallError(prev_issue)
        if prev_manifest is not None:
            uninstall(exe_dir, prev_manifest)
    tool = hdr_tool(exe_dir)
    luma = bool(tool and tool[0] == "luma")
    reshade = bool(tool and tool[0] in ("reshade", "luma"))
    reshade_from = tool[1] if reshade and tool[1].lower() != RESHADE_DLL.lower() else None
    if reshade_from:
        if os.path.islink(os.path.join(exe_dir, reshade_from)):
            raise InstallError(ds4_i18n.tr(
                f"{reshade_from} 为符号链接，无法安全重命名为 {RESHADE_DLL}，已中止安装。",
                f"{reshade_from} is a symlink and cannot be safely renamed to {RESHADE_DLL}; aborted install.",
            ))
        if os.path.lexists(os.path.join(exe_dir, RESHADE_DLL)):
            raise InstallError(ds4_i18n.tr(
                f"此游戏目录存在两份 ReShade（{reshade_from} 与 {RESHADE_DLL}），请保留其中一份后重试。",
                f"ReShade is in this game twice ({reshade_from} and {RESHADE_DLL}). Keep one and try again.",
            ))
    specialk_name = tool[1].lower() if tool and tool[0] == "specialk" else None
    avoid_set = {p.lower() for p in (avoid_proxies or ()) if p}
    if specialk_name:
        avoid_set.add(specialk_name)
    if specialk_name and proxy and proxy.lower() == specialk_name:
        proxy = None  # Never overwrite Special K even when an explicit proxy was requested
    if not proxy and reshade_from and reshade_from.lower() in PROXY_NAMES \
            and reshade_from.lower() not in avoid_set \
            and not LOADER_RULES.get((exe_name or "").lower()):
        proxy = reshade_from.lower()  # the name the launch options already load
    if remembered and remembered.lower() in avoid_set:
        remembered = None
    proxy = proxy or pick_proxy(
        exe_dir, exe_name, tried=avoid_set,
        remembered=remembered, game_name=game_name,
    )
    if not proxy:
        raise InstallError(ds4_i18n.tr(
            "此游戏目录中所有可用的代理 DLL 文件名均已被占用。",
            "Every name OptiScaler can load under is already taken in this game's folder.",
        ))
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
            if rel.lower() == "optiscaler.dll":
                target_rel = proxy
            elif rel.lower() == "optiscaler.ini":
                target_rel = "OptiScaler.ini"
            else:
                target_rel = rel
            plan.append((os.path.join(dirpath, f), target_rel))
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
            _backup_for_tracking(exe_dir, meta, manifest, rel)
            rel_key = _norm_rel(rel).lower()
            if not any(_norm_rel(r).lower() == rel_key for r in manifest["created"]):
                manifest["created"].append(rel)
            if os.path.basename(rel).lower() in (DX12_FSR4, VK_FSR4):
                manifest.setdefault("fsr4_hashes", {})[rel_key] = _sha256_regular_file(src).lower()
            # Persist manifest BEFORE modifying dst so any mid-copy failure or crash knows to restore backup
            _save(meta, manifest)
            _copy_atomic(src, dst)
        ini = os.path.join(exe_dir, "OptiScaler.ini")
        if not any(_norm_rel(r).lower() == "optiscaler.ini" for r in manifest["created"]):
            _backup_for_tracking(exe_dir, meta, manifest, "OptiScaler.ini")
            manifest["created"].append("OptiScaler.ini")
            _save(meta, manifest)
        set_ini(ini, ini_settings(**settings, font_known=overlay_font_known(exe_dir)) + game_values(exe_dir, exe_name, game_name) + (
            game_inputs(exe_dir, exe_name, upscalers) if upscalers is not None else []) + (
            LUMA_INI if manifest.get("luma") else RESHADE_INI if manifest["reshade"] else []))
        pre_ref_low = {n.lower() for n in manifest.get("reframework_preexisting", [])}
        if manifest.get("reframework") and REFRAMEWORK_CONFIG.lower() not in pre_ref_low:
            # REFramework opens its menu on every launch; with RememberMenuState it starts closed (Insert opens it)
            _set_lines(os.path.join(exe_dir, REFRAMEWORK_CONFIG), {"REFrameworkConfig_RememberMenuState": "true",
                                                                    "REFrameworkConfig_MenuOpen": "false"})
        _save(meta, manifest)
    except (OSError, InstallError) as e:
        rb_err = None
        try:
            uninstall(exe_dir, manifest)
        except (OSError, InstallError) as re_err:
            rb_err = re_err
        detail = str(e) if isinstance(e, InstallError) else (e.strerror or str(e))
        if rb_err is not None:
            raise InstallError(ds4_i18n.tr(
                f"无法将 OptiScaler 复制到游戏目录（{detail}），且自动回滚未完全成功，已保留备份以便重试卸载。",
                f"Couldn't copy OptiScaler into the game folder ({detail}), and rollback was incomplete; backups were preserved.",
            )) from e
        if isinstance(e, InstallError):
            raise
        raise InstallError(ds4_i18n.tr(
            f"无法将 OptiScaler 复制到游戏目录（{detail}）。",
            f"Couldn't copy OptiScaler into the game folder ({detail}).",
        )) from e
    return manifest


def _mark_backup_restored(manifest, rel, bk_sha=""):
    """Record that rel's original backup was durably restored (with its SHA-256) so any leftover copy
    from a failed post-commit os.remove() is distinguished from an unconsumed original backup."""
    key = _norm_rel(rel).lower()
    restored = list(manifest.get("restored_backups", []))
    if not any(_norm_rel(r).lower() == key for r in restored):
        restored.append(rel)
    manifest["restored_backups"] = restored
    if bk_sha:
        hashes = dict(manifest.get("restored_backup_hashes", {}))
        hashes[key] = bk_sha.lower()
        manifest["restored_backup_hashes"] = hashes


def _clear_backup_restored(manifest, rel):
    """Remove rel from restored_backups / restored_backup_hashes once its backup copy is gone or refreshed."""
    key = _norm_rel(rel).lower()
    if "restored_backups" in manifest:
        rem = [r for r in manifest["restored_backups"] if _norm_rel(r).lower() != key]
        if rem:
            manifest["restored_backups"] = rem
        else:
            manifest.pop("restored_backups", None)
    if "restored_backup_hashes" in manifest:
        hashes = {k: v for k, v in manifest["restored_backup_hashes"].items() if _norm_rel(k).lower() != key}
        if hashes:
            manifest["restored_backup_hashes"] = hashes
        else:
            manifest.pop("restored_backup_hashes", None)


def _is_verified_restored_leftover(exe_dir, bk_root, disk_rel, manifest):
    """True ONLY when disk_rel in .deckscale4/backup/ is proven to be a redundant copy from an already-completed
    restore (either byte-identical to live target OR matching the exact SHA-256 recorded in restored_backup_hashes
    when restoration committed)."""
    key = _norm_rel(disk_rel).lower()
    restored_keys = {_norm_rel(r).lower() for r in manifest.get("restored_backups", [])}
    if key not in restored_keys:
        return False
    bk_p = os.path.join(bk_root, disk_rel)
    live_p = os.path.join(exe_dir, disk_rel)
    if not _inside_dir(bk_root, bk_p) or os.path.islink(bk_p) or not os.path.isfile(bk_p):
        return False
    if _inside_dir(exe_dir, live_p) and _same_regular_file(bk_p, live_p):
        return True
    expected_sha = (manifest.get("restored_backup_hashes") or {}).get(key, "").lower()
    if expected_sha:
        try:
            return _sha256_regular_file(bk_p).lower() == expected_sha
        except OSError:
            return False
    return False


def _backup_for_tracking(exe_dir, meta, manifest, rel):
    """Safely back up a pre-existing user file at rel before the plugin creates/modifies it.
    - Fresh path: copies dst atomically to .deckscale4/backup/<rel>.
    - Stale redundant backup from an earlier completed restore (verified via restored_backups + content/hash):
      overwrites the stale backup with the user's CURRENT dst so later edits are never lost on next disable!
    - Unrecorded backup on disk (neither active in backups nor verified restored leftover):
      aborts with InstallError to avoid silently reusing or overwriting an unknown original backup."""
    dst = os.path.join(exe_dir, rel)
    bk_root = os.path.join(meta, "backup")
    backup = os.path.join(bk_root, rel)
    if not _is_safe_rel(rel) or not _inside_dir(exe_dir, dst) or not _inside_dir(bk_root, backup):
        raise InstallError(ds4_i18n.tr(
            f"备份目标路径无效或越界：{rel}，已中止操作。",
            f"Backup path is invalid or escapes game folder: {rel}; aborted.",
        ))
    key = _norm_rel(rel).lower()
    in_backups = any(_norm_rel(r).lower() == key for r in manifest.get("backups", []))
    if not os.path.lexists(dst) or in_backups:
        return
    if not os.path.lexists(backup):
        _copy_atomic(dst, backup)
    elif _is_verified_restored_leftover(exe_dir, bk_root, rel, manifest):
        # Stale backup leftover from a previous completed disable whose os.remove() failed: refresh with current user file!
        _copy_atomic(dst, backup)
    else:
        raise InstallError(ds4_i18n.tr(
            f"检测到未登记的残留备份文件（{rel}），为防止覆盖或误用旧备份已中止操作。",
            f"Found unrecorded leftover backup for {rel}; aborted to avoid overwriting or reusing a stale backup.",
        ))
    manifest["backups"].append(rel)
    _clear_backup_restored(manifest, rel)


def _place(exe_dir, meta, manifest, src, rel):
    """src copied to rel in the game folder, tracked like install's files: a file that isn't ours yet is atomically
    backed up first (refreshing any stale restored backup, never overwriting an unconsumed original backup) so
    uninstall puts it back losslessly."""
    dst = os.path.join(exe_dir, rel)
    if not _is_safe_rel(rel) or not _inside_dir(exe_dir, dst):
        raise InstallError(ds4_i18n.tr(
            f"目标路径无效或含符号链接：{rel}，已中止操作。",
            f"Target path is invalid or a symlink: {rel}; aborted.",
        ))
    changed_meta = False
    rel_key = _norm_rel(rel).lower()
    fresh_backup_path = None
    snap_manifest = {
        "created": list(manifest.get("created", [])),
        "backups": list(manifest.get("backups", [])),
        "restored_backups": list(manifest["restored_backups"]) if "restored_backups" in manifest else None,
        "restored_backup_hashes": dict(manifest["restored_backup_hashes"]) if "restored_backup_hashes" in manifest else None,
        "fsr4_hashes": dict(manifest["fsr4_hashes"]) if "fsr4_hashes" in manifest else None,
    }
    if not any(_norm_rel(r).lower() == rel_key for r in manifest["created"]):
        bk_path = os.path.join(meta, "backup", rel)
        had_bk_file = os.path.lexists(bk_path)
        _backup_for_tracking(exe_dir, meta, manifest, rel)
        if not had_bk_file and os.path.lexists(bk_path):
            fresh_backup_path = bk_path
        manifest["created"].append(rel)
        changed_meta = True
    if os.path.basename(rel).lower() in (DX12_FSR4, VK_FSR4) and os.path.isfile(src):
        manifest.setdefault("fsr4_hashes", {})[rel_key] = _sha256_regular_file(src).lower()
        changed_meta = True
    if changed_meta:
        try:
            _save(meta, manifest)  # persisted before writing so a mid-update failure never orphans a backup
        except OSError:
            manifest["created"] = snap_manifest["created"]
            manifest["backups"] = snap_manifest["backups"]
            for k in ("restored_backups", "restored_backup_hashes", "fsr4_hashes"):
                if snap_manifest[k] is None:
                    manifest.pop(k, None)
                else:
                    manifest[k] = snap_manifest[k]
            if fresh_backup_path and os.path.lexists(fresh_backup_path):
                try:
                    os.remove(fresh_backup_path)
                except OSError:
                    pass
            raise
    _copy_atomic(src, dst)


def repair(exe_dir, package_dir, fsr4_files, settings, reframework=None, optipatcher=None, upscalers=None,
           game_name="", unity_bridge_asi=None, unity_bridge_ini=None):
    """What a game update or Steam's file check undid, put back: each file the setup made that's gone, and the loader
    DLL when Steam put the game's own file of that name back over it (a different size than OptiScaler's). Leaves a
    game whose folder is gone (uninstalled) alone. Returns the files put back."""
    exe_dir = os.path.normpath(exe_dir)
    if not os.path.isdir(exe_dir) or os.path.islink(exe_dir):
        return []
    manifest, issue = _inspect_manifest_state(exe_dir)
    if issue:
        raise InstallError(issue)
    if not manifest or not manifest.get("proxy"):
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
        if os.path.islink(dst):
            raise InstallError(ds4_i18n.tr(
                f"修复目标为符号链接：{rel}，已中止修复。",
                f"Repair target is a symlink: {rel}; aborted.",
            ))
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
        if not _inside_dir(exe_dir, dst) or os.path.islink(dst):
            raise InstallError(ds4_i18n.tr(
                f"修复目标路径无效或为符号链接：{rel}，已中止修复。",
                f"Repair target path is invalid or a symlink: {rel}; aborted.",
            ))
        src = sources.get(rel)
        if rel.lower() == "optiscaler.ini":
            if not os.path.lexists(dst):
                template = os.path.join(package_dir, "OptiScaler.ini")
                staged = _unique_tmp_path(dst)
                try:
                    if os.path.isfile(template):
                        _copy_atomic(template, staged)
                    exe_name = manifest.get("exe_name", "")
                    gname = game_name or manifest.get("game_name", "")
                    set_ini(staged, ini_settings(**settings, font_known=overlay_font_known(exe_dir)) +
                            game_values(exe_dir, exe_name, gname) +
                            (game_inputs(exe_dir, exe_name, upscalers) if upscalers is not None else []) +
                            (OPTIPATCHER_INI if (manifest.get("optipatcher") or manifest.get("unity_bridge")) else []) +
                            (LUMA_INI if manifest.get("luma") else RESHADE_INI if manifest.get("reshade") else []))
                    os.replace(staged, dst)
                finally:
                    if os.path.lexists(staged):
                        try:
                            os.remove(staged)
                        except OSError:
                            pass
                put_back.append(rel)
            continue
        if _norm_rel(rel).lower() == _norm_rel(UNITY_BRIDGE_INI_REL).lower() and not os.path.lexists(dst) and manifest.get("unity_bridge"):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            staged = _unique_tmp_path(dst)
            try:
                if src and os.path.isfile(src):
                    _copy_atomic(src, staged)
                set_ini(staged, [(UNITY_BRIDGE_SECTION, "ForceTaa", "true" if manifest.get("unity_force_taa") else "false")])
                os.replace(staged, dst)
            finally:
                if os.path.lexists(staged):
                    try:
                        os.remove(staged)
                    except OSError:
                        pass
            put_back.append(rel)
            continue
        if not src or not os.path.isfile(src):
            continue
        replaced = rel == manifest["proxy"] and os.path.isfile(dst) and not os.path.islink(dst) and os.path.getsize(dst) != os.path.getsize(src)
        if not os.path.lexists(dst) or replaced:
            if os.path.basename(rel).lower() in (DX12_FSR4, VK_FSR4):
                manifest.setdefault("fsr4_hashes", {})[_norm_rel(rel).lower()] = _sha256_regular_file(src).lower()
                _save(os.path.join(exe_dir, META), manifest)
            _copy_atomic(src, dst)
            put_back.append(rel)
    return put_back


def _move_old_optipatcher(exe_dir, manifest):
    """A 2.2.25 setup's plugins/OptiPatcher.asi (next to the exe, where OptiScaler never looks) moved safely into
    OptiScaler/plugins via _place() (so any pre-existing user OptiScaler/plugins/OptiPatcher.asi is backed up first
    instead of overwritten!), any original file backed up at the old location is atomically restored, and the old
    plugins folder is removed only when empty. The player's other files stay untouched. True when something moved."""
    if OLD_OPTIPATCHER_REL not in manifest.get("created", []):
        return False
    old, new = os.path.join(exe_dir, OLD_OPTIPATCHER_REL), os.path.join(exe_dir, OPTIPATCHER_REL)
    if not _inside_dir(exe_dir, old) or not _inside_dir(exe_dir, new):
        raise InstallError(ds4_i18n.tr(
            "旧版 OptiPatcher 迁移路径无效或含符号链接，已中止迁移。",
            "Legacy OptiPatcher migration path is invalid or a symlink; aborted migration.",
        ))
    meta = os.path.join(exe_dir, META)
    bk_root = os.path.join(meta, "backup")
    if os.path.isfile(old):
        # Reuse _place() so an existing user OptiScaler/plugins/OptiPatcher.asi is backed up before replacement!
        _place(exe_dir, meta, manifest, old, OPTIPATCHER_REL)
    if OLD_OPTIPATCHER_REL in manifest.get("backups", []):
        bk_old = os.path.join(bk_root, OLD_OPTIPATCHER_REL)
        if not _inside_dir(bk_root, bk_old) or not os.path.isfile(bk_old) or os.path.islink(bk_old):
            raise InstallError(ds4_i18n.tr(
                f"旧版 OptiPatcher 迁移缺少 {OLD_OPTIPATCHER_REL} 的原始备份，已中止并保留现有文件。",
                f"Missing original backup for {OLD_OPTIPATCHER_REL} during migration; aborted with files kept.",
            ))
        bk_sha = _sha256_regular_file(bk_old)
        _copy_atomic(bk_old, old)
        manifest["backups"] = [r for r in manifest.get("backups", []) if r != OLD_OPTIPATCHER_REL]
        manifest["created"] = [r for r in manifest.get("created", []) if r != OLD_OPTIPATCHER_REL]
        _mark_backup_restored(manifest, OLD_OPTIPATCHER_REL, bk_sha)
        _save(meta, manifest)
        try:
            os.remove(bk_old)
            _clear_backup_restored(manifest, OLD_OPTIPATCHER_REL)
            _save(meta, manifest)
        except OSError:
            pass
    else:
        if os.path.isfile(old):
            os.remove(old)
        manifest["created"] = [r for r in manifest.get("created", []) if r != OLD_OPTIPATCHER_REL]
        _save(meta, manifest)
    try:
        os.rmdir(os.path.dirname(old))  # only when empty: the player's own plugins stay
    except OSError:
        pass
    return True


def move_old_optipatcher(exe_dir):
    """_move_old_optipatcher for a set-up game folder. True when something moved."""
    manifest, issue = _inspect_manifest_state(exe_dir)
    if issue:
        raise InstallError(issue)
    return bool(manifest and _move_old_optipatcher(exe_dir, manifest))


def add_optipatcher(exe_dir, asi, tag):
    """OptiPatcher put next to a set-up game's OptiScaler (plugins/OptiPatcher.asi, LoadAsiPlugins=true), or brought to
    another release. Tracked in the manifest, so uninstall and repair handle it. False when the game isn't set up here
    or already has that release."""
    exe_dir = os.path.normpath(exe_dir)
    if not exe_dir or not os.path.lexists(exe_dir):
        return False
    manifest, issue = _inspect_manifest_state(exe_dir)
    if issue:
        raise InstallError(issue)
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
    If rel already exists on disk and wasn't created by this plugin yet, copy the untouched current user file to
    .deckscale4/backup/<rel> first (refreshing any stale restored backup) so disable/uninstall restores it losslessly."""
    rel_key = _norm_rel(rel).lower()
    if any(_norm_rel(r).lower() == rel_key for r in manifest["created"]):
        return
    bk_path = os.path.join(meta, "backup", rel)
    had_bk_file = os.path.lexists(bk_path)
    snap_manifest = {
        "created": list(manifest.get("created", [])),
        "backups": list(manifest.get("backups", [])),
        "restored_backups": list(manifest["restored_backups"]) if "restored_backups" in manifest else None,
        "restored_backup_hashes": dict(manifest["restored_backup_hashes"]) if "restored_backup_hashes" in manifest else None,
    }
    _backup_for_tracking(exe_dir, meta, manifest, rel)
    fresh_backup_path = bk_path if (not had_bk_file and os.path.lexists(bk_path)) else None
    manifest["created"].append(rel)
    try:
        _save(meta, manifest)
    except OSError:
        manifest["created"] = snap_manifest["created"]
        manifest["backups"] = snap_manifest["backups"]
        for k in ("restored_backups", "restored_backup_hashes"):
            if snap_manifest[k] is None:
                manifest.pop(k, None)
            else:
                manifest[k] = snap_manifest[k]
        if fresh_backup_path and os.path.lexists(fresh_backup_path):
            try:
                os.remove(fresh_backup_path)
            except OSError:
                pass
        raise


def add_unity_bridge(exe_dir, asi, ini_src, tag, force_taa=False):
    """Place UnityUpscalerBridge.asi (+ UnityUpscalerBridge.ini) into OptiScaler/plugins/ and enable LoadAsiPlugins.
    Tracked in manifest.json (backing up any pre-existing user .asi/.ini before touching them) so remove_unity_bridge()
    and uninstall() restore originals cleanly; rolls back newly deployed files on mid-way failure. Returns True when changed."""
    exe_dir = os.path.normpath(exe_dir)
    if not exe_dir or not os.path.lexists(exe_dir):
        return False
    manifest, issue = _inspect_manifest_state(exe_dir)
    if issue:
        raise InstallError(issue)
    if not manifest or not manifest.get("proxy") or not tag or not os.path.isfile(asi):
        return False
    meta = os.path.join(exe_dir, META)
    asi_dst = os.path.join(exe_dir, UNITY_BRIDGE_REL)
    ini_dst = os.path.join(exe_dir, UNITY_BRIDGE_INI_REL)
    was_enabled = bool(manifest.get("unity_bridge"))
    changed = False
    did_place = False
    ini_updated = False
    try:
        if manifest.get("unity_bridge") != tag or not os.path.isfile(asi_dst):
            manifest["unity_bridge"] = tag
            _place(exe_dir, meta, manifest, asi, UNITY_BRIDGE_REL)
            did_place = True
            _save(meta, manifest)
            changed = True
        if not os.path.isfile(ini_dst):
            if ini_src and os.path.isfile(ini_src):
                _place(exe_dir, meta, manifest, ini_src, UNITY_BRIDGE_INI_REL)
            else:
                os.makedirs(os.path.dirname(ini_dst), exist_ok=True)
                _track_existing_for_edit(exe_dir, meta, manifest, UNITY_BRIDGE_INI_REL)
            did_place = True
            changed = True
        else:
            # User already has UnityUpscalerBridge.ini (not created by us): back up untouched original BEFORE editing.
            _track_existing_for_edit(exe_dir, meta, manifest, UNITY_BRIDGE_INI_REL)
            did_place = True
        set_ini(ini_dst, [(UNITY_BRIDGE_SECTION, "ForceTaa", "true" if force_taa else "false")])
        set_ini(os.path.join(exe_dir, "OptiScaler.ini"), OPTIPATCHER_INI)
        ini_updated = True
        if manifest.get("unity_force_taa") != bool(force_taa):
            manifest["unity_force_taa"] = bool(force_taa)
            changed = True
        _save(meta, manifest)
    except (OSError, InstallError) as e:
        if not was_enabled and (did_place or manifest.get("unity_bridge")):
            try:
                remove_unity_bridge(exe_dir, touch_ini=ini_updated, allow_unmarked=True)
            except (OSError, InstallError) as rb_err:
                detail = str(e) if isinstance(e, InstallError) else (e.strerror or str(e))
                rb_detail = str(rb_err) if isinstance(rb_err, InstallError) else (rb_err.strerror or str(rb_err))
                raise InstallError(ds4_i18n.tr(
                    f"启用 Unity 桥接失败（{detail}），且自动回滚未完全成功（{rb_detail}），已保留备份以便重试。",
                    f"Failed to enable Unity Bridge ({detail}), and rollback was incomplete ({rb_detail}); backups were preserved for retry.",
                )) from e
        raise
    return changed


def set_unity_bridge_ini(exe_dir, force_taa):
    """Update ForceTaa in OptiScaler/plugins/UnityUpscalerBridge.ini for an installed game."""
    exe_dir = os.path.normpath(exe_dir)
    if not exe_dir or not os.path.lexists(exe_dir):
        return False
    manifest, issue = _inspect_manifest_state(exe_dir)
    if issue:
        raise InstallError(issue)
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


def _sha256_regular_file(path):
    """Compute SHA-256 hex digest of a regular non-symlink file."""
    if os.path.islink(path) or not os.path.isfile(path):
        raise OSError(f"not a regular file: {path}")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _norm_rel(rel):
    """Canonical forward-slash relative path key for cross-platform matching."""
    return rel.replace("\\", "/").strip("/")


def _is_safe_rel(rel):
    """True only for a non-empty relative path with no traversal, drive letter, leading slash, or NUL."""
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        return False
    if rel.startswith(("/", "\\")) or ":" in rel:
        return False
    parts = rel.replace("\\", "/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        return False
    return True


def _inside_dir(root_dir, target_path):
    """Verify target_path resolves strictly inside root_dir without path traversal or following symlinks."""
    if not root_dir or not target_path or "\x00" in str(target_path):
        return False
    root_abs = os.path.abspath(root_dir)
    root_real = os.path.realpath(root_abs)
    target_norm = os.path.normpath(os.path.abspath(target_path))
    parent_real = os.path.realpath(os.path.dirname(target_norm))
    if parent_real != root_real and not parent_real.startswith(root_real + os.sep):
        return False
    if os.path.islink(target_norm):
        return False
    try:
        rel = os.path.relpath(target_norm, root_abs)
    except ValueError:
        return False
    if rel == ".." or rel.startswith(".." + os.sep):
        return False
    cur = root_abs
    for part in rel.split(os.sep):
        if not part or part == ".":
            continue
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            return False
    return True


def _scan_dir_tree(root_dir, label_zh="备份目录", label_en="backup folder"):
    """Recursively enumerate regular files under root_dir without following symlinks.
    Returns (files_by_key, errors) where files_by_key maps normalized lowercase rel -> relative path.
    Any unreadable directory, invalid root, symlink, or special file is reported in errors."""
    found = {}
    errors = []
    if not os.path.lexists(root_dir):
        return found, errors
    if os.path.islink(root_dir) or not os.path.isdir(root_dir):
        errors.append(ds4_i18n.tr(f"{label_zh}无效或为符号链接", f"{label_en} is invalid or a symlink"))
        return found, errors
    stack = [root_dir]
    while stack:
        cur = stack.pop()
        try:
            names = os.listdir(cur)
        except OSError as e:
            rel_d = os.path.relpath(cur, root_dir).replace("\\", "/")
            errors.append(f"{rel_d} ({e.strerror or e})")
            continue
        for name in sorted(names):
            full = os.path.join(cur, name)
            rel_p = os.path.relpath(full, root_dir).replace("\\", "/")
            try:
                st = os.lstat(full)
            except OSError as e:
                errors.append(f"{rel_p} ({e.strerror or e})")
                continue
            mode = st.st_mode
            if stat.S_ISLNK(mode):
                errors.append(ds4_i18n.tr(f"{label_zh}含未验证符号链接：{rel_p}", f"unverified symlink in {label_en}: {rel_p}"))
                continue
            if stat.S_ISDIR(mode):
                stack.append(full)
            elif stat.S_ISREG(mode):
                found[_norm_rel(rel_p).lower()] = rel_p
            else:
                errors.append(ds4_i18n.tr(f"{label_zh}含特殊文件：{rel_p}", f"unsupported file in {label_en}: {rel_p}"))
    return found, errors


def _validate_manifest_structure(m):
    """Validate manifest.json field types & path safety. Returns error string or '' when valid."""
    if not isinstance(m, dict):
        return ds4_i18n.tr("记录根节点不是对象", "manifest root is not an object")
    created = m.get("created")
    if not isinstance(created, list) or not all(_is_safe_rel(r) for r in created):
        return ds4_i18n.tr("created 字段缺失、类型错误或含非法路径", "created field is missing, invalid, or unsafe")
    if "backups" in m:
        bks = m.get("backups")
        if not isinstance(bks, list) or not all(_is_safe_rel(r) for r in bks):
            return ds4_i18n.tr("backups 字段类型错误或含非法路径", "backups field has invalid type or unsafe path")
    if "extra" in m:
        ex = m.get("extra")
        if not isinstance(ex, list):
            return ds4_i18n.tr("extra 字段类型错误", "extra field is not a list")
        for item in ex:
            if isinstance(item, str):
                if not item or "\x00" in item:
                    return ds4_i18n.tr("extra 包含非法路径", "extra contains an unsafe path")
            elif isinstance(item, dict):
                p = item.get("path")
                sha = item.get("sha256")
                idir = item.get("install_dir")
                if not isinstance(p, str) or not p or "\x00" in p:
                    return ds4_i18n.tr("extra 记录缺少有效 path", "extra entry has invalid path")
                if sha is not None and not isinstance(sha, str):
                    return ds4_i18n.tr("extra 记录 sha256 类型错误", "extra entry has invalid sha256")
                if idir is not None and (not isinstance(idir, str) or "\x00" in idir):
                    return ds4_i18n.tr("extra 记录 install_dir 类型错误", "extra entry has invalid install_dir")
            else:
                return ds4_i18n.tr("extra 条目类型错误", "extra entry has invalid type")
    for list_key in ("prune_dirs", "restored_backups"):
        if list_key in m:
            vals = m.get(list_key)
            if not isinstance(vals, list) or not all(_is_safe_rel(r) for r in vals):
                return ds4_i18n.tr(f"{list_key} 字段类型错误或含非法路径", f"{list_key} field is invalid or unsafe")
    for dict_key in ("restored_backup_hashes", "fsr4_hashes"):
        if dict_key in m:
            dv = m.get(dict_key)
            if not isinstance(dv, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in dv.items()):
                return ds4_i18n.tr(f"{dict_key} 字段类型错误", f"{dict_key} field is invalid")
    if "proxy" in m and (not isinstance(m.get("proxy"), str) or not m.get("proxy")):
        return ds4_i18n.tr("proxy 字段类型错误", "proxy field is invalid")
    if "reframework_preexisting" in m:
        pre = m.get("reframework_preexisting")
        if not isinstance(pre, list) or not all(isinstance(x, str) for x in pre):
            return ds4_i18n.tr("reframework_preexisting 字段类型错误", "reframework_preexisting field is invalid")
    if m.get("reshade_from") and not _is_safe_rel(m.get("reshade_from")):
        return ds4_i18n.tr("reshade_from 含非法路径", "reshade_from contains an unsafe path")
    return ""


def _inspect_manifest_state(exe_dir, provided_manifest=None):
    """Strictly verify manifest.json structure and bidirectional consistency with .deckscale4/backup/ on disk.
    Returns (manifest_or_None, error_message_or_empty):
    - (None, '') means clean folder with no metadata/backups.
    - (manifest, '') means valid, disk-consistent manifest safe for install recovery, uninstall, or bridge ops.
    - (None, err) means unsafe/damaged/inconsistent state: caller MUST abort before modifying any file!"""
    if not exe_dir or not os.path.isdir(exe_dir) or os.path.islink(exe_dir):
        return None, ds4_i18n.tr("游戏目录无效或为符号链接，已中止操作。", "Game folder is invalid or a symlink; aborted.")
    meta = os.path.join(exe_dir, META)
    if not os.path.lexists(meta):
        if provided_manifest is None:
            return None, ""
        struct_err = _validate_manifest_structure(provided_manifest)
        if struct_err:
            return None, ds4_i18n.tr(
                f"安装记录结构损坏（{struct_err}），已保留现有文件。",
                f"Setup manifest is damaged ({struct_err}); kept existing files.",
            )
        m = dict(provided_manifest)
        if "backups" not in m:
            m["backups"] = []
        if m["backups"]:
            rel = m["backups"][0]
            return None, ds4_i18n.tr(
                f"缺少 {rel} 的原始备份文件，已保留当前文件与安装记录。请先恢复备份后再试。",
                f"A backup of {rel} is missing. Installed files and the setup record were left in place. Restore the backup before trying again.",
            )
        return m, ""

    if os.path.islink(meta) or not os.path.isdir(meta):
        return None, ds4_i18n.tr(
            "元数据目录 .deckscale4 无效或为符号链接，已中止操作并保留现有文件。",
            "Metadata directory .deckscale4 is invalid or a symlink; aborted with existing files preserved.",
        )

    bk_root = os.path.join(meta, "backup")
    disk_backups, scan_errors = _scan_dir_tree(bk_root, "备份目录", "backup folder")
    if scan_errors:
        detail = "; ".join(scan_errors)
        return None, ds4_i18n.tr(
            f"无法完整读取或校验备份目录（{detail}），已中止操作并保留全部游戏文件与原始备份。",
            f"Could not read or verify backup folder ({detail}); aborted with all game files and original backups preserved.",
        )

    rb_root = os.path.join(meta, "ub-rollback")
    rb_files, rb_errors = _scan_dir_tree(rb_root, "回滚目录", "rollback folder")
    if rb_errors:
        detail = "; ".join(rb_errors)
        return None, ds4_i18n.tr(
            f"无法完整读取或校验回滚目录（{detail}），已中止操作并保留全部游戏文件与原始备份。",
            f"Could not read or verify rollback folder ({detail}); aborted with all game files and original backups preserved.",
        )

    if provided_manifest is not None:
        m = provided_manifest
    else:
        mpath = os.path.join(meta, "manifest.json")
        if not os.path.lexists(mpath):
            if disk_backups or rb_files:
                return None, ds4_i18n.tr(
                    "检测到上次安装遗留的未消费备份或回滚文件且 manifest.json 缺失，为防止原始配置丢失已中止操作。请先检查 .deckscale4/backup/ 并还原原文件。",
                    "Found unconsumed backup or rollback files while manifest.json is missing; aborted to protect original user files. Inspect .deckscale4/backup/ first.",
                )
            return None, ""
        if os.path.islink(mpath) or not os.path.isfile(mpath):
            return None, ds4_i18n.tr(
                "安装记录 manifest.json 无效或为符号链接，已保留游戏文件与原始备份。",
                "Setup record manifest.json is invalid or a symlink; kept game files and original backups.",
            )
        try:
            with open(mpath, encoding="utf-8") as f:
                m = json.load(f)
        except (OSError, ValueError):
            return None, ds4_i18n.tr(
                "安装记录 manifest.json 损坏或无法解析，已中止操作并保留全部游戏文件与原始备份。",
                "Setup record manifest.json is corrupt or unreadable; aborted with all game files and original backups preserved.",
            )

    struct_err = _validate_manifest_structure(m)
    if struct_err:
        return None, ds4_i18n.tr(
            f"安装记录结构损坏（{struct_err}），已中止操作并保留全部游戏文件与原始备份。",
            f"Setup record structure is invalid ({struct_err}); aborted with all game files and original backups preserved.",
        )

    if "backups" not in m:
        if disk_backups:
            return None, ds4_i18n.tr(
                "安装记录缺少 backups 字段但磁盘存在未记录的原始备份，为防止原始配置丢失已中止操作并保留全部备份。",
                "Setup record is missing the backups field while original backups exist on disk; aborted with all backups preserved.",
            )
        m = dict(m)
        m["backups"] = []

    recorded_keys = {}
    for rel in m["backups"]:
        if not _inside_dir(exe_dir, os.path.join(exe_dir, rel)) or not _inside_dir(bk_root, os.path.join(bk_root, rel)):
            return None, ds4_i18n.tr(
                f"备份记录路径越界或含符号链接：{rel}，已中止操作。",
                f"Backup record path escapes game folder or traverses a symlink: {rel}; aborted.",
            )
        recorded_keys[_norm_rel(rel).lower()] = rel

    for rel in m["created"]:
        if not _inside_dir(exe_dir, os.path.join(exe_dir, rel)):
            return None, ds4_i18n.tr(
                f"安装记录路径越界或含符号链接：{rel}，已中止操作。",
                f"Manifest created path escapes game folder or traverses a symlink: {rel}; aborted.",
            )

    for rel in m.get("prune_dirs", []):
        if not _inside_dir(exe_dir, os.path.join(exe_dir, rel)):
            return None, ds4_i18n.tr(
                f"目录记录路径越界或含符号链接：{rel}，已中止操作。",
                f"Manifest prune_dirs path escapes game folder or traverses a symlink: {rel}; aborted.",
            )

    # Every recorded backup must exist on disk
    for key, rel in recorded_keys.items():
        if key not in disk_backups:
            return None, ds4_i18n.tr(
                f"缺少 {rel} 的原始备份文件，已保留当前文件与安装记录。请先恢复备份后再试。",
                f"A backup of {rel} is missing. Installed files and the setup record were left in place. Restore the backup before trying again.",
            )

    # Every backup file on disk must be recorded in manifest['backups'] OR proven already-restored via restored_backups
    unrecorded = []
    for key, disk_rel in sorted(disk_backups.items()):
        if key in recorded_keys:
            continue
        if _is_verified_restored_leftover(exe_dir, bk_root, disk_rel, m):
            continue
        unrecorded.append(disk_rel)
    if unrecorded:
        names = ", ".join(unrecorded[:5])
        return None, ds4_i18n.tr(
            f"检测到未被安装记录登记的原始备份文件（{names}），为防止误删用户原始配置已中止操作并保留全部备份。",
            f"Found unrecorded original backup file(s) on disk ({names}); aborted to protect user files and kept all backups.",
        )

    return m, ""


def remove_unity_bridge(exe_dir, *, touch_ini=True, allow_unmarked=False):
    """Transactionally remove plugin-tracked UnityUpscalerBridge.asi/.ini and restore any backed-up user originals.
    1) Unified pre-flight check validates manifest/backup tree, target paths, backups, file types & permissions BEFORE touching disk.
    2) Stages rollback copies and applies atomic temp-file replacements; if any operation fails mid-way, rolls back
       completed steps (or persists exact incomplete state for safe idempotent retry if rollback also fails).
    3) Clears unity_bridge / unity_force_taa (and LoadAsiPlugins only when touch_ini=True and OptiPatcher is absent)
       strictly after all file restorations succeed."""
    exe_dir = os.path.normpath(exe_dir)
    manifest, issue = _inspect_manifest_state(exe_dir)
    if issue:
        raise InstallError(issue)
    if not manifest:
        return False
    created_keys = {_norm_rel(r).lower() for r in manifest.get("created", [])}
    backups_keys = {_norm_rel(r).lower() for r in manifest.get("backups", [])}
    ub_keys = {_norm_rel(UNITY_BRIDGE_REL).lower(), _norm_rel(UNITY_BRIDGE_INI_REL).lower()}
    if not manifest.get("unity_bridge"):
        if not allow_unmarked or not (ub_keys & (created_keys | backups_keys)):
            return False
    meta = os.path.join(exe_dir, META)
    if not os.path.isdir(exe_dir) or os.path.islink(exe_dir) or not os.path.isdir(meta) or os.path.islink(meta):
        raise InstallError(ds4_i18n.tr(
            "游戏目录或安装元数据目录无效，已保留现有文件与 Unity 桥接状态。",
            "Game folder or metadata directory is invalid; kept existing files and Unity Bridge state.",
        ))

    # Phase 1: unified pre-flight validation of ALL targets before modifying a single file on disk
    plan = []
    preflight_errors = []
    for rel in (UNITY_BRIDGE_REL, UNITY_BRIDGE_INI_REL):
        rel_key = _norm_rel(rel).lower()
        path = os.path.join(exe_dir, rel)
        bk = os.path.join(meta, "backup", rel)
        parent = os.path.dirname(path)
        label = os.path.basename(rel)
        if rel_key in backups_keys:
            if not _inside_dir(exe_dir, path):
                preflight_errors.append(f"{label} ({ds4_i18n.tr('路径无效', 'invalid path')})")
                continue
            if not os.path.lexists(bk) or not os.path.isfile(bk) or os.path.islink(bk) or not os.access(bk, os.R_OK):
                preflight_errors.append(f"{label} ({ds4_i18n.tr('原始备份缺失或不可读', 'backup missing or unreadable')})")
                continue
            if os.path.isdir(path) and not os.path.islink(path):
                preflight_errors.append(f"{label} ({ds4_i18n.tr('目标为目录', 'target is a directory')})")
                continue
            if os.path.isdir(parent) and not os.access(parent, os.W_OK):
                preflight_errors.append(f"{label} ({ds4_i18n.tr('目标目录不可写', 'target folder not writable')})")
                continue
            plan.append(("restore", rel, path, bk))
        elif rel_key in created_keys:
            if os.path.lexists(path):
                if not _inside_dir(exe_dir, path):
                    preflight_errors.append(f"{label} ({ds4_i18n.tr('路径无效', 'invalid path')})")
                    continue
                if os.path.isdir(path) and not os.path.islink(path):
                    preflight_errors.append(f"{label} ({ds4_i18n.tr('目标为目录', 'target is a directory')})")
                    continue
                if os.path.isdir(parent) and not os.access(parent, os.W_OK):
                    preflight_errors.append(f"{label} ({ds4_i18n.tr('目标目录不可写', 'target folder not writable')})")
                    continue
                plan.append(("remove", rel, path, None))
            else:
                plan.append(("drop_meta", rel, path, None))
        # Else: untracked user file -> strictly untouched

    if preflight_errors:
        detail = "; ".join(preflight_errors)
        raise InstallError(ds4_i18n.tr(
            f"关闭 Unity 桥接前校验未通过（{detail}），已中止操作并保留全部现有文件与开启状态。",
            f"Unity Bridge pre-flight check failed ({detail}); aborted with all existing files and enabled state preserved.",
        ))

    # Phase 2: atomic staged execution with full rollback capability (backups remain untouched until commit!)
    rb_root = os.path.join(meta, "ub-rollback")
    applied = []  # list of (op, rel, path, rb_copy_or_None, existed_before)
    consumed_backups = []
    try:
        for op, rel, path, bk in plan:
            if op == "restore":
                existed = os.path.isfile(path) and not os.path.islink(path)
                rb_copy = None
                if existed:
                    rb_copy = os.path.join(rb_root, rel)
                    _copy_atomic(path, rb_copy)
                _copy_atomic(bk, path)
                applied.append((op, rel, path, rb_copy, existed))
                consumed_backups.append(bk)
            elif op == "remove":
                rb_copy = os.path.join(rb_root, rel)
                _copy_atomic(path, rb_copy)
                os.remove(path)
                applied.append((op, rel, path, rb_copy, True))
            elif op == "drop_meta":
                applied.append((op, rel, path, None, False))
    except OSError as e:
        rb_failed = []
        rolled_back_rels = set()
        for op, rel, path, rb_copy, existed in reversed(applied):
            if op == "drop_meta":
                rolled_back_rels.add(rel)
                continue
            try:
                if existed and rb_copy and os.path.isfile(rb_copy):
                    _copy_atomic(rb_copy, path)
                elif not existed and os.path.lexists(path):
                    os.remove(path)
                rolled_back_rels.add(rel)
            except OSError as re_err:
                rb_failed.append(f"{os.path.basename(rel)} ({re_err.strerror or re_err})")
        err_str = e.strerror or str(e)
        if not rb_failed:
            shutil.rmtree(rb_root, ignore_errors=True)
            raise InstallError(ds4_i18n.tr(
                f"恢复 Unity 桥接文件失败（{err_str}），已自动回滚已完成的操作并维持 Unity 桥接开启状态。",
                f"Failed to restore Unity Bridge files ({err_str}); automatically rolled back completed steps and kept Unity Bridge enabled.",
            )) from e
        # Partial rollback failure: write-ahead commit updated manifest FIRST; delete consumed backups ONLY after
        # _save() succeeds so a consecutive save failure never leaves manifest pointing at deleted backups!
        unrolled_done = {rel for op, rel, _p, _r, _ex in applied if op != "drop_meta" and rel not in rolled_back_rels}
        unrolled_keys = {_norm_rel(r).lower() for r in unrolled_done}
        new_manifest = dict(manifest)
        new_manifest["backups"] = [r for r in manifest.get("backups", []) if _norm_rel(r).lower() not in unrolled_keys]
        new_manifest["created"] = [r for r in manifest.get("created", []) if _norm_rel(r).lower() not in unrolled_keys]
        for r in unrolled_done:
            if _norm_rel(r).lower() in backups_keys:
                bk_p = os.path.join(meta, "backup", r)
                try:
                    bk_sha = _sha256_regular_file(bk_p) if os.path.isfile(bk_p) else ""
                except OSError:
                    bk_sha = ""
                _mark_backup_restored(new_manifest, r, bk_sha)
        new_manifest["unity_bridge_incomplete"] = True
        try:
            _save(meta, new_manifest)
        except OSError as save_err:
            raise InstallError(ds4_i18n.tr(
                f"恢复 Unity 桥接文件失败（{err_str}），回滚未完全成功（{'; '.join(rb_failed)}），且保存进度失败（{save_err.strerror or save_err}）；所有原始备份均已保留，释放空间或修复权限后可重试。",
                f"Failed to restore Unity Bridge files ({err_str}), rollback was incomplete ({'; '.join(rb_failed)}), and saving progress failed ({save_err.strerror or save_err}); all original backups were preserved for retry.",
            )) from e
        cleared_any = False
        for rel in unrolled_done:
            if _norm_rel(rel).lower() in backups_keys:
                bk_done = os.path.join(meta, "backup", rel)
                if os.path.lexists(bk_done):
                    try:
                        os.remove(bk_done)
                        _clear_backup_restored(new_manifest, rel)
                        cleared_any = True
                    except OSError:
                        pass
        if cleared_any:
            try:
                _save(meta, new_manifest)
            except OSError:
                pass
        raise InstallError(ds4_i18n.tr(
            f"恢复 Unity 桥接文件失败（{err_str}），且回滚未完全成功（{'; '.join(rb_failed)}）；已持久化当前未完成状态，修复后可安全重试。",
            f"Failed to restore Unity Bridge files ({err_str}) and rollback was incomplete ({'; '.join(rb_failed)}); persisted incomplete state for safe retry.",
        )) from e

    # Phase 3: write-ahead commit (OptiScaler.ini + manifest.json) BEFORE deleting any backups or rollback copies!
    handled_keys = {_norm_rel(rel).lower() for _op, rel, _p, _bk in plan}
    new_manifest = dict(manifest)
    new_manifest["backups"] = [r for r in manifest.get("backups", []) if _norm_rel(r).lower() not in handled_keys]
    new_manifest["created"] = [r for r in manifest.get("created", []) if _norm_rel(r).lower() not in handled_keys]
    restored_rel_map = {}
    for op, rel, _p, bk in plan:
        if op == "restore":
            try:
                bk_sha = _sha256_regular_file(bk) if bk and os.path.isfile(bk) else ""
            except OSError:
                bk_sha = ""
            _mark_backup_restored(new_manifest, rel, bk_sha)
            if bk:
                restored_rel_map[bk] = rel
    new_manifest.pop("unity_bridge", None)
    new_manifest.pop("unity_force_taa", None)
    new_manifest.pop("unity_bridge_incomplete", None)
    changed_ini = False
    ini_path = os.path.join(exe_dir, "OptiScaler.ini")
    try:
        if touch_ini and not new_manifest.get("optipatcher"):
            set_ini(ini_path, [("Plugins", "LoadAsiPlugins", "auto")])
            changed_ini = True
        _save(meta, new_manifest)
    except OSError as e:
        # Commit failed BEFORE deleting backups: restore OptiScaler.ini & roll back applied file changes from rb_root!
        if changed_ini:
            try:
                set_ini(ini_path, OPTIPATCHER_INI)
            except OSError:
                pass
        rb_failed = []
        rolled_back_rels = set()
        for op, rel, path, rb_copy, existed in reversed(applied):
            if op == "drop_meta":
                rolled_back_rels.add(rel)
                continue
            try:
                if existed and rb_copy and os.path.isfile(rb_copy):
                    _copy_atomic(rb_copy, path)
                elif not existed and os.path.lexists(path):
                    os.remove(path)
                rolled_back_rels.add(rel)
            except OSError as re_err:
                rb_failed.append(f"{os.path.basename(rel)} ({re_err.strerror or re_err})")
        err_str = e.strerror or str(e)
        if not rb_failed:
            shutil.rmtree(rb_root, ignore_errors=True)
            raise InstallError(ds4_i18n.tr(
                f"提交 Unity 桥接关闭记录失败（{err_str}），已保留原始备份并自动回滚文件修改，请释放空间或检查权限后重试。",
                f"Failed to commit Unity Bridge removal ({err_str}); kept original backups and rolled back file changes so you can retry.",
            )) from e
        raise InstallError(ds4_i18n.tr(
            f"提交 Unity 桥接关闭记录失败（{err_str}），且部分文件回滚失败（{'; '.join(rb_failed)}）；原始备份均已保留，修复后可重试。",
            f"Failed to commit Unity Bridge removal ({err_str}) and rollback was incomplete ({'; '.join(rb_failed)}); original backups were preserved for retry.",
        )) from e

    # Cleanup consumed backups & rollback staging ONLY AFTER manifest.json has been durably committed.
    # For backups that delete cleanly, drop them from restored_backups; if os.remove fails, keep their recorded
    # SHA-256 in restored_backup_hashes so re-enabling refreshes the backup with user's latest config instead of reusing it!
    cleared_any = False
    for bk in consumed_backups:
        try:
            if os.path.lexists(bk):
                os.remove(bk)
            rel_done = restored_rel_map.get(bk)
            if rel_done:
                _clear_backup_restored(new_manifest, rel_done)
                cleared_any = True
        except OSError:
            pass
    if cleared_any:
        try:
            _save(meta, new_manifest)
        except OSError:
            pass
    shutil.rmtree(rb_root, ignore_errors=True)
    return True


def sync_game_components(exe_dir, package_dir, fsr4_files, settings, optipatcher_asi=None, optipatcher_tag=None,
                         upscalers=None, build="", game_name="", ensure_optipatcher=False, refresh_ini=False,
                         unity_bridge_asi=None, unity_bridge_ini=None, unity_bridge_tag=None):
    """Update an already-installed game's OptiScaler (and OptiPatcher when used) to the current local cache,
    preserving OptiScaler.ini user settings and backups while removing orphaned files from older OptiScaler builds.
    When ensure_optipatcher=True (e.g. compat.json newly marks the game), provisions OptiPatcher.asi as well.
    When refresh_ini=True (e.g. compat.json rules updated), re-applies game_values to OptiScaler.ini.
    Returns (changed: bool, freed_bytes: int)."""
    exe_dir = os.path.normpath(exe_dir)
    if not os.path.isdir(exe_dir) or os.path.islink(exe_dir):
        return False, 0
    manifest, issue = _inspect_manifest_state(exe_dir)
    if issue:
        raise InstallError(issue)
    if not manifest or not manifest.get("proxy"):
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
                if rel.lower() == "optiscaler.dll":
                    target_rel = proxy
                elif rel.lower() == "optiscaler.ini":
                    target_rel = "OptiScaler.ini"
                else:
                    target_rel = rel
                new_rels.add(_norm_rel(target_rel).lower())
                if target_rel == "OptiScaler.ini" and os.path.isfile(os.path.join(exe_dir, "OptiScaler.ini")):
                    continue  # Preserve existing OptiScaler.ini (re-applied below)
                new_plan.append((os.path.join(dirpath, f), target_rel))

        # Keep FSR 4 files, REFramework, OptiPatcher, UnityUpscalerBridge, OptiScaler.ini, and backed-up originals
        fsr4_rels = {_norm_rel(os.path.join(SUBFOLDER, os.path.basename(s))).lower() for s in (fsr4_files or [])}
        keep_rels = new_rels | fsr4_rels | {
            "optiscaler.ini", "dinput8.dll", _norm_rel(OPTIPATCHER_REL).lower(),
            _norm_rel(UNITY_BRIDGE_REL).lower(), _norm_rel(UNITY_BRIDGE_INI_REL).lower(),
        }
        backups_low = {_norm_rel(r).lower() for r in manifest.get("backups", [])}

        rb_root = os.path.join(meta, "sync-rollback")
        attempted_rb = []  # (rel, dst, rb_copy_or_None, was_new_created, had_backup_before, existed_before)
        try:
            for src, rel in new_plan:
                dst = os.path.join(exe_dir, rel)
                if not _is_safe_rel(rel) or not _inside_dir(exe_dir, dst):
                    raise InstallError(ds4_i18n.tr(
                        f"更新目标路径无效或含符号链接：{rel}，已中止更新。",
                        f"Update target path is invalid or a symlink: {rel}; aborted.",
                    ))
                rel_key = _norm_rel(rel).lower()
                was_created = any(_norm_rel(r).lower() == rel_key for r in manifest.get("created", []))
                had_bk_before = any(_norm_rel(r).lower() == rel_key for r in manifest.get("backups", []))
                existed_before = os.path.lexists(dst)
                rb_copy = None
                if was_created and os.path.isfile(dst) and not os.path.islink(dst):
                    rb_copy = os.path.join(rb_root, rel)
                    _copy_atomic(dst, rb_copy)
                # Append BEFORE _place() so even a mid-_place() failure after backup/save is rolled back or kept tracked
                attempted_rb.append((rel, dst, rb_copy, not was_created, had_bk_before, existed_before))
                _place(exe_dir, meta, manifest, src, rel)
        except (OSError, InstallError):
            for rel, dst, rb_copy, was_new, had_bk_before, existed_before in reversed(attempted_rb):
                rel_key = _norm_rel(rel).lower()
                if rb_copy and os.path.isfile(rb_copy):
                    try:
                        _copy_atomic(rb_copy, dst)
                    except OSError:
                        pass
                elif was_new:
                    in_bks = any(_norm_rel(r).lower() == rel_key for r in manifest.get("backups", []))
                    in_created = any(_norm_rel(r).lower() == rel_key for r in manifest.get("created", []))
                    bk_p = os.path.join(meta, "backup", rel)
                    if in_bks and not had_bk_before:
                        # Write-ahead rollback: restore dst, persist updated manifest with restored_backup marker,
                        # and ONLY remove bk_p after _save() succeeds. On double-fault ENOSPC, keep rel in
                        # manifest['backups'] & manifest['created'] so disk and manifest stay 100% consistent!
                        if os.path.isfile(bk_p) and not os.path.islink(bk_p):
                            try:
                                bk_sha = _sha256_regular_file(bk_p)
                                if not _same_regular_file(bk_p, dst):
                                    _copy_atomic(bk_p, dst)
                                next_manifest = dict(manifest)
                                next_manifest["backups"] = [r for r in manifest.get("backups", []) if _norm_rel(r).lower() != rel_key]
                                next_manifest["created"] = [r for r in manifest.get("created", []) if _norm_rel(r).lower() != rel_key]
                                _mark_backup_restored(next_manifest, rel, bk_sha)
                                _save(meta, next_manifest)
                                manifest.clear()
                                manifest.update(next_manifest)
                                try:
                                    os.remove(bk_p)
                                    _clear_backup_restored(manifest, rel)
                                    _save(meta, manifest)
                                except OSError:
                                    pass
                            except OSError:
                                # Rollback or save failed: keep backup + manifest['backups']/['created'] intact!
                                pass
                    elif not in_bks and in_created and not existed_before:
                        # ONLY remove dst if it did NOT pre-exist before _place() and was actually registered!
                        removed_ok = False
                        if os.path.lexists(dst):
                            try:
                                os.remove(dst)
                                removed_ok = True
                            except OSError:
                                removed_ok = False
                        else:
                            removed_ok = True
                        if removed_ok:
                            next_created = [r for r in manifest.get("created", []) if _norm_rel(r).lower() != rel_key]
                            if len(next_created) != len(manifest.get("created", [])):
                                next_manifest = dict(manifest)
                                next_manifest["created"] = next_created
                                try:
                                    _save(meta, next_manifest)
                                    manifest.clear()
                                    manifest.update(next_manifest)
                                except OSError:
                                    pass
            shutil.rmtree(rb_root, ignore_errors=True)
            raise
        shutil.rmtree(rb_root, ignore_errors=True)

        # Clean up orphaned files from older OptiScaler versions that no longer exist in the new build
        removed_rels = []
        for rel in list(manifest.get("created", [])):
            rl = _norm_rel(rel).lower()
            if rl in keep_rels or rl in backups_low:
                continue
            path = os.path.join(exe_dir, rel)
            if not _inside_dir(exe_dir, path):
                continue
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
    _write_bytes_atomic(path, ("\n".join(lines) + "\n").encode("utf-8"))


def _save(meta, manifest):
    os.makedirs(meta, exist_ok=True)
    _write_bytes_atomic(os.path.join(meta, "manifest.json"), json.dumps(manifest).encode("utf-8"))


def load_manifest(exe_dir):
    """Load and structurally validate .deckscale4/manifest.json (refuses corrupt structure or missing 'backups'
    when disk actually holds backup files or an unreadable backup directory)."""
    try:
        meta = os.path.join(exe_dir, META)
        mpath = os.path.join(meta, "manifest.json")
        if os.path.islink(meta) or os.path.islink(mpath):
            return None
        with open(mpath, encoding="utf-8") as f:
            m = json.load(f)
        if _validate_manifest_structure(m):
            return None
        if "backups" not in m:
            disk_bks, scan_errs = _scan_dir_tree(os.path.join(meta, "backup"))
            if scan_errs or disk_bks:
                return None
            m = dict(m)
            m["backups"] = []
        return m
    except (OSError, ValueError):
        return None


def _trusted_extra_hashes(exe_dir, manifest, extra_trusted=None):
    """Build {lowercase_basename: set_of_sha256} for verifying ownership of legacy string-only extra entries.
    ONLY trusts authoritative sources (official pinned ds4_assets.FSR4_FILES digests, install-time recorded
    manifest['fsr4_hashes'], or explicit caller-supplied trusted_hashes)—NEVER reads live mutable files from
    the game directory so user-upgraded DLL pairs are never misclassified as plugin-deployed files."""
    trusted = {}
    try:
        import ds4_assets
        for name, spec in ds4_assets.FSR4_FILES.items():
            sha = (spec or {}).get("sha256", "")
            if sha:
                trusted.setdefault(name.lower(), set()).add(sha.lower())
    except Exception:
        pass
    for rel, sha in ((manifest or {}).get("fsr4_hashes") or {}).items():
        if isinstance(rel, str) and isinstance(sha, str) and sha:
            base = os.path.basename(rel).lower()
            if base in (DX12_FSR4, VK_FSR4):
                trusted.setdefault(base, set()).add(sha.lower())
    if extra_trusted:
        for name, vals in extra_trusted.items():
            s = trusted.setdefault(name.lower(), set())
            if isinstance(vals, str):
                s.add(vals.lower())
            else:
                for v in vals:
                    if isinstance(v, str) and v:
                        s.add(v.lower())
    return trusted


def _extra_path_allowed(exe_dir, path, install_dir=None):
    """Validate that an extra AMD DLL path is a safe, non-symlink path within the game folder tree."""
    if not isinstance(path, str) or not path or "\x00" in path:
        return False
    parts = path.replace("\\", "/").split("/")
    if ".." in parts:
        return False
    norm_p = os.path.normpath(os.path.abspath(path))
    if os.path.islink(norm_p):
        return False
    base = os.path.basename(norm_p).lower()
    if base not in (DX12_FSR4, VK_FSR4):
        return False
    parent = os.path.dirname(norm_p)
    if os.path.basename(parent).lower() != SUBFOLDER.lower():
        return False
    if install_dir:
        return _inside_dir(install_dir, norm_p) or _inside_dir(os.path.realpath(install_dir), norm_p)
    # Without explicit install_dir (historical string entry or standalone call): ensure NO symlink exists anywhere
    # between the shared ancestor and norm_p, and require target_dir to be exe_dir, inside exe_dir, or an ancestor
    # of exe_dir within 3 levels (never an arbitrary sibling game directory under /tmp or steamapps/common!).
    target_dir = os.path.dirname(parent)
    try:
        exe_real = os.path.realpath(exe_dir)
        target_real = os.path.realpath(target_dir)
        parent_real = os.path.realpath(parent)
        norm_real = os.path.realpath(norm_p)
        common = os.path.commonpath([exe_real, parent_real])
    except ValueError:
        return False
    if common in (os.sep, os.path.splitdrive(common)[0] + os.sep, os.path.realpath(os.path.expanduser("~"))):
        return False
    # Reject symlinks at target_dir, parent (OptiScaler), norm_p, or any component strictly below common
    # (while still allowing legitimate SteamOS ancestor symlinks above common, e.g. ~/.steam/steam -> ~/.local/share/Steam).
    for check_p in (target_dir, parent, norm_p):
        if os.path.islink(check_p):
            return False
    cur = target_dir
    for _ in range(32):
        if os.path.realpath(cur) == common:
            break
        if os.path.islink(cur):
            return False
        nxt = os.path.dirname(cur)
        if nxt == cur:
            return False
        cur = nxt
    else:
        return False
    if not (norm_real.startswith(common + os.sep) and parent_real == os.path.dirname(norm_real)
            and target_real == os.path.dirname(parent_real)):
        return False
    if target_real == exe_real or target_real.startswith(exe_real + os.sep):
        return True
    if exe_real.startswith(target_real + os.sep):
        rel_up = os.path.relpath(exe_real, target_real)
        if len(rel_up.split(os.sep)) <= 3:
            return True
    return False


def _manifest_fsr4_hash(manifest, rel):
    """Return install-time SHA-256 recorded for rel in manifest['fsr4_hashes'] (case- & separator-insensitive), or ''."""
    target = _norm_rel(rel).lower()
    for k, v in ((manifest or {}).get("fsr4_hashes") or {}).items():
        if isinstance(k, str) and isinstance(v, str) and v and _norm_rel(k).lower() == target:
            return v.lower()
    return ""


def _check_fsr4_file_owned(path, label, expected_sha, exe_dir, manifest, trusted_hashes=None, trusted_cache=None):
    """Unified ownership verification for AMD FSR 4 DLLs (main exe_dir and extra folders).
    Returns (owned_or_absent: bool, error_message: str, trusted_cache). Never deletes symlinks, directories,
    unreadable files, or user-replaced/upgraded DLLs whose SHA-256 no longer matches the recorded/trusted digest."""
    if not os.path.lexists(path):
        return True, "", trusted_cache
    if os.path.isdir(path) or os.path.islink(path):
        return False, ds4_i18n.tr(
            f"{label}（目标不是常规文件，已保留）",
            f"{label} (target is not a regular file, preserved)",
        ), trusted_cache
    try:
        cur_sha = _sha256_regular_file(path).lower()
    except OSError as e:
        return False, f"{label} ({e.strerror or e})", trusted_cache
    if expected_sha:
        owned = cur_sha == expected_sha.lower()
    else:
        if trusted_cache is None:
            trusted_cache = _trusted_extra_hashes(exe_dir, manifest, trusted_hashes)
        owned = cur_sha in trusted_cache.get(os.path.basename(path).lower(), set())
    if not owned:
        return False, ds4_i18n.tr(
            f"{label}（文件内容已变化或无法确认归属，已保留避免误删）",
            f"{label} (file modified or ownership unverified, preserved to avoid data loss)",
        ), trusted_cache
    return True, "", trusted_cache


def _check_main_fsr4_files(exe_dir, bk_root, manifest, trusted_hashes=None):
    """Pre-flight ownership check for main-directory AMD FSR 4 DLLs (amdxcffx64.dll / amdvkffx64.dll) tracked in
    manifest['created']. Unifies protection with _cleanup_extra_files so manually upgraded/replaced AMD DLLs are
    preserved intact with setup metadata and an explicit user-facing error instead of being deleted or overwritten."""
    backups = manifest.get("backups", [])
    backups_by_key = {_norm_rel(b).lower(): b for b in backups}
    trusted = None
    errors = []
    for rel in manifest.get("created", []):
        if os.path.basename(rel).lower() not in (DX12_FSR4, VK_FSR4):
            continue
        path = os.path.join(exe_dir, rel)
        if not _inside_dir(exe_dir, path):
            raise InstallError(ds4_i18n.tr(
                f"安装记录路径无效或越界：{rel}，已中止卸载。",
                f"Created file path is invalid or escapes game folder: {rel}; aborted uninstall.",
            ))
        if not os.path.lexists(path):
            continue
        rel_key = _norm_rel(rel).lower()
        bk_rel = backups_by_key.get(rel_key)
        if bk_rel and _same_regular_file(os.path.join(bk_root, bk_rel), path):
            # Already restored to the exact pre-install backup during an earlier rollback/retry
            continue
        expected_sha = _manifest_fsr4_hash(manifest, rel)
        label = _norm_rel(rel)
        ok, err, trusted = _check_fsr4_file_owned(
            path, label, expected_sha, exe_dir, manifest,
            trusted_hashes=trusted_hashes, trusted_cache=trusted,
        )
        if not ok:
            errors.append(err)
    if errors:
        detail = "; ".join(errors)
        raise InstallError(ds4_i18n.tr(
            f"主目录中的 AMD 文件未能清理（{detail}）。安装记录和元数据已保留，请手动备份或移走后再重试卸载。",
            f"Could not clean AMD file(s) in game folder ({detail}). Kept setup record and metadata; back up or move the file(s) and retry uninstall.",
        ))


def _cleanup_extra_files(exe_dir, meta, manifest, install_dir=None, trusted_hashes=None):
    """Safely clean manifest['extra'] AMD DLL copies one by one with ownership verification, path containment,
    write-ahead progress persistence, and non-empty directory preservation. Raises InstallError on any failure
    or user-replacement conflict without deleting remaining records."""
    items = list(manifest.get("extra", []))
    if not items:
        return
    trusted = None
    remaining = []
    errors = []
    for idx, item in enumerate(items):
        if isinstance(item, dict):
            path = item.get("path", "")
            expected_sha = (item.get("sha256") or "").lower()
            bound_dir = item.get("install_dir") or install_dir
        else:
            path = item
            expected_sha = ""
            bound_dir = install_dir
        label = os.path.basename(path) or str(path)

        if not _extra_path_allowed(exe_dir, path, bound_dir):
            remaining.append(item)
            errors.append(ds4_i18n.tr(
                f"{label}（路径越界或含未验证符号链接，已保留）",
                f"{label} (path outside game folder or symlink, preserved)",
            ))
            continue

        if not os.path.lexists(path):
            # Already deleted by user: mark completed and persist progress
            new_extra = remaining + items[idx + 1:]
            manifest["extra"] = new_extra
            try:
                _save(meta, manifest)
            except OSError as e:
                raise _cleanup_error(e) from e
            try:
                os.rmdir(os.path.dirname(path))
            except OSError:
                pass
            continue

        ok, err, trusted = _check_fsr4_file_owned(
            path, label, expected_sha, exe_dir, manifest,
            trusted_hashes=trusted_hashes, trusted_cache=trusted,
        )
        if not ok:
            remaining.append(item)
            errors.append(err)
            continue

        try:
            os.remove(path)
        except OSError as e:
            remaining.append(item)
            errors.append(f"{label} ({e.strerror or e})")
            continue

        # Persist progress immediately after removing each file; if saving fails, old manifest still tracks it
        # and the next retry sees not os.path.lexists(path) and finishes idempotently.
        manifest["extra"] = remaining + items[idx + 1:]
        try:
            _save(meta, manifest)
        except OSError as e:
            raise _cleanup_error(e) from e

        # Remove ONLY the empty OptiScaler subfolder; never recursively delete other user files
        try:
            os.rmdir(os.path.dirname(path))
        except OSError:
            pass

    if remaining or errors:
        manifest["extra"] = remaining
        try:
            _save(meta, manifest)
        except OSError:
            pass
        detail = "; ".join(errors) if errors else ds4_i18n.tr("仍有未清理的额外文件", "extra files remain")
        raise InstallError(ds4_i18n.tr(
            f"额外部署的 AMD 文件未能全部清理（{detail}）。安装记录和元数据已保留，请处理后重试卸载。",
            f"Could not clean all extra AMD files ({detail}). Kept setup record and metadata so you can retry uninstall.",
        ))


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


def _same_regular_file(a, b):
    """True when both paths are regular non-symlink files with identical contents (zero extra disk space needed)."""
    if not (os.path.isfile(a) and not os.path.islink(a) and os.path.isfile(b) and not os.path.islink(b)):
        return False
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                ca = fa.read(65536)
                cb = fb.read(65536)
                if ca != cb:
                    return False
                if not ca:
                    return True
    except OSError:
        return False


def uninstall(exe_dir, manifest=None, install_dir=None, trusted_hashes=None):
    """Remove installed files and restore backups. A damaged/inconsistent record, unrecorded backup, or I/O
    failure aborts cleanup with the setup metadata and backups kept intact for diagnosis and retry."""
    exe_dir = os.path.normpath(exe_dir)
    checked, issue = _inspect_manifest_state(exe_dir, provided_manifest=manifest)
    if issue:
        raise InstallError(issue)
    if checked is None:
        raise InstallError(ds4_i18n.tr(
            "安装记录丢失或已损坏，已保留游戏文件与备份。请先打开「检查配置」确认后再试。",
            "The setup record is missing or damaged. Installed files and backups were left in place. Use Check setup before trying again.",
        ))
    manifest = checked
    meta = os.path.join(exe_dir, META)
    bk_root = os.path.join(meta, "backup")
    # Pre-flight ownership verification for main-directory AMD FSR 4 DLLs BEFORE touching extra/backups/other files
    _check_main_fsr4_files(exe_dir, bk_root, manifest, trusted_hashes=trusted_hashes)
    # Clean up extra AMD DLL copies (add_fsr4_copy) with ownership verification & per-file persistence FIRST
    _cleanup_extra_files(exe_dir, meta, manifest, install_dir=install_dir, trusted_hashes=trusted_hashes)
    # Remember directories to prune BEFORE popping restored/removed items from manifest['created']
    prune_dirs = set(manifest.get("prune_dirs", []))
    for r in manifest.get("created", []):
        parent = os.path.dirname(os.path.join(exe_dir, r))
        if parent.startswith(exe_dir + os.sep):
            prune_dirs.add(os.path.relpath(parent, exe_dir))
    if prune_dirs:
        manifest["prune_dirs"] = sorted(prune_dirs)
        try:
            _save(meta, manifest)
        except OSError as e:
            raise _cleanup_error(e) from e

    # Step 1: Restore every backed-up original atomically FIRST (overwriting our installed/partial file in place via
    # temp file + os.replace; if dst already holds the exact original bytes—e.g. ENOSPC rollback—skip redundant write!)
    # and synchronously remove it from BOTH backups AND created (case-insensitive normalized key!) before removing backup!
    for rel in list(manifest.get("backups", [])):
        src, dst = os.path.join(bk_root, rel), os.path.join(exe_dir, rel)
        if not _inside_dir(exe_dir, dst) or not _inside_dir(bk_root, src):
            raise InstallError(ds4_i18n.tr(
                f"备份路径无效或越界：{rel}，已中止卸载并保留全部文件。",
                f"Backup path is invalid or escapes game folder: {rel}; aborted uninstall.",
            ))
        try:
            bk_sha = _sha256_regular_file(src)
            if not _same_regular_file(src, dst):
                _copy_atomic(src, dst)
            if not os.path.isfile(dst):
                raise OSError(f"restored file missing: {rel}")
            rel_key = _norm_rel(rel).lower()
            manifest["backups"] = [r for r in manifest.get("backups", []) if _norm_rel(r).lower() != rel_key]
            manifest["created"] = [r for r in manifest.get("created", []) if _norm_rel(r).lower() != rel_key]
            _mark_backup_restored(manifest, rel, bk_sha)
            _save(meta, manifest)
            try:
                os.remove(src)
            except OSError:
                pass
        except OSError as e:
            raise _cleanup_error(e) from e

    # Step 2: Remove remaining plugin-created files (never touching already-restored user originals) & persist progress
    trusted_main = None
    for rel in list(manifest.get("created", [])):
        path = os.path.join(exe_dir, rel)
        if not _inside_dir(exe_dir, path):
            raise InstallError(ds4_i18n.tr(
                f"安装记录路径无效或越界：{rel}，已中止卸载。",
                f"Created file path is invalid or escapes game folder: {rel}; aborted uninstall.",
            ))
        if os.path.basename(rel).lower() in (DX12_FSR4, VK_FSR4) and os.path.lexists(path):
            expected_sha = _manifest_fsr4_hash(manifest, rel)
            ok, err, trusted_main = _check_fsr4_file_owned(
                path, _norm_rel(rel), expected_sha, exe_dir, manifest,
                trusted_hashes=trusted_hashes, trusted_cache=trusted_main,
            )
            if not ok:
                raise InstallError(ds4_i18n.tr(
                    f"主目录中的 AMD 文件未能清理（{err}）。安装记录和元数据已保留，请手动备份或移走后再重试卸载。",
                    f"Could not clean AMD file(s) in game folder ({err}). Kept setup record and metadata; back up or move the file(s) and retry uninstall.",
                ))
        try:
            if os.path.isfile(path) or os.path.islink(path):
                os.remove(path)
            rel_key = _norm_rel(rel).lower()
            manifest["created"] = [r for r in manifest.get("created", []) if _norm_rel(r).lower() != rel_key]
            _save(meta, manifest)
        except OSError as e:
            raise _cleanup_error(e) from e

    # Step 3: Clean up REFramework runtime config/log files ONLY AFTER extra files, backups, and dinput8.dll succeeded!
    if manifest.get("reframework"):
        keep_low = {n.lower() for n in manifest.get("reframework_preexisting", [])}
        for name in reframework_artifacts(exe_dir):
            if name.lower() in keep_low:
                continue
            path = os.path.join(exe_dir, name)
            try:
                if os.path.isdir(path) and not os.path.islink(path):
                    _prune_empty_dirs(path)
                else:
                    os.remove(path)
            except OSError as e:
                raise _cleanup_error(e) from e

    log_path = os.path.join(exe_dir, "OptiScaler.log")
    try:
        if os.path.isfile(log_path) or os.path.islink(log_path):
            os.remove(log_path)
    except OSError as e:
        raise _cleanup_error(e) from e

    if manifest.get("reshade_from"):  # ReShade gets its loader name back, now that OptiScaler's DLL is gone
        shared, own = os.path.join(exe_dir, RESHADE_DLL), os.path.join(exe_dir, manifest["reshade_from"])
        if not _inside_dir(exe_dir, own):
            raise InstallError(ds4_i18n.tr("ReShade 原路径无效，已中止。", "Invalid ReShade original path; aborted."))
        if os.path.islink(shared):
            raise InstallError(ds4_i18n.tr(
                f"{RESHADE_DLL} 为符号链接，已拒绝还原并保留恢复记录。",
                f"{RESHADE_DLL} is a symlink; refused to restore and kept recovery record.",
            ))
        if os.path.isfile(shared) and os.path.lexists(own):
            raise InstallError(ds4_i18n.tr(
                f"无法将 {RESHADE_DLL} 还原为 {manifest['reshade_from']}：目标文件已存在。请移走冲突文件后重试卸载。",
                f"Couldn't restore {RESHADE_DLL} to {manifest['reshade_from']}: target already exists. Move the conflicting file and retry.",
            ))
        try:
            if os.path.isfile(shared):
                os.replace(shared, own)
            manifest.pop("reshade_from", None)
            _save(meta, manifest)
        except OSError as e:
            raise _cleanup_error(e) from e

    # Final safety & consistency guard BEFORE removing .deckscale4/:
    # 1) Never remove metadata if any backup, created, extra, or reshade record remains.
    if manifest.get("backups") or manifest.get("created") or manifest.get("extra") or manifest.get("reshade_from"):
        raise InstallError(ds4_i18n.tr(
            "仍有未完成还原的文件记录，已保留元数据与备份目录，请重试卸载。",
            "Some file restorations remain incomplete; kept metadata and backups so you can retry uninstall.",
        ))

    # 2) Re-scan .deckscale4/backup/ on disk: allow cleanup ONLY of verified already-restored redundant copies!
    rem_bks, scan_errs = _scan_dir_tree(bk_root, "备份目录", "backup folder")
    if scan_errs:
        raise InstallError(ds4_i18n.tr(
            f"最终校验备份目录失败（{'; '.join(scan_errs)}），已保留元数据与备份目录。",
            f"Final backup directory verification failed ({'; '.join(scan_errs)}); preserved metadata and backups.",
        ))
    for key, disk_rel in sorted(rem_bks.items()):
        bk_p = os.path.join(bk_root, disk_rel)
        if _is_verified_restored_leftover(exe_dir, bk_root, disk_rel, manifest):
            try:
                os.remove(bk_p)
            except OSError as e:
                raise _cleanup_error(e) from e
        else:
            raise InstallError(ds4_i18n.tr(
                f"清理元数据前发现未确认归属的备份文件（{disk_rel}），已中止并保留备份目录。",
                f"Unverified backup file ({disk_rel}) found before metadata removal; aborted and kept backup folder.",
            ))

    # Empty folders the package created (the OptiScaler subfolder tree), deepest first
    dirs = sorted({os.path.join(exe_dir, rel_d) for rel_d in manifest.get("prune_dirs", [])},
                  key=lambda d: -d.count(os.sep))
    for d in dirs:
        while d.startswith(exe_dir + os.sep):
            try:
                os.rmdir(d)
            except OSError:
                break
            d = os.path.dirname(d)
    if os.path.lexists(meta):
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

_QUOTED = r"""(?:"(?:\\.|[^"\\])*"|'[^']*')"""
_CMD_SCAN_RE = re.compile(rf"""{_QUOTED}|(?<!\S)(%command%)(?!\S)""")
_OVERRIDES_SCAN_RE = re.compile(rf"""{_QUOTED}|(?:^|(?<=[\s;&|]))WINEDLLOVERRIDES=((?:{_QUOTED}|[^\s"'])*)""")
_UNQUOTED_SAFE_OVR = re.compile(r"^[A-Za-z0-9_.,=+-]+$")
_UNQUOTED_OVR_ENTRY_RE = re.compile(r"^[A-Za-z0-9_.,+-]+=[A-Za-z,]+$")
_NATIVE_MODE_RE = re.compile(r"^(?:n|native)(?:$|[\s,])", re.I)
LAUNCH_ARG_CHOICES = ("-dx12", "-force-d3d12", "-dx11")
_MUTEX_ARG_GROUP = frozenset(LAUNCH_ARG_CHOICES)


def _dll_stem(token):
    s = (token or "").strip().lower()
    return s[:-4] if s.endswith(".dll") else s


def _unquote_sh_value(raw):
    """POSIX /bin/sh unquoting for a single assignment RHS (double-quoted, single-quoted, or unquoted)."""
    out = []
    i, n = 0, len(raw)
    while i < n:
        ch = raw[i]
        if ch == '"':
            i += 1
            while i < n and raw[i] != '"':
                if raw[i] == "\\" and i + 1 < n and raw[i + 1] in ("\\", '"', "$", "`", "\n"):
                    out.append(raw[i + 1])
                    i += 2
                else:
                    out.append(raw[i])
                    i += 1
            if i < n:
                i += 1
        elif ch == "'":
            i += 1
            end_q = raw.find("'", i)
            if end_q < 0:
                out.append(raw[i:])
                break
            out.append(raw[i:end_q])
            i = end_q + 1
        elif ch == "\\" and i + 1 < n:
            out.append(raw[i + 1])
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _override_entries(value):
    return [e.strip() for e in _unquote_sh_value(value).split(";") if e.strip()]


def _format_overrides(entries):
    value = ";".join(entries)
    if not value or not _UNQUOTED_SAFE_OVR.match(value):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")
        return f'WINEDLLOVERRIDES="{escaped}"'
    return f"WINEDLLOVERRIDES={value}"


def override_word(proxy):
    return f"WINEDLLOVERRIDES={os.path.splitext(proxy)[0]}=n,b"


def _trim_override_raw(raw):
    """Trim any unquoted shell statement separator ';' (and trailing ';cmd' not shaped like a DLL=mode entry)
    from a matched WINEDLLOVERRIDES= raw value, while preserving ';' inside single/double quotes and repairing
    legacy unquoted multi-DLL overrides like WINEDLLOVERRIDES=dxgi=n,b;dinput8=n,b."""
    pos, n = 0, len(raw)
    while pos < n:
        ch = raw[pos]
        if ch == '"':
            pos += 1
            while pos < n:
                if raw[pos] == "\\" and pos + 1 < n:
                    pos += 2
                elif raw[pos] == '"':
                    pos += 1
                    break
                else:
                    pos += 1
        elif ch == "'":
            end_q = raw.find("'", pos + 1)
            pos = n if end_q < 0 else end_q + 1
        elif ch == "\\" and pos + 1 < n:
            pos += 2
        elif ch in ("&", "|"):
            return raw[:pos]
        elif ch == ";":
            rest = raw[pos + 1:]
            if not rest:
                return raw[:pos]
            next_seg = rest.split(";", 1)[0]
            if _UNQUOTED_OVR_ENTRY_RE.match(next_seg):
                pos += 1
            else:
                return raw[:pos]
        else:
            pos += 1
    return raw


def _last_stmt_sep_end(text):
    """Index right after the last top-level unquoted shell statement separator (;, &&, ||) in text, or 0."""
    i, n = 0, len(text)
    last_end = 0
    while i < n:
        ch = text[i]
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    i += 2
                elif text[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
        elif ch == "'":
            end_q = text.find("'", i + 1)
            i = n if end_q < 0 else end_q + 1
        elif ch == "\\" and i + 1 < n:
            i += 2
        elif ch == ";":
            i += 1
            last_end = i
        elif ch in ("&", "|") and i + 1 < n and text[i + 1] == ch:
            i += 2
            last_end = i
        else:
            i += 1
    return last_end


def _iter_override_spans(text):
    """Yield (start, end, raw_value) for top-level unquoted WINEDLLOVERRIDES=... tokens in text.
    Never matches inside single/double-quoted values, and never swallows a trailing shell ';' or ';cmd'."""
    out = []
    s = text or ""
    pos, n = 0, len(s)
    while pos < n:
        m = _OVERRIDES_SCAN_RE.search(s, pos)
        if not m:
            break
        raw = m.group(1)
        if raw is None:
            pos = m.end()
            continue
        start, end = m.start(), m.end()
        trimmed = _trim_override_raw(raw)
        if len(trimmed) != len(raw):
            end -= len(raw) - len(trimmed)
            raw = trimmed
        out.append((start, end, raw))
        pos = max(end, pos + 1)
    return out


def _override_scope(options):
    """Return (scope_text, prefix, has_cmd, suffix): WINEDLLOVERRIDES only applies before unquoted %command%."""
    prefix, has_cmd, suffix = _split_command(options)
    return (prefix if has_cmd else (options or "").strip()), prefix, has_cmd, suffix


def _effective_override_span(scope, has_cmd=True):
    """Return the effective (start, end, raw) WINEDLLOVERRIDES span in scope that actually reaches %command%
    (POSIX last-wins; ignores non-exported assignments scoped only to an earlier command before `;`/`&&`/`||`)."""
    spans = _iter_override_spans(scope)
    if not spans:
        return None
    if not has_cmd:
        return spans[-1]
    sep_end = _last_stmt_sep_end(scope)
    if sep_end == 0:
        return spans[-1]
    for start, end, raw in reversed(spans):
        if end >= sep_end:
            return (start, end, raw)
        # Span is inside an earlier statement: it reaches %command% ONLY if that statement uses `export`.
        stmt_start = _last_stmt_sep_end(scope[:start])
        stmt_head = scope[stmt_start:start]
        if re.match(r"^\s*export(?:\s|$)", stmt_head):
            return (start, end, raw)
    return None


def _effective_override_entries(options):
    """Entries of the effective (last) top-level WINEDLLOVERRIDES assignment before %command% (POSIX last-wins)."""
    scope, _p, has_cmd, _s = _override_scope(options)
    span = _effective_override_span(scope, has_cmd=has_cmd)
    if not span:
        return []
    return _override_entries(span[2])


def has_any_override(options, proxy):
    """True when proxy's DLL stem appears in the effective WINEDLLOVERRIDES entry (any load mode, case-insensitive,
    with or without .dll suffix, single or comma-shared, single/double quoted or unquoted)."""
    target = _dll_stem(proxy)
    if not target:
        return False
    for e in _effective_override_entries(options):
        dlls, sep, _mode = e.partition("=")
        if sep and any(_dll_stem(d) == target for d in dlls.split(",") if d.strip()):
            return True
    return False


def has_non_native_override(options, proxy):
    """True when proxy's DLL stem appears in the effective WINEDLLOVERRIDES entry ONLY with a non-native-first mode
    (e.g. dxgi=b,n or dxgi=b), independent of whether %command% is present yet."""
    target = _dll_stem(proxy)
    if not target:
        return False
    saw_any = False
    for e in _effective_override_entries(options):
        dlls, sep, mode = e.partition("=")
        if sep and any(_dll_stem(d) == target for d in dlls.split(",") if d.strip()):
            saw_any = True
            if _NATIVE_MODE_RE.match(mode.strip()):
                return False
    return saw_any


def has_override(options, proxy):
    """Whether launch options load this file name natively from the game's folder (effective WINEDLLOVERRIDES before
    %command% with <name>=n,b / n / native,builtin / native), alone or next to other overrides, quoted or not."""
    target = _dll_stem(proxy)
    if not target:
        return False
    scope, _p, has_cmd, _s = _override_scope(options)
    if not has_cmd:
        return False
    span = _effective_override_span(scope, has_cmd=True)
    if not span:
        return False
    for e in _override_entries(span[2]):
        dlls, sep, mode = e.partition("=")
        if sep and _NATIVE_MODE_RE.match(mode.strip()):
            if any(_dll_stem(d) == target for d in dlls.split(",") if d.strip()):
                return True
    return False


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
    """Steam launch options with OptiScaler's override added (merged in place into the effective top-level
    WINEDLLOVERRIDES before %command%, preserving spaces/quotes/shell separators and any pre-existing custom load mode
    for proxy, repairing unquoted multi-DLL overrides, inserting %command% when missing, and quoting safely)."""
    options = (options or "").strip()
    name = os.path.splitext(proxy)[0]
    target = _dll_stem(proxy)
    scope, prefix, has_cmd, suffix = _override_scope(options)
    span = _effective_override_span(scope, has_cmd=has_cmd)
    if span:
        start, end, raw = span
        entries = _override_entries(raw)
        already = any(
            sep and any(_dll_stem(d) == target for d in dlls.split(",") if d.strip())
            for e in entries
            for dlls, sep, _mode in (e.partition("="),)
        )
        if already:
            if has_cmd and ";" not in re.sub(_QUOTED, "", raw):
                return options
        else:
            entries.append(f"{name}=n,b")
        formatted = _format_overrides(entries)
        if has_cmd:
            new_scope = scope[:start] + formatted + scope[end:]
            return _rejoin_command(new_scope, True, suffix)
        # Missing %command% with pre-existing WINEDLLOVERRIDES=: insert %command% right after the assignment
        # so Steam actually exports WINEDLLOVERRIDES instead of passing it as a literal game CLI argument!
        pre_part = (scope[:start] + formatted).rstrip()
        post_part = scope[end:].lstrip()
        return f"{pre_part} %command% {post_part}".strip()
    if has_cmd:
        sep_end = _last_stmt_sep_end(prefix)
        if sep_end > 0:
            head = prefix[:sep_end].rstrip()
            tail = prefix[sep_end:].lstrip()
            new_prefix = " ".join(p for p in (head, override_word(proxy), tail) if p)
            return _rejoin_command(new_prefix, True, suffix)
        return f"{override_word(proxy)} {options}"
    return f"{override_word(proxy)} %command% {options}".strip()


def without_override(options, proxy, original=None):
    """Takes our override back out in place from the effective top-level WINEDLLOVERRIDES before %command%
    (preserving spaces, quotes, earlier independent WINEDLLOVERRIDES spans, unrelated empty WINEDLLOVERRIDES='',
    shell separators, and other launch arguments); any override the player's own options already had before install
    (in any mode or letter case, e.g. dinput8=n,b or dinput8=b,n or ReShade dxgi) stays untouched."""
    target = _dll_stem(proxy)
    if original and has_any_override(original, proxy):
        return options
    text = (options or "").strip()
    scope, prefix, has_cmd, suffix = _override_scope(text)
    span = _effective_override_span(scope, has_cmd=has_cmd)
    new_scope = scope
    if span:
        start, end, raw = span
        entries = _override_entries(raw)
        if entries:
            kept = []
            changed = False
            for e in entries:
                dlls, sep, mode = e.partition("=")
                if sep and mode.strip().lower() == "n,b":
                    dll_list = [d.strip() for d in dlls.split(",") if d.strip()]
                    rest = [d for d in dll_list if _dll_stem(d) != target]
                    if len(rest) != len(dll_list):
                        changed = True
                        if rest:
                            kept.append(",".join(rest) + sep + mode)
                    else:
                        kept.append(e)
                else:
                    kept.append(e)
            if changed:
                before, after = new_scope[:start], new_scope[end:]
                if kept:
                    new_scope = before + _format_overrides(kept) + after
                else:
                    # If removing the entire assignment leaves a dangling `export` statement (e.g.
                    # `export WINEDLLOVERRIDES="dxgi=n,b"; %command%`), remove `export` and its `;` ONLY when
                    # no other exported variables follow in the same statement!
                    m_exp = re.search(r"(?:^|(?<=[\s;&|]))export\s+$", before)
                    after_s = after.lstrip()
                    if m_exp and (not after_s or after_s.startswith((";", "&&", "||"))):
                        before_clean = before[:m_exp.start()]
                        if after_s.startswith(";"):
                            after_s = after_s[1:].lstrip()
                        elif after_s.startswith(("&&", "||")):
                            after_s = after_s[2:].lstrip()
                        new_scope = before_clean + after_s
                    else:
                        new_scope = before + after.lstrip()
    new_scope = new_scope.strip()
    result = _rejoin_command(new_scope, has_cmd, suffix) if has_cmd else new_scope
    result = result.strip()
    if original is not None:
        orig_s = (original or "").strip()
        if result in ("%command%", "") and orig_s in ("", "%command%"):
            return orig_s
        if orig_s and not _split_command(orig_s)[1]:
            pref, hc, suff = _split_command(result)
            if hc and not pref and suff:
                return suff
    return result


def _split_command(options):
    """Split Steam launch options at the first UNQUOTED %command% token, preserving everything before %command%
    (Mako, CheatDeck, LSFG, Gamescope, MangoHud, quoted paths & env vars) byte-for-byte."""
    text = (options or "").strip()
    for m in _CMD_SCAN_RE.finditer(text):
        if m.group(1) is not None:
            return text[:m.start()].rstrip(), True, text[m.end():].lstrip()
    return "", False, text


def _arg_re(argument):
    """Match an unquoted standalone game argument token while skipping quoted strings."""
    return re.compile(rf"""{_QUOTED}|(?<!\S)({re.escape(argument)})(?!\S)""", re.I)


def has_argument(options, argument):
    """Whether argument appears as a standalone unquoted game argument (strictly after %command% when present)."""
    if not argument:
        return False
    _, _, suffix = _split_command(options)
    return any(m.group(1) is not None for m in _arg_re(argument).finditer(suffix))


def _remove_arg_in_suffix(suffix, argument):
    """Remove standalone unquoted occurrences of argument from the game-args suffix, keeping quoted spaces intact."""
    result = suffix
    for m in reversed(list(_arg_re(argument).finditer(result))):
        if m.group(1) is None:
            continue
        before = result[:m.start()].rstrip()
        after = result[m.end():].lstrip()
        result = f"{before} {after}".strip() if before and after else (before or after)
    return result.strip()


def _rejoin_command(prefix, has_cmd, suffix, original=None):
    if has_cmd:
        if not prefix and not suffix:
            if original is not None and (original or "").strip() in ("", "%command%"):
                return original
            return ""
        return " ".join(part for part in (prefix, "%command%", suffix) if part)
    return suffix


def with_argument_diff(options, argument, replace_conflicts=True):
    """Safely append a game argument after %command% (or to raw args when %command% is absent) without ever touching
    or re-tokenizing the prefix before %command% (preserving Mako, CheatDeck, LSFG & quoted paths byte-for-byte).
    Returns (new_options, removed_tokens) where removed_tokens lists exact original mutex args stripped."""
    argument = (argument or "").strip()
    if not argument:
        return (options or "").strip(), []
    prefix, has_cmd, suffix = _split_command(options)
    removed = []
    if replace_conflicts and argument.lower() in _MUTEX_ARG_GROUP:
        # Collect exact original tokens in appearance order before stripping them
        found = []
        for other in _MUTEX_ARG_GROUP:
            if other != argument.lower():
                for m in _arg_re(other).finditer(suffix):
                    if m.group(1) is not None:
                        found.append((m.start(), m.group(1)))
        for _pos, tok in sorted(found, key=lambda x: x[0]):
            if tok.lower() not in [r.lower() for r in removed]:
                removed.append(tok)
        for other in _MUTEX_ARG_GROUP:
            if other != argument.lower():
                suffix = _remove_arg_in_suffix(suffix, other)
    if not any(m.group(1) is not None for m in _arg_re(argument).finditer(suffix)):
        suffix = f"{suffix} {argument}".strip() if suffix else argument
    return _rejoin_command(prefix, has_cmd, suffix), removed


def with_argument(options, argument, replace_conflicts=True):
    """Safely append a game argument after %command% (or to raw args when %command% is absent) without ever touching
    or re-tokenizing the prefix before %command% (preserving Mako, CheatDeck, LSFG & quoted paths byte-for-byte)."""
    return with_argument_diff(options, argument, replace_conflicts=replace_conflicts)[0]


def without_argument(options, argument, original=None):
    """Take out an argument added by the plugin strictly from after %command%, preserving one the player already had
    and leaving everything before %command% (Mako, CheatDeck, LSFG, quoted paths) byte-for-byte untouched."""
    if not argument or (original and has_argument(original, argument)):
        return options
    prefix, has_cmd, suffix = _split_command(options)
    suffix = _remove_arg_in_suffix(suffix, argument)
    return _rejoin_command(prefix, has_cmd, suffix, original=original)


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
            if not self.active_handles:
                self.untracked_active = False
                if self.ever_started:
                    self.paused = True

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


def add_fsr4_copy(exe_dir, target_dir, fsr4_files, install_dir=None):
    """AMD's FSR 4 files in target_dir's OptiScaler subfolder too, for a game where OptiScaler looks there.
    Records path + installed SHA-256 (+ optional install_dir boundary) in manifest['extra'] per file via write-ahead
    commit so uninstall verifies ownership and never silently loses cleanup records. A file already there that isn't
    ours is left alone. True when anything was added."""
    manifest, issue = _inspect_manifest_state(exe_dir)
    if issue or not manifest:
        return False
    if not target_dir or os.path.islink(target_dir):
        return False
    if install_dir and not _inside_dir(install_dir, os.path.join(target_dir, SUBFOLDER)):
        return False
    meta = os.path.join(exe_dir, META)
    extra = list(manifest.get("extra", []))
    added = False
    for src in fsr4_files:
        base = os.path.basename(src)
        dst = os.path.abspath(os.path.join(target_dir, SUBFOLDER, base))
        if os.path.lexists(dst):
            continue
        if not _extra_path_allowed(exe_dir, dst, install_dir):
            continue
        sha = _sha256_regular_file(src)
        rec = {"path": dst, "sha256": sha, "name": base}
        if install_dir:
            rec["install_dir"] = os.path.abspath(install_dir)
        # Write-ahead record so a mid-copy crash never orphans a deployed DLL
        extra.append(rec)
        manifest["extra"] = extra
        _save(meta, manifest)
        try:
            _copy_atomic(src, dst)
        except OSError:
            extra.pop()
            manifest["extra"] = extra
            try:
                _save(meta, manifest)
            except OSError:
                pass
            raise
        added = True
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
    started = (
        any("Created driver upscaler context" in line and not _RE_DRIVER_ERR.search(line)
            for line in log.splitlines())
        or re.search(r"Render Resolution:\s*\d+x\d+,\s*Display Resolution", log) is not None
    )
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
