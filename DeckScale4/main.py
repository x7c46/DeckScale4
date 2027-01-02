# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Rayekkk
# Copyright (c) 2026 Steam Machine Life (changes)
# Copyright (c) 2026 x7c46 (DeckScale 4 changes)

"""DeckScale 4: AMD FSR 4.1.2 Lite for SteamOS / Steam Deck games via OptiScaler (Windows/Proton)
and fsr4up-vk (native Linux Vulkan recompilation games).

Launch options are applied by the frontend through SteamClient; this backend computes them so they come off exactly.
Every RPC answers {ok, error?, state?} (DeckyKit D2, dk_rpc).
"""

import asyncio
import collections
import json
import os
import sys
import threading
import time

import decky

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
if PLUGIN_DIR not in sys.path:
    sys.path.insert(0, PLUGIN_DIR)

import dk_fs  # noqa: E402
import dk_net  # noqa: E402
import dk_rpc  # noqa: E402
import dk_update  # noqa: E402
import ds4_games  # noqa: E402  (Steam library and shortcut parsing)
import ds4_assets  # noqa: E402
import ds4_compat  # noqa: E402
import ds4_i18n  # noqa: E402
import ds4_native_vk  # noqa: E402  (native Linux Vulkan FSR 4.1.2 via fsr4up-vk)
import ds4_opti  # noqa: E402
import ds4_watch  # noqa: E402  (catches Steam's interface freezing)

REPOSITORY = "x7c46/DeckScale4"
PLUGIN_NAME = "DeckScale 4"
ASSET_PREFIX = "DeckScale4"
SEVENZIP = os.path.join(PLUGIN_DIR, "bin", "7zz")
REFRAMEWORK_ARCHIVE = os.path.join(PLUGIN_DIR, "assets", "REFramework.zip")
NATIVE_VK_SO = os.path.join(PLUGIN_DIR, "assets", ds4_native_vk.SO_NAME)
try:
    with open(os.path.join(PLUGIN_DIR, "plugin.json"), encoding="utf-8") as _f:
        _PLUGIN_META = json.load(_f)
    VERSION = _PLUGIN_META.get("version", "0.0.0")
    _MANIFEST_VARIANT = _PLUGIN_META.get("variant", "")
except (OSError, ValueError, KeyError):
    VERSION = "0.0.0"
    _MANIFEST_VARIANT = ""
# session_toast: notification once Lite runs; watermark: AMD FSR 4 watermark; overlay: OptiScaler FPS/resolution HUD;
# freeze_catcher: opt-in CDP watchdog (off by default); language: "auto" (follow system), "zh", or "en".
DEFAULT_SETTINGS = {"session_toast": True, "watermark": False, "overlay": False, "overlay_size": "large",
                    "overlay_pos": "topleft", "freeze_catcher": False, "language": "auto", "experimental": False}
NOT_INI = ("session_toast", "freeze_catcher", "language", "experimental")  # settings that don't go into OptiScaler.ini
QUICK_EXIT = 90  # a session this short, with OptiScaler loaded and no Lite, counts as the game closing at launch
QUICK_EXITS_OFF = 2  # that many in a row and FSR 4.1 Lite is turned off for the game
LOG_LOOK_EVERY = 30  # a running game's OptiScaler.log checked for its size (ds4_opti.trim_log)
FREEZE_LOOK_EVERY = 15  # how often Steam's interface is asked whether it still answers (ds4_watch.ping)
FREEZE_WAIT = 10  # seconds without an answer that count as a freeze
REPAIR_LOOK_EVERY = 1800  # how often idle games are checked locally for missing files after a Steam game update (30 min; session_started also checks on launch)
OVERLAY_SIZE_CHOICES = ("small", "medium", "large", "max")
_LEGACY_OVERLAY_SIZE = {"xlarge": "large", "huge": "max"}
CHOICES = {
    "overlay_size": OVERLAY_SIZE_CHOICES,
    "overlay_pos": tuple(ds4_opti.OVERLAY_POSITIONS),
    "language": ds4_i18n.VALID_SETTINGS,
}
_ready = asyncio.Event()
rpc = dk_rpc.boundary(decky.logger, _ready)


def _detect_variant():
    if _MANIFEST_VARIANT in ("full", "lite"):
        return _MANIFEST_VARIANT
    return "full" if ds4_native_vk.source_ready(NATIVE_VK_SO) else "lite"


def _tr(zh, en):
    return ds4_i18n.tr(zh, en)


def _data_dir():
    return getattr(decky, "DECKY_PLUGIN_RUNTIME_DIR", decky.DECKY_PLUGIN_SETTINGS_DIR)


def _home():
    return getattr(decky, "DECKY_USER_HOME", os.path.expanduser("~"))


def _steam_root():
    return os.path.join(_home(), ".local", "share", "Steam")


def _read(path, default):
    try:
        return dk_fs.read_json(path, default, validate=dk_fs.require_object)
    except OSError as e:
        decky.logger.warning(f"{os.path.basename(path)} could not be read ({dk_fs.shown(e)})")
        return default


GTA_STORY_APPID = 3240220
GTA_STORY_ARG = "-nobattleye"
GTA_STORY_TIP = "仅限故事模式。插件会自动添加 Rockstar 的 -nobattleye 启动参数以加载 OptiScaler（Steam Deck 无法游玩 GTA 在线模式）。"
GTA_STORY_TIP_EN = "Story Mode only. Adds Rockstar's -nobattleye launch option so OptiScaler can load (GTA Online is unavailable on SteamOS)."


def _gta_story_tip():
    return _tr(GTA_STORY_TIP, GTA_STORY_TIP_EN)


def _gta_story(appid, game):
    """The Steam id identifies GTA V Enhanced even when the initial exe guess is its launcher."""
    return bool(game and appid == GTA_STORY_APPID and game.get("anticheat", "") in ("", "BattlEye"))


def _game_block_reason(appid, game):
    """Return a localized block reason if any of the 4 Windows/Proton safety gates forbids installing OptiScaler."""
    if not game or game.get("mode") == "native_vk":
        return ""
    if game.get("anticheat") and not _gta_story(appid, game):
        return ds4_opti.blocked_message(game["anticheat"])
    not_work = ds4_opti.not_working(game.get("exe_name", ""))
    if not_work:
        return not_work
    if game.get("bits32"):
        return ds4_opti.bits32_text()
    if game.get("manual_optiscaler"):
        return _tr(
            "此游戏目录中已存在其他来源安装的 OptiScaler，请先将其移除。",
            "Another OptiScaler installation exists in this game folder; move it out first.",
        )
    return ""


def _pending_uninstall_err():
    return _tr(
        "当前游戏正等待完成卸载清理，请先在首页完成清理或重试卸载。",
        "This game is awaiting uninstall completion. Finish cleanup or retry Uninstall first.",
    )


def _is_native_entry(entry):
    return bool(entry and entry.get("mode") == "native_vk")


def _is_active_native(entry):
    return bool(_is_native_entry(entry) and not entry.get("pending_uninstall"))


def _is_opti_entry(entry):
    return bool(entry and entry.get("proxy") and entry.get("mode") != "native_vk")


def _is_active_opti(entry):
    return bool(_is_opti_entry(entry) and not entry.get("pending_uninstall"))


def _recommended_launch_arg(game, cmeta=None, bridge=None):
    """Return (arg, required) for SteamOS launch options recommended by compat.json or Luma coexistence."""
    if not game or game.get("mode") == "native_vk":
        return "", False
    cmeta = cmeta if cmeta is not None else ds4_opti.compat_meta(game.get("name", ""), game.get("exe_name", ""))
    dx12 = cmeta.get("dx12", "")
    if dx12 == "linux_required":
        return "-dx12", True
    if dx12 in ("-dx12", "-force-d3d12"):
        return dx12, False
    bridge = bridge if bridge is not None else ds4_opti.compat_bridge(game.get("name", ""), game.get("exe_name", ""))
    bkind = bridge.get("kind", "")
    binfo = bridge.get("info", {}) if bkind else {}
    if game.get("hdr") == "luma" or (bkind in ("luma_ue", "mod") and binfo.get("dx11")):
        return "-dx11", bool(binfo.get("dx11"))
    return "", False


def _with_overrides(options, manifest, story_mode=False, extra_args=()):
    """Steam launch options with OptiScaler's loader name, REFramework when used, GTA's Story Mode switch,
    and any plugin-tracked graphics flags (applied strictly after %command%)."""
    options = ds4_opti.with_override(options, manifest["proxy"])
    options = ds4_opti.with_override(options, "dinput8.dll") if manifest.get("reframework") else options
    if story_mode:
        options = ds4_opti.with_argument(options, GTA_STORY_ARG, replace_conflicts=False)
    for arg in extra_args or ():
        options = ds4_opti.with_argument(options, arg, replace_conflicts=True)
    return options


def _compute_added_overrides(original, manifest, existing=None):
    """Record ONLY the DLL overrides actually added by DeckScale 4 (never marking overrides that already existed
    in the player's launch_original, such as user's own dinput8=n,b or ReShade dxgi)."""
    added = {x.lower(): x for x in (existing or []) if isinstance(x, str) and x}
    for dll in filter(None, [manifest.get("proxy"), "dinput8.dll" if manifest.get("reframework") else ""]):
        if original and ds4_opti.has_any_override(original, dll):
            added.pop(dll.lower(), None)
        else:
            added[dll.lower()] = dll
    return sorted(added.values(), key=str.lower)


def _can_remove_override(entry, dll_name, *, is_dinput8=False):
    """True only when DeckScale 4 can verify it added dll_name rather than the player's own pre-existing config."""
    if not dll_name:
        return False
    orig = entry.get("launch_original")
    if orig and ds4_opti.has_any_override(orig, dll_name):
        return False
    added_ov = entry.get("added_overrides")
    if isinstance(added_ov, list):
        return dll_name.lower() in {x.lower() for x in added_ov if isinstance(x, str)}
    # Historical record without added_overrides: if launch_original is missing (None), never guess and delete dinput8!
    if is_dinput8 and orig is None:
        return False
    return True


def _restore_opti_launch_options(entry, current_options):
    """Remove ONLY plugin-added WINEDLLOVERRIDES and game arguments from current_options, preserving user's
    original overrides (including dinput8=n,b, custom load modes, comma-shared entries), wrappers (Mako/CheatDeck/
    LSFG/Gamescope/MangoHud), and any later user additions (-windowed, etc.)."""
    restored = current_options or ""
    orig = entry.get("launch_original")
    if entry.get("reframework") and _can_remove_override(entry, "dinput8.dll", is_dinput8=True):
        restored = ds4_opti.without_override(restored, "dinput8.dll", orig)
    active_proxy = entry.get("proxy") or ""
    keep_proxy = bool(entry.get("reshade_kept_override"))
    protected_proxy = (entry.get("reshade_proxy") or active_proxy).lower() if keep_proxy else ""
    proxies = []
    if active_proxy and active_proxy.lower() != protected_proxy:
        proxies.append(active_proxy)
    for pxy in entry.get("tried", []):
        if not pxy:
            continue
        if protected_proxy and pxy.lower() == protected_proxy:
            continue
        if pxy.lower() not in {p.lower() for p in proxies}:
            proxies.append(pxy)
    for pxy in proxies:
        if _can_remove_override(entry, pxy, is_dinput8=False):
            restored = ds4_opti.without_override(restored, pxy, orig)
    if entry.get("story_mode"):
        restored = ds4_opti.without_argument(restored, GTA_STORY_ARG, orig)
    for arg in entry.get("added_args", []):
        restored = ds4_opti.without_argument(restored, arg, orig)
    for orig_tok in entry.get("replaced_args", []):
        if not any(ds4_opti.has_argument(restored, m) for m in ds4_opti._MUTEX_ARG_GROUP):
            restored = ds4_opti.with_argument(restored, orig_tok, replace_conflicts=False)
    return restored


def _non_native_proxies(options):
    """Proxy DLL names whose user launch options explicitly specify a non-native-first override (e.g. dxgi=b,n)."""
    return {p for p in ds4_opti.PROXY_NAMES if ds4_opti.has_non_native_override(options, p)}


def _apply_active_opti_launch_sync(entry, current_options, game=None):
    """Apply an active OptiScaler entry's proxy, REFramework, story_mode, and added_args onto freshly read Steam
    launch options, stripping stale tried proxies we added while preserving user overrides/wrappers/later edits."""
    orig = entry.get("launch_original")
    active_proxy = entry["proxy"]
    computed = current_options or ""
    for old_pxy in entry.get("tried", []):
        if old_pxy.lower() != active_proxy.lower() and _can_remove_override(entry, old_pxy, is_dinput8=False):
            computed = ds4_opti.without_override(computed, old_pxy, orig)
    computed = ds4_opti.with_override(computed, active_proxy)
    if entry.get("reframework"):
        computed = ds4_opti.with_override(computed, "dinput8.dll")
    if entry.get("story_mode"):
        computed = ds4_opti.with_argument(computed, GTA_STORY_ARG, replace_conflicts=False)
    rec_arg, rec_req = _recommended_launch_arg(game) if game else ("", False)
    replaced_low = {r.lower() for r in entry.get("replaced_args", []) if isinstance(r, str)}
    for arg in entry.get("added_args", []):
        if arg.lower() in ds4_opti._MUTEX_ARG_GROUP:
            if ds4_opti.has_argument(computed, arg):
                continue
            present_mutex = [m for m in ds4_opti._MUTEX_ARG_GROUP if ds4_opti.has_argument(computed, m)]
            if present_mutex:
                # Replace mutex flag ONLY when this arg is SteamOS-required (e.g. Palworld -dx12) or every present
                # flag is the original one we replaced (still sitting in Steam after an unconfirmed enable).
                if (rec_req and arg.lower() == rec_arg) or all(m.lower() in replaced_low for m in present_mutex):
                    computed = ds4_opti.with_argument(computed, arg, replace_conflicts=True)
                continue
        computed = ds4_opti.with_argument(computed, arg, replace_conflicts=False)
    return computed


def scan_library(steam_root, exes=None, linux=None):
    """Every Steam game and non-Steam shortcut with a game exe. Games without upscaler files stay in the scan, like
    in the widget (many build FSR 2 or 3 in, which OptiScaler can search for); the panel offers them only while they
    run, not in the library list. exes: str(appid) -> the exe the game was seen running (relative to its folder),
    used instead of the folder guess. linux: a list that gets the app id of every Steam game installed as its native
    Linux version (no Windows exe), so the card can say to force Proton instead of "Not found"."""
    games = []
    listed = ds4_games.library_apps(steam_root)
    found = {}  # appid -> (Steam lists it in this library, the game's index in games)
    for lib in ds4_games.libraries(steam_root):
        apps = os.path.join(lib, "steamapps")
        try:
            names = [n for n in os.listdir(apps) if n.startswith("appmanifest_") and n.endswith(".acf")]
        except OSError:
            continue
        for name in names:
            try:
                with open(os.path.join(apps, name), encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            appid, title, installdir = (ds4_games._values(text, k) for k in ("appid", "name", "installdir"))
            if not (appid and installdir) or not appid[0].isdigit():
                continue
            if installdir[0] in ("", ".", "..") or "/" in installdir[0] or "\\" in installdir[0]:
                continue
            root = os.path.join(apps, "common", installdir[0])
            if os.path.isdir(root):
                seen = (exes or {}).get(appid[0])
                exe = os.path.join(root, *seen.split("/")) if seen else None
                exe = exe if exe and os.path.isfile(exe) else None
                entry = (int(appid[0]), title[0] if title else installdir[0], root, exe, False)
                here = appid[0] in listed.get(os.path.realpath(lib), ())
                # The same game in two libraries (moved to an SD card, the old copy left behind): the one Steam lists
                # in libraryfolders.vdf is where it runs from (Stellar Blade, issue 4). Else the first, as before.
                if appid[0] in found:
                    was_listed, i = found[appid[0]]
                    if here and not was_listed:
                        games[i] = entry
                        found[appid[0]] = (True, i)
                    continue
                found[appid[0]] = (here, len(games))
                games.append(entry)
    for appid, name, exe in ds4_games.shortcuts(steam_root):
        root = os.path.dirname(exe)
        if os.path.isdir(root):
            seen = (exes or {}).get(str(appid))
            picked = os.path.join(root, *seen.split("/")) if seen else None
            picked = picked if picked and os.path.isfile(picked) else exe
            games.append((appid, name, root, picked, True, exe))
    out = []
    seen_ids = set()
    for row in games:
        if len(row) == 6:
            appid, name, root, exe, nonsteam, launch_exe = row
        else:
            appid, name, root, exe, nonsteam = row
            launch_exe = exe
        if appid in seen_ids:
            continue
        info = ds4_opti.analyze(root, exe)
        if not info:
            if linux is not None and not nonsteam and ds4_opti.linux_build(root):
                linux.append(appid)
            continue
        seen_ids.add(appid)
        out.append({"appid": appid, "name": name, "install_dir": root, "nonsteam": nonsteam, **info,
                    **({"launch_exe": launch_exe} if nonsteam else {})})
    for appid, name, exe, startdir, launchopts in ds4_games.native_shortcuts(steam_root):
        if appid in seen_ids:
            continue
        info = ds4_native_vk.analyze(exe, name, startdir, launchopts)
        if not info:
            continue
        seen_ids.add(appid)
        out.append({"appid": appid, "name": name, "install_dir": info["exe_dir"], "nonsteam": True,
                    "launch_exe": exe, **info})
    out.sort(key=lambda g: g["name"].lower())
    return out


class Plugin:
    async def _main(self):
        try:
            settings_dir = decky.DECKY_PLUGIN_SETTINGS_DIR
            self.settings_path = os.path.join(settings_dir, "settings.json")
            self.registry_path = os.path.join(settings_dir, "games.json")
            # exe name (lower case) -> the loader name OptiScaler last loaded under in that game (the widget's
            # LoaderMemory), so setting a game up again starts with the name that worked
            self.loaders_path = os.path.join(settings_dir, "loaders.json")
            # str(appid) -> the exe the game was seen running, relative to its folder (the widget installs next to
            # the running game's exe; folder layouts like Phantom Blade Zero's platform/steam/PBZ.exe fool a guess)
            self.exes_path = os.path.join(settings_dir, "exes.json")
            # str(appid) -> the sharpness the player set for that game (0 to 1). Kept apart from the registry, whose
            # entries are rebuilt at every install, so a game keeps its sharpness through a reinstall.
            self.sharpness_path = os.path.join(settings_dir, "sharpness.json")
            # str(appid) -> bool for per-game FSR 4 Non-Linear Color Space anti-flicker toggle.
            self.nonlinear_path = os.path.join(settings_dir, "nonlinear.json")
            # str(appid) -> {"enabled": bool, "force_taa": bool} for per-game UnityUpscalerBridge opt-in preferences.
            self.unity_path = os.path.join(settings_dir, "unity_bridge.json")
            # str(appid) -> [{"path": Engine.ini, "backup": backup_path}] for UE DX11 shimmer fix.
            self.ue_dx11_path = os.path.join(settings_dir, "ue_dx11.json")
            # str(appid) -> bool for per-game OptiScaler in-game OverlayMenu toggle.
            self.overlay_menu_path = os.path.join(settings_dir, "overlay_menu.json")
            self.exes, self._watchers = {}, {}
            self.launchers = {}  # str(appid) -> exes OptiScaler showed never draw, never picked again
            self.seen = {}  # appid -> the game's processes the last watch saw, for the support report
            # Steam's app id for a running game -> the non-Steam shortcut it really is. A shortcut to a game that
            # names its own Steam app (steam_appid.txt, like God of War's 1593500) runs under that id, not the
            # shortcut's, so the shortcut is found by its exe running instead.
            self.aliases = {}
            self.programs = {}  # appid -> every Windows program running at the last watch, for the support report
            # the last things the plugin did with Steam (games set up, sessions, restarts, launch options), with the
            # time, for a freeze report: what ran just before Steam's interface stopped answering
            self.events = collections.deque(maxlen=40)
            self.freeze_path = os.path.join(settings_dir, "freeze.json")
            self.settings = dict(DEFAULT_SETTINGS)
            self.registry = {}  # str(appid) -> {exe_dir, proxy, tried, launch_original, launch_applied, installed_at}
            self.loaders = {}
            self.sharpness = {}
            self.nonlinear = {}
            self.unity_prefs = {}
            self.ue_dx11_fixes = {}
            self.overlay_menu = {}
            self.games, self.scanned, self._scan_task = [], False, None
            self.linux = []  # app ids of games installed as their Linux version (scan_library)
            self.download = {"state": "idle", "done": 0, "total": ds4_assets.TOTAL, "error": ""}
            self.assets_ok = False
            self.lock = asyncio.Lock()
            self._cancel = False
            self._dl_cancel = threading.Event()
            self._update_cancel = threading.Event()
            self.sessions = {}
            self.native_offsets = {}  # appid -> byte offset in FSR4UP_LOG when the current session started
            self._elsewhere_cache = {}  # (install_dir, exe_dir) -> bool, cleared on scan_games
            self._client_locale = ""
            self._updating_components = False
            self._session_event = asyncio.Event()
            self.variant = _detect_variant()
            is_full = self.variant == "full"
            self.updates = dk_update.Updates(
                repo=REPOSITORY,
                folder="DeckScale4",
                asset_prefix=ASSET_PREFIX,
                variant=self.variant,
                plugin_name=PLUGIN_NAME,
                package_name="deckscale4",
                current=VERSION,
                home=_home(),
                required=(*dk_update.REQUIRED, "bin/7zz", *((f"assets/{ds4_native_vk.SO_NAME}",) if is_full else ())),
                forbidden_paths=() if is_full else (f"assets/{ds4_native_vk.SO_NAME}",),
                max_download=96 << 20 if is_full else 32 << 20,
                max_expanded=192 << 20 if is_full else 64 << 20,
                max_members=512,
                flags=[],
                logger=decky.logger,
            )
            os.makedirs(_data_dir(), exist_ok=True)
            ds4_opti.set_compat_path(
                ds4_compat.pick_best_compat_path(ds4_opti.BUNDLED_COMPAT_PATH, _data_dir())
            )
            saved = await asyncio.to_thread(_read, self.settings_path, {})
            if isinstance(saved.get("overlay_size"), str) and saved["overlay_size"] in _LEGACY_OVERLAY_SIZE:
                saved["overlay_size"] = _LEGACY_OVERLAY_SIZE[saved["overlay_size"]]
            self.settings = {k: saved[k] if (isinstance(saved.get(k), bool) and isinstance(v, bool)) or
                             saved.get(k) in CHOICES.get(k, ()) else v for k, v in DEFAULT_SETTINGS.items()}
            self._apply_lang()
            reg = await asyncio.to_thread(_read, self.registry_path, {})
            self.registry = {k: v for k, v in reg.items() if isinstance(v, dict) and isinstance(v.get("exe_dir"), str)}
            if any(e.get("reframework") for e in self.registry.values()):
                try:
                    bundled = await asyncio.to_thread(ds4_assets.bootstrap_reframework, _data_dir(),
                                                      REFRAMEWORK_ARCHIVE)
                    if bundled == ds4_assets.REFRAMEWORK["tag"]:
                        decky.logger.info(f"REFramework ready offline: {bundled}")
                except (OSError, RuntimeError) as e:
                    decky.logger.warning(f"bundled REFramework: {e}")
            loaders = await asyncio.to_thread(_read, self.loaders_path, {})
            self.loaders = {k: v for k, v in loaders.items() if v in ds4_opti.PROXY_NAMES}
            sharp = await asyncio.to_thread(_read, self.sharpness_path, {})
            self.sharpness = {k: ds4_opti.clean_sharpness(v) for k, v in sharp.items()
                              if k.isdigit() and ds4_opti.clean_sharpness(v) is not None}
            nl_saved = await asyncio.to_thread(_read, self.nonlinear_path, {})
            self.nonlinear = {k: bool(v) for k, v in nl_saved.items() if k.isdigit() and isinstance(v, bool)}
            ub_saved = await asyncio.to_thread(_read, self.unity_path, {})
            self.unity_prefs = {
                k: {"enabled": bool(v.get("enabled")), "force_taa": bool(v.get("force_taa"))}
                for k, v in ub_saved.items() if k.isdigit() and isinstance(v, dict)
            }
            ue_saved = await asyncio.to_thread(_read, self.ue_dx11_path, {})
            self.ue_dx11_fixes = {
                k: [r for r in v if isinstance(r, dict) and isinstance(r.get("path"), str) and isinstance(r.get("backup"), str)]
                for k, v in ue_saved.items() if k.isdigit() and isinstance(v, list) and v
            }
            # Crash-recovery: recover any orphaned UE Engine.ini journal written before an unexpected exit
            ue_bk_root = os.path.join(_data_dir(), "ue_backups")
            if os.path.isdir(ue_bk_root):
                recovered_ue = False
                try:
                    for app_sub in os.listdir(ue_bk_root):
                        if not app_sub.isdigit() or app_sub in self.ue_dx11_fixes:
                            continue
                        jpath = os.path.join(ue_bk_root, app_sub, "records.json")
                        if os.path.isfile(jpath):
                            jrecs = await asyncio.to_thread(dk_fs.read_json, jpath, [])
                            valid = [r for r in jrecs if isinstance(r, dict) and isinstance(r.get("path"), str) and isinstance(r.get("backup"), str)] if isinstance(jrecs, list) else []
                            if valid:
                                self.ue_dx11_fixes[app_sub] = valid
                                recovered_ue = True
                except OSError:
                    pass
                if recovered_ue:
                    await asyncio.to_thread(dk_fs.write_json, self.ue_dx11_path, self.ue_dx11_fixes)
            om_saved = await asyncio.to_thread(_read, self.overlay_menu_path, {})
            self.overlay_menu = {k: bool(v) for k, v in om_saved.items() if k.isdigit() and isinstance(v, bool)}
            exes = await asyncio.to_thread(_read, self.exes_path, {})

            def _rel_ok(v):
                return isinstance(v, str) and v.lower().endswith(".exe") and not os.path.isabs(v) \
                    and ".." not in v.split("/")
            launchers = exes.pop("launchers", {}) if isinstance(exes.get("launchers"), dict) else {}
            self.launchers = {k: [v for v in vs if _rel_ok(v)] for k, vs in launchers.items() if isinstance(vs, list)}
            self.exes = {k: v for k, v in exes.items() if _rel_ok(v) and v not in self.launchers.get(k, [])}
            try:
                os.chmod(SEVENZIP, 0o755)
            except OSError:
                pass
            self.assets_ok = await asyncio.to_thread(ds4_assets.ready, _data_dir())
            await asyncio.to_thread(self._sync_native_so)
            self.legacy = await asyncio.to_thread(self._legacy_entries)
            self._scan_task = asyncio.create_task(self._initial_scan())
            self._repair_task = asyncio.create_task(self._repair_loop())
            self._log_guard = asyncio.create_task(self._background())
            self._freeze_task = None
            self._download_task = None
            self._sync_freeze_task()
        finally:
            _ready.set()

    # ---- state ----

    def _legacy_entries(self):
        """Games still set up by FSR 4.1 Lite 1.x (its own DLL, before OptiScaler): they need cleaning first."""
        try:
            data = dk_fs.read_json(os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "manifest.json"), {},
                                   validate=dk_fs.require_object)
            source = data.get("entries") if isinstance(data.get("entries"), dict) else data
            return sorted(int(k) for k in source if str(k).isdigit())
        except (OSError, ValueError, AttributeError):
            return []

    def _save_registry(self):
        dk_fs.write_json(self.registry_path, self.registry)

    def _apply_lang(self, client_locale=None):
        if client_locale is not None:
            self._client_locale = str(client_locale or "")
        new_lang = ds4_i18n.resolve_lang(self.settings.get("language", "auto"), self._client_locale)
        if ds4_i18n.get_lang() != new_lang:
            ds4_i18n.set_lang(new_lang)
            for g in getattr(self, "games", []):
                g.pop("_view_static", None)
        return new_lang

    def _sync_native_so(self):
        """Refresh deployed native .so copies if the plugin's bundled assets/amd_fidelityfx_upscaler_vk.so was updated."""
        if not any(_is_active_native(e) for e in self.registry.values()):
            return
        if not ds4_native_vk.source_ready(NATIVE_VK_SO):
            return
        changed = False
        for key, entry in self.registry.items():
            if not _is_active_native(entry):
                continue
            appid = int(key) if key.isdigit() else None
            if appid in self.sessions:
                continue
            if ds4_native_vk.sync_installed_so(entry, NATIVE_VK_SO):
                changed = True
                decky.logger.info(f"{key}: refreshed native {ds4_native_vk.SO_NAME}")
        if changed:
            self._save_registry()

    def _elsewhere(self, g, entry):
        """A setup in another copy of the game than the one Steam runs (made before 2.2.45 picked the library Steam
        lists, Stellar Blade): its folder isn't inside the game's. Uninstalling cleans that copy, installing again
        sets up the right one."""
        if not entry or not entry.get("proxy") or g.get("nonsteam"):
            return False
        key = (g["install_dir"], entry["exe_dir"])
        cache = getattr(self, "_elsewhere_cache", None)
        if cache is not None and key in cache:
            return cache[key]
        inside = os.path.normcase(os.path.realpath(g["install_dir"])) + os.sep
        result = not (os.path.normcase(os.path.realpath(entry["exe_dir"])) + os.sep).startswith(inside)
        if cache is not None:
            cache[key] = result
        return result

    def _unity_pref(self, appid, game):
        """Effective (enabled, force_taa) for UnityUpscalerBridge on one 64-bit Unity game.
        Wiki-verified Unity bridge games without built-in upscalers default to enabled=True (and Wiki force_taa);
        unlisted Unity games remain strictly opt-in (enabled=False)."""
        if not game or game.get("mode") == "native_vk" or not game.get("unity"):
            return False, False
        key = str(appid)
        bridge = ds4_opti.compat_bridge(game.get("name", ""), game.get("exe_name", ""))
        is_wiki_unity = bridge.get("kind") == "unity"
        default_en = bool(is_wiki_unity and not game.get("upscalers"))
        default_ft = bool(is_wiki_unity and (bridge.get("info") or {}).get("force_taa"))
        saved = self.unity_prefs.get(key)
        if saved is not None:
            return bool(saved.get("enabled")), bool(saved.get("force_taa"))
        return default_en, default_ft

    def _view(self, g, native_ready=None):
        entry = self.registry.get(str(g["appid"]))
        if g.get("mode") == "native_vk":
            installed = _is_native_entry(entry)
            if native_ready is None:
                native_ready = ds4_native_vk.source_ready(NATIVE_VK_SO)
            upscalers, tip, install_tip, broken = ds4_native_vk.profile_texts(g.get("native_profile", ""))
            view = {
                "appid": g["appid"], "name": g["name"], "exe_name": g["exe_name"],
                "upscalers": upscalers or g["upscalers"], "anticheat": "", "nonsteam": True,
                "manual_optiscaler": False, "installed": installed, "sharpness": None,
                "broken": broken, "tip": tip,
                "install_tip": install_tip, "compat": "",
                "verdict": "", "detail": "", "turned_off": "",
                "hdr": "", "unity": "", "unity_bridge": False, "unity_force_taa": False,
                "bridge_kind": "", "bridge_info": {}, "bridge_tip": "",
                "recommended_arg": "", "recommended_arg_required": False,
                "native_vk": True, "native_profile": g.get("native_profile", ""),
                "native_deploy": g.get("native_deploy", ""),
                "native_env_var": g.get("native_env_var", ""),
                "native_experimental": bool(g.get("native_experimental", False)),
                "native_ready": native_ready,
            }
            if installed:
                view["verdict"] = "pending_uninstall" if entry.get("pending_uninstall") else entry.get("verdict", "unplayed")
                view["detail"] = (
                    _tr("文件已还原，但 Steam 启动选项尚未保存成功，请再次点击卸载完成清理。",
                        "Files restored, but Steam launch options were not saved yet. Click Uninstall to finish cleanup.")
                    if entry.get("pending_uninstall") else entry.get("detail", "")
                )
                view["proxy"] = entry.get("proxy", "")
                view["pending_uninstall"] = bool(entry.get("pending_uninstall", False))
            return view
        story_mode = _gta_story(g["appid"], g)
        view = {k: g[k] for k in ("appid", "name", "exe_name", "upscalers", "anticheat", "nonsteam",
                                  "manual_optiscaler")}
        if story_mode:
            view["anticheat"] = ""
        view["installed"] = _is_opti_entry(entry)
        view["hdr"] = g.get("hdr", "")
        view["unity"] = g.get("unity", "")
        ub_en, ub_ft = self._unity_pref(g["appid"], g)
        if _is_active_opti(entry) and entry.get("unity_bridge") is not None:
            ub_en = bool(entry.get("unity_bridge"))
            ub_ft = bool(entry.get("unity_force_taa", ub_ft))
        view["unity_bridge"] = ub_en
        view["unity_force_taa"] = ub_ft
        view["sharpness"] = self.sharpness.get(str(g["appid"]))
        view["non_linear"] = bool(self.nonlinear.get(str(g["appid"]), False))
        view["ue_dx11_fix"] = bool(self.ue_dx11_fixes.get(str(g["appid"])))
        view["overlay_menu"] = self.overlay_menu.get(str(g["appid"]))
        view["ubisoft"] = bool(g.get("ubisoft", False))
        lang = ds4_i18n.get_lang()
        cache_key = (lang, g["name"], g["exe_name"], tuple(g["upscalers"]), g["anticheat"],
                     g.get("ubisoft", False), g.get("hdr", ""), g.get("unity", ""), g.get("bits32", False), story_mode)
        cached = g.get("_view_static")
        if cached and cached[0] == cache_key:
            (view["broken"], view["tip"], view["compat"], view["fsr4_nl"], view["ue_dx11"],
             view["bridge_kind"], view["bridge_info"], view["bridge_tip"],
             view["recommended_arg"], view["recommended_arg_required"]) = cached[1]
        else:
            broken = ds4_opti.not_working(g["exe_name"]) or (ds4_opti.bits32_text() if g.get("bits32") else "")
            blocked = broken or (g["anticheat"] and not story_mode)
            tip = " ".join(filter(None, [
                _gta_story_tip() if story_mode else "" if blocked else ds4_opti.tested_text(g["name"], g["exe_name"]),
                ds4_opti.tips(g["exe_name"], g["upscalers"], g["name"], g.get("ubisoft", False),
                              g.get("hdr", ""), unity=g.get("unity", ""))]))
            compat = ds4_opti.compat_text(g["name"], g["exe_name"])
            cmeta = ds4_opti.compat_meta(g["name"], g["exe_name"])
            fsr4_nl = cmeta.get("fsr4_nl", "")
            ue_dx11 = bool(cmeta.get("ue_dx11"))
            bridge = ds4_opti.compat_bridge(g["name"], g["exe_name"])
            bkind = bridge.get("kind", "")
            binfo = bridge.get("info", {}) if bkind else {}
            btip = ds4_compat.format_bridge_tip(bkind, binfo) if bkind else ""
            rec_arg, rec_req = ("", False) if blocked else _recommended_launch_arg(g, cmeta, bridge)
            g["_view_static"] = (cache_key, (broken, tip, compat, fsr4_nl, ue_dx11, bkind, binfo, btip, rec_arg, rec_req))
            (view["broken"], view["tip"], view["compat"], view["fsr4_nl"], view["ue_dx11"],
             view["bridge_kind"], view["bridge_info"], view["bridge_tip"],
             view["recommended_arg"], view["recommended_arg_required"]) = (
                broken, tip, compat, fsr4_nl, ue_dx11, bkind, binfo, btip, rec_arg, rec_req)
        view["verdict"], view["detail"] = ("", "")
        view["turned_off"] = (entry or {}).get("turned_off", "")
        if view["installed"]:
            view["verdict"] = "pending_uninstall" if entry.get("pending_uninstall") else entry.get("verdict", "unplayed")
            view["detail"] = (
                _tr("文件已还原，但 Steam 启动选项尚未保存成功，请再次点击卸载完成清理。",
                    "Files restored, but Steam launch options were not saved yet. Click Uninstall to finish cleanup.")
                if entry.get("pending_uninstall") else entry.get("detail", "")
            )
            view["proxy"] = entry.get("proxy", "")
            view["pending_uninstall"] = bool(entry.get("pending_uninstall", False))
            if not entry.get("pending_uninstall") and self._elsewhere(g, entry):
                view["verdict"], view["detail"] = "none", ds4_opti.elsewhere_text()
        return view

    async def _state(self):
        data = _data_dir()
        build = await asyncio.to_thread(ds4_assets.current, data)
        op_tag = await asyncio.to_thread(ds4_assets.optipatcher_build, data)
        ub_tag = await asyncio.to_thread(ds4_assets.unity_bridge_build, data)
        cinfo = ds4_opti.compat_info()
        native_ready = ds4_native_vk.source_ready(NATIVE_VK_SO)
        native_residual = []
        pending_cleanups = []
        for k, e in self.registry.items():
            if not k.isdigit():
                continue
            aid = int(k)
            g = self._game(aid)
            gname = (g or {}).get("name") or e.get("exe_name") or f"App {aid}"
            if _is_native_entry(e) and not native_ready:
                native_residual.append({"appid": aid, "name": gname, "pending_uninstall": bool(e.get("pending_uninstall"))})
            elif e.get("pending_uninstall"):
                pending_cleanups.append({"appid": aid, "name": gname, "kind": "uninstall", "native_vk": _is_native_entry(e)})
            elif e.get("pending_launch_sync"):
                pending_cleanups.append({
                    "appid": aid, "name": gname, "kind": "sync",
                    "target_launch_options": e.get("pending_launch_options", ""),
                    "reason": e.get("pending_launch_reason", ""),
                })
        return {
            "version": VERSION, "variant": self.variant, "lang": ds4_i18n.get_lang(),
            "home": _home(), "assets_ready": self.assets_ok,
            "native_vk_ready": native_ready,
            "native_residual": native_residual,
            "pending_cleanups": pending_cleanups,
            "download": dict(self.download), "settings": dict(self.settings), "scanned": self.scanned,
            "games": [self._view(g, native_ready=native_ready) for g in self.games], "legacy": list(self.legacy),
            "linux": list(self.linux), "linux_note": ds4_opti.linux_build_text(),
            "optiscaler": ds4_assets.label(build or ds4_assets.OPTISCALER["name"]),
            "optipatcher": op_tag or ds4_assets.OPTIPATCHER["tag"],
            "unity_bridge": ub_tag or ds4_assets.UNITY_BRIDGE["tag"],
            "unity_bridge_cached": bool(ub_tag),
            "compat_count": cinfo["count"],
            "compat_bridges": cinfo["bridges_count"],
            "compat_total": cinfo["total_count"],
            "compat_date": cinfo["date"],
            "compat_rules": cinfo["rules_count"],
        }

    # ---- local build record & file repair (no network updates) ----

    def _builds(self):
        """The local builds an install copies, recorded in the game's manifest."""
        return {"build": ds4_assets.current(_data_dir()), "ref_build": ds4_assets.reframework_build(_data_dir())}

    async def _repair_loop(self):
        """Every few minutes (when no game is running): puts back local files if a game update or Steam file check
        removed them. Purely local; never checks GitHub or updates components."""
        await asyncio.sleep(20)
        while True:
            try:
                await self._repair_games()
            except Exception as e:  # noqa: BLE001 - the loop must survive anything
                decky.logger.warning(f"repair: {e!r}")
            await asyncio.sleep(REPAIR_LOOK_EVERY)

    async def _background(self):
        """The loops that run for the plugin's whole life, in one task (stopped together at unload)."""
        await asyncio.gather(self._log_loop(), self._freeze_notice())

    def _sync_freeze_task(self):
        """Start or stop the opt-in CDP freeze watchdog dynamically when freeze_catcher is toggled."""
        task = getattr(self, "_freeze_task", None)
        want = os.name == "posix" and bool(self.settings.get("freeze_catcher"))
        if want:
            if task is None or task.done():
                self._freeze_task = asyncio.create_task(self._freeze_loop())
        else:
            if task is not None and not task.done():
                task.cancel()
            self._freeze_task = None

    def _event(self, text):
        """One line in the plugin's timeline for freeze reports, also in the log."""
        self.events.append((time.time(), text))
        decky.logger.info(text)

    async def _freeze_loop(self):
        """Steam's interface asked every FREEZE_LOOK_EVERY seconds whether it answers. Opt-in (disabled by default)."""
        if os.name != "posix" or not self.settings.get("freeze_catcher"):
            return
        frozen = None
        while self.settings.get("freeze_catcher"):
            await asyncio.sleep(FREEZE_LOOK_EVERY)
            if not self.settings.get("freeze_catcher"):
                break
            try:
                frozen = await self._freeze_step(frozen)
            except Exception as e:  # noqa: BLE001 - the loop must survive anything
                decky.logger.warning(f"freeze check: {e!r}")

    async def _freeze_step(self, frozen):
        """One check. frozen: (report path, since) while a freeze is reported, else None; returns the new value. A
        freeze is reported once, right away (a minute later even the debugger can stop answering), and the report
        gets one more line when Steam answers again."""
        state = await asyncio.to_thread(ds4_watch.ping, FREEZE_WAIT)
        if state in ("hung", "debugger hung") and frozen is None:
            where = (await asyncio.to_thread(ds4_watch.stack, FREEZE_WAIT) if state == "hung" else
                     ["(Steam's debugger didn't answer either, so no script can be named: Steam's process itself was "
                      "stuck)"])
            path = await asyncio.to_thread(self._save_freeze, state, where)
            decky.logger.warning(f"Steam's interface stopped answering ({state}); report saved to {path}")
            return (path, time.time() - FREEZE_WAIT)
        if state == "ok" and frozen is not None:
            path, since = frozen
            try:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(f"\nSteam answered again {round(time.time() - since)} s after it stopped.\n")
            except OSError:
                pass
            decky.logger.info("Steam's interface answers again")
            return None
        return frozen

    def _save_freeze(self, state, where):
        """The freeze report, in Downloads (it outlives the restart the player does next), plus a note to tell them
        about it once the plugin loads again."""
        now = time.time()
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        events = [time.strftime("%H:%M:%S", time.localtime(t)) + "  " + text for t, text in self.events]
        running = [f"{appid}: {(self._game(appid) or {}).get('name', '?')}, started "
                   + time.strftime("%H:%M:%S", time.localtime(t)) for appid, t in self.sessions.items()]
        text = "\n".join([
            f"FSR 4.1 Lite {VERSION}: Steam's interface stopped answering, {stamp}",
            f"State: {state} (no answer from Steam's background page for {FREEZE_WAIT} s)",
            "", "== Where Steam's background page was (call stack, innermost first) ==",
            "Script names under /plugins/<name>/ are that Decky plugin's code; others are Decky's or Steam's own.",
            *where,
            "", "== What FSR 4.1 Lite did last ==", *(events or ["(nothing since the plugin loaded)"]),
            "", "== Games running ==", *(running or ["(none)"]),
            "", *ds4_watch.system_lines(_home()),
        ])
        downloads = os.path.join(_home(), "Downloads")
        os.makedirs(downloads, exist_ok=True)
        path = os.path.join(downloads, f"deckscale4-freeze-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        dk_fs.write_json(self.freeze_path, {"path": path, "at": now, "told": False})
        return path

    async def _freeze_notice(self):
        """After a freeze the player restarts: once Steam is back, one notification says where the report is."""
        seen = await asyncio.to_thread(_read, self.freeze_path, {})
        if not isinstance(seen, dict) or seen.get("told") is not False or not isinstance(seen.get("path"), str):
            return
        await asyncio.sleep(30)  # the panel's notification listener is up by then
        when = time.strftime("%b %d at %H:%M", time.localtime(seen.get("at") or time.time()))
        await decky.emit(
            "freeze_report",
            _tr("上次检测到 Steam 界面卡死", "Steam froze last time"),
            _tr(
                f"{PLUGIN_NAME} 已将卡死现场（{when}）保存至 Downloads/{os.path.basename(seen['path'])}，可在 GitHub Issues 提交反馈。",
                f"{PLUGIN_NAME} saved what was running when Steam stopped answering ({when}) to "
                f"Downloads/{os.path.basename(seen['path'])}. You can attach it on GitHub Issues ({REPOSITORY}).",
            ),
        )
        seen["told"] = True
        await asyncio.to_thread(dk_fs.write_json, self.freeze_path, seen)

    def _last_freeze(self):
        seen = _read(self.freeze_path, {})
        if not isinstance(seen, dict) or not isinstance(seen.get("path"), str):
            return "none caught"
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(seen.get("at") or 0)) + ", report " + seen["path"]

    @rpc
    async def note(self, text: str) -> dict:
        """A line from the panel for the freeze timeline (Restart now, launch options saved)."""
        self._event("panel: " + str(text)[:200])
        return dk_rpc.ok()

    async def _log_loop(self):
        """While set-up games run: an OptiScaler.log past ds4_opti.LOG_TRIM is emptied. Sleeps idle when no game runs."""
        while True:
            await self._session_event.wait()
            await asyncio.sleep(LOG_LOOK_EVERY)
            active = [a for a in list(self.sessions) if _is_active_opti(self.registry.get(str(a)))]
            if not active:
                self._session_event.clear()
                continue
            for appid in active:
                entry = self.registry.get(str(appid)) or {}
                try:
                    if await asyncio.to_thread(ds4_opti.trim_log, entry["exe_dir"]):
                        decky.logger.info(f"app {appid}: OptiScaler.log passed {ds4_opti.LOG_TRIM} bytes, emptied")
                except Exception as e:  # noqa: BLE001 - the loop must survive anything
                    decky.logger.warning(f"log trim: {e!r}")

    async def _repair(self, appid, entry, running):
        """One game's setup put back after a game update or Steam's file check undid it, with a notification. True
        when something was put back."""
        if not _is_active_opti(entry):
            return False
        data = _data_dir()
        manifest = await asyncio.to_thread(ds4_opti.load_manifest, entry["exe_dir"])
        if not manifest:
            return False
        game = self._game(appid) or {}
        try:
            ub_asi = ds4_assets.unity_bridge_path(data)
            ub_ini = ds4_assets.unity_bridge_ini_path(data)
            fixed = await asyncio.to_thread(
                ds4_opti.repair, entry["exe_dir"], ds4_assets.package_dir(data), ds4_assets.fsr4_paths(data),
                self._settings_for_ini(entry.get("height"), appid), ds4_assets.reframework_path(data),
                ds4_assets.optipatcher_path(data), game.get("upscalers") if game else None,
                game.get("name", "") if game else "",
                ub_asi if os.path.isfile(ub_asi) else None,
                ub_ini if os.path.isfile(ub_ini) else None)
        except (OSError, ds4_opti.InstallError) as e:
            decky.logger.warning(f"repair failed in {entry['exe_dir']} ({dk_fs.shown(e)})")
            return False
        if not fixed:
            return False
        name = game.get("name", _tr("此游戏", "A game"))
        decky.logger.info(f"{appid}: put back {fixed}")
        await decky.emit(
            "game_repaired",
            _tr(f"已为《{name}》重新恢复 FSR 4.1 Lite", f"Restored FSR 4.1 Lite for {name}"),
            _tr(
                "游戏更新或文件校验移除了 OptiScaler，插件已自动补回，请重启游戏生效。",
                "A game update or file check removed OptiScaler; the plugin restored it. Restart the game to apply.",
            ) if running else _tr(
                "游戏更新或文件校验移除了 OptiScaler，插件已自动补回，下次启动生效。",
                "A game update or file check removed OptiScaler; the plugin restored it for your next launch.",
            ),
        )
        return True

    async def _repair_games(self):
        """Every set-up game that isn't running checked for files a game update or Steam's file check removed.
        Skipped while any game is playing so background disk checks never wake storage mid-game."""
        if self.sessions or not any(_is_active_opti(e) for e in self.registry.values()):
            return
        async with self.lock:
            running = None  # the process list, read once for all games and only when a game is set up
            for key, entry in list(self.registry.items()):
                if not _is_active_opti(entry):
                    continue
                appid = int(key) if key.isdigit() else None
                game = self._game(appid) if appid is not None else None
                if appid in self.sessions:
                    continue
                if game and not game["nonsteam"]:
                    if running is None:
                        running = await asyncio.to_thread(ds4_opti.running_folders)
                    if os.path.basename(game["install_dir"].rstrip("/\\")).lower() in running:
                        continue
                await self._repair(appid, entry, running=False)

    @rpc
    async def get_state(self, client_locale: str = "") -> dict:
        if client_locale:
            self._apply_lang(client_locale)
        return dk_rpc.ok(await self._state())

    async def _initial_scan(self):
        """Run the initial library scan first, then refresh OptiScaler.ini so pre-v3.0.0 installs also resolve their
        game_name and receive compat.json INI rules on startup."""
        await self.scan_games()
        async with self.lock:
            await asyncio.to_thread(self._refresh_settings)

    @rpc
    async def scan_games(self) -> dict:
        linux = []
        self.games = await asyncio.to_thread(scan_library, _steam_root(), dict(self.exes), linux)
        self.linux = linux
        self._elsewhere_cache.clear()
        self.scanned = True
        return dk_rpc.ok(await self._state())

    # ---- downloads ----

    async def _run_download(self, run_cancel, prev_task=None):
        def progress(done, total):
            if self._dl_cancel is run_cancel:
                self.download.update(done=done, total=total)
        try:
            if prev_task is not None and not prev_task.done():
                try:
                    await prev_task
                except BaseException:
                    pass
            if run_cancel.is_set():
                if self._dl_cancel is run_cancel:
                    self.download.update(
                        state="error",
                        error=_tr("已取消下载。", "Download cancelled."),
                    )
                return
            local_dirs = [dk_update.downloads_dir(_home())]
            await asyncio.to_thread(ds4_assets.fetch, _data_dir(), SEVENZIP, progress, run_cancel.is_set, local_dirs)
            if self._dl_cancel is run_cancel:
                self.download["state"] = "done"
        except asyncio.CancelledError:
            if self._dl_cancel is run_cancel:
                self.download.update(
                    state="error",
                    error=_tr("已取消下载。", "Download cancelled."),
                )
            raise
        except Exception as e:  # noqa: BLE001 - every failure is shown in the panel
            if self._dl_cancel is run_cancel:
                self.download.update(
                    state="error",
                    error=_tr("已取消下载。", "Download cancelled.") if run_cancel.is_set() else str(e) or type(e).__name__,
                )
            decky.logger.warning(f"download: {e!r}")
        finally:
            self.assets_ok = await asyncio.to_thread(ds4_assets.ready, _data_dir())

    @rpc
    async def download_assets(self) -> dict:
        if self._updating_components:
            return dk_rpc.fail(_tr("组件正在更新中，请等待更新完成后再下载。", "Components are currently updating; please wait."), await self._state())
        task = getattr(self, "_download_task", None)
        dl_cancel = getattr(self, "_dl_cancel", None)
        if self.download["state"] == "running" and task is not None and not task.done() and dl_cancel is not None and not dl_cancel.is_set():
            return dk_rpc.ok(await self._state())
        self.download.update(state="running", done=0, total=ds4_assets.TOTAL, error="")
        self._cancel = False
        run_cancel = threading.Event()
        self._dl_cancel = run_cancel
        prev_task = task if (task is not None and not task.done()) else None
        self._download_task = asyncio.create_task(self._run_download(run_cancel, prev_task))
        return dk_rpc.ok(await self._state())

    @rpc
    async def download_progress(self) -> dict:
        return dk_rpc.ok(download=dict(self.download), assets_ready=self.assets_ok)

    @rpc
    async def cancel_download(self) -> dict:
        self._cancel = True
        if hasattr(self, "_dl_cancel"):
            self._dl_cancel.set()
        return dk_rpc.ok(await self._state())

    # ---- games ----

    def _game(self, appid):
        return next((g for g in self.games if g["appid"] == appid), None)

    async def _use_exe(self, appid, path):
        """The game runs path: remember it and point the game at it (scans and the next setup use it)."""
        game = self._game(appid)
        if not game or game["nonsteam"] or os.path.join(game["exe_dir"], game["exe_name"]) == path:
            return
        rel = os.path.relpath(path, game["install_dir"]).replace(os.sep, "/")
        if rel in self.launchers.get(str(appid), []):
            return  # seen running, but OptiScaler showed it never draws: a launcher
        info = await asyncio.to_thread(ds4_opti.analyze, game["install_dir"], path)
        if not info:
            return
        game.update(info)
        self.exes[str(appid)] = rel
        await asyncio.to_thread(dk_fs.write_json, self.exes_path, {**self.exes, "launchers": self.launchers})
        decky.logger.info(f"{appid} runs {rel}")

    async def _not_the_game(self, appid, helper):
        """helper ran a whole session with OptiScaler and never drew: a launcher. Never picked again; the game is an
        exe of the same name in Binaries/Win64, else the folder guess (ds4_opti.game_besides)."""
        game = self._game(appid)
        rel = os.path.relpath(helper, game["install_dir"]).replace(os.sep, "/")
        marked = self.launchers.setdefault(str(appid), [])
        if rel not in marked:
            marked.append(rel)
        if self.exes.get(str(appid)) == rel:
            del self.exes[str(appid)]
        await asyncio.to_thread(dk_fs.write_json, self.exes_path, {**self.exes, "launchers": self.launchers})
        decky.logger.info(f"{appid}: {rel} is a launcher (OptiScaler saw it never draw)")
        alt = await asyncio.to_thread(ds4_opti.game_besides, game["install_dir"], helper)
        if alt:
            await self._use_exe(appid, alt)

    async def _watch_exe(self, appid, started):
        """For the first two minutes of an unverified managed session: look for the real rendering exe from the
        process list, stopping as soon as a game-sized process is identified."""
        best = 0
        try:
            for _ in range(12):
                await asyncio.sleep(10)
                game = self._game(appid)
                if self.sessions.get(appid) != started or not game or game["nonsteam"]:
                    return
                seen = await asyncio.to_thread(ds4_opti.running_processes, game["install_dir"])
                if seen:
                    self.seen[appid] = seen  # for the support report
                path, mb = ds4_opti.pick_game(seen)
                if path and mb >= ds4_opti.GAME_MEMORY_MB and mb > best:
                    best = mb
                    await self._use_exe(appid, path)
                    return
        finally:
            self._watchers.pop(appid, None)

    def _refresh_settings(self):
        """Every set-up game's OptiScaler.ini brought up to this version's settings (OptiDllPath, 2.2.9)."""
        for key, entry in list(self.registry.items()):
            if _is_active_opti(entry):
                appid = int(key) if key.isdigit() else None
                gname = (self._game(appid) or {}).get("name", "") if appid is not None else ""
                try:
                    ds4_opti.apply_settings(entry["exe_dir"], self._settings_for_ini(entry.get("height"), key),
                                            game_name=gname or None)
                except OSError as e:
                    decky.logger.warning(f"settings not refreshed in {entry['exe_dir']} ({dk_fs.shown(e)})")

    async def _move_to_real_exe(self, appid, entry, launch_options, started=None):
        """A game set up next to an exe it doesn't run (seen running, named in OptiScaler's log, or shown by the log
        to be a launcher that never draws): the setup moves next to the exe it does run. The result for
        session_ended, or None when nothing moved."""
        game = self._game(appid)
        if not game or game["nonsteam"]:
            return None
        log = await asyncio.to_thread(ds4_opti.read_log, entry["exe_dir"])
        if ds4_opti.lite_ran(log):
            return None  # Lite runs from where it is: never move a working setup
        # a whole session (a minute or more) with OptiScaler loaded and no device, swapchain or upscaler: a launcher.
        # Only a small exe: a game that crashes at start leaves the same log (GTA SA's 89 MB SanAndreas.exe closed at
        # launch with OptiScaler and ReShade, 2026-11-10, and was taken for a launcher); launchers are tiny (Phantom
        # Blade Zero's steam/PBZ.exe is 1 MB).
        if (started and time.time() - started >= 60 and log and not ds4_opti.renders(log)
                and ds4_opti.log_time(entry["exe_dir"]) >= started - 2
                and os.path.normpath(game["exe_dir"]) == os.path.normpath(entry["exe_dir"])
                and ds4_opti.small_exe(os.path.join(game["exe_dir"], game["exe_name"]))):
            await self._not_the_game(appid, os.path.join(game["exe_dir"], game["exe_name"]))
        logged = ds4_opti.logged_exe(log)
        if logged and logged.lower() != game["exe_name"].lower():
            path = await asyncio.to_thread(ds4_opti.find_exe, game["install_dir"], logged)
            if path:
                await self._use_exe(appid, path)
        if os.path.normpath(game["exe_dir"]) == os.path.normpath(entry["exe_dir"]):
            return None
        blocked = _game_block_reason(appid, game)
        if blocked:
            decky.logger.warning(f"refused moving {appid} to blocked exe {game.get('exe_name', '')}: {blocked}")
            return None
        key, proxy = str(appid), entry["proxy"]
        prev_ub = bool(entry.get("unity_bridge"))
        prev_ub_ft = bool(entry.get("unity_force_taa"))
        try:
            restored = await self._disable(appid, launch_options, keep_retry=True)
        except ds4_opti.InstallError as e:
            decky.logger.warning(f"move_to_real_exe {appid}: disable failed ({e})")
            return {"managed": True, "verdict": entry.get("verdict", "none"), "detail": str(e)}
        data = _data_dir()
        ref = ds4_assets.reframework_path(data)
        need_ref = bool(entry.get("reframework") or ds4_opti.needs_reframework(game["name"], game["exe_name"]))
        if need_ref and not os.path.isfile(ref):
            try:
                await asyncio.to_thread(ds4_assets.bootstrap_reframework, data, REFRAMEWORK_ARCHIVE)
            except (OSError, RuntimeError):
                pass
        try:
            manifest = await asyncio.to_thread(
                ds4_opti.install, game["exe_dir"], game["exe_name"], ds4_assets.package_dir(data),
                ds4_assets.fsr4_paths(data), self._settings_for_ini(appid=appid), proxy, game["upscalers"], None,
                ref if need_ref and os.path.isfile(ref) else None, **self._builds(),
                game_name=game["name"], avoid_proxies=_non_native_proxies(restored))
        except ds4_opti.InstallError as e:
            needs_sync = restored != launch_options
            if needs_sync:
                self.registry[key]["pending_launch_sync"] = True
                self.registry[key]["pending_launch_options"] = restored
                self.registry[key]["pending_launch_reason"] = "turned_off"
            await asyncio.to_thread(self._save_registry)
            return {"managed": True, "verdict": "none", "detail": str(e),
                    "launch_options": restored, "pending_confirm": needs_sync}
        await self._add_optipatcher(game, game["exe_dir"])
        ub_added = False
        if prev_ub:
            ub_asi = ds4_assets.unity_bridge_path(data)
            ub_ini = ds4_assets.unity_bridge_ini_path(data)
            ub_tag = ds4_assets.unity_bridge_build(data)
            if ub_tag and os.path.isfile(ub_asi):
                try:
                    await asyncio.to_thread(
                        ds4_opti.add_unity_bridge, game["exe_dir"], ub_asi,
                        ub_ini if os.path.isfile(ub_ini) else None, ub_tag, prev_ub_ft)
                    ub_added = True
                except (OSError, ds4_opti.InstallError) as e:
                    decky.logger.warning(f"UnityUpscalerBridge not migrated to {game['exe_dir']} ({e})")
        story_mode = entry.get("story_mode", False)
        added_args = list(entry.get("added_args", []))
        replaced_args = list(entry.get("replaced_args", []))
        new = _with_overrides(restored, manifest, story_mode, added_args)
        detail = _tr(
            f"已自动迁移至游戏实际主程序 {game['exe_name']} 同目录，请再次启动游戏。",
            f"Moved setup next to the real game executable ({game['exe_name']}). Launch the game once more.",
        )
        old_tried = self.registry.get(key, {}).get("tried", [])
        self.registry[key] = {"exe_dir": game["exe_dir"], "proxy": manifest["proxy"],
                              "tried": sorted(set(old_tried) | {proxy, manifest["proxy"]}),
                              "launch_original": entry.get("launch_original"), "launch_applied": new,
                              "added_overrides": _compute_added_overrides(entry.get("launch_original"), manifest,
                                                                          entry.get("added_overrides")),
                              "added_args": added_args, "replaced_args": replaced_args,
                              "reframework": bool(manifest.get("reframework")), "story_mode": story_mode,
                              "unity_bridge": ub_added, "unity_force_taa": prev_ub_ft if ub_added else False,
                              "pending_launch_sync": new != launch_options,
                              "pending_launch_options": new if new != launch_options else "",
                              "pending_launch_reason": "retry" if new != launch_options else "",
                              "installed_at": time.time(), "verdict": "unplayed", "detail": detail}
        await asyncio.to_thread(self._save_registry)
        decky.logger.info(f"moved {appid} from {entry['exe_dir']} to {game['exe_dir']}")
        return {"managed": True, "verdict": "unplayed", "retry": manifest["proxy"], "launch_options": new,
                "pending_confirm": new != launch_options, "detail": detail}

    async def _add_optipatcher(self, game, exe_dir):
        """OptiPatcher next to OptiScaler in a game the Compatibility List marks for it (DLSS shown on AMD without
        spoofing). A failed download leaves the game set up without it. True when it was added or updated."""
        if not game or not ds4_opti.needs_optipatcher(game["name"], game["exe_name"]):
            return False
        data = _data_dir()
        try:
            asi = await asyncio.to_thread(ds4_assets.fetch_optipatcher, data)
            return await asyncio.to_thread(ds4_opti.add_optipatcher, exe_dir, asi,
                                           ds4_assets.optipatcher_build(data) or ds4_assets.OPTIPATCHER["tag"])
        except (dk_net.NetError, OSError, RuntimeError) as e:
            decky.logger.warning(f"OptiPatcher not added in {exe_dir} ({e})")
            return False

    def _non_linear_for(self, appid):
        """(mode, enabled) tuple for ini_settings when the player configured the Non-Linear toggle for appid, else None."""
        if appid is None:
            return None
        key = str(appid)
        if key not in self.nonlinear:
            return None
        aid = int(appid) if str(appid).isdigit() else None
        game = self._game(aid) if aid is not None else None
        mode = ds4_opti.compat_meta(game["name"], game["exe_name"]).get("fsr4_nl", "") if game else ""
        return (mode or "auto", bool(self.nonlinear[key]))

    def _settings_for_ini(self, height=None, appid=None):
        """The OptiScaler.ini settings for one game: the panel's settings plus that game's sharpness & non-linear mode."""
        return {"watermark": self.settings["watermark"], "overlay": self.settings["overlay"],
                "overlay_size": self.settings["overlay_size"], "overlay_pos": self.settings["overlay_pos"],
                "height": height, "sharpness": self.sharpness.get(str(appid)) if appid is not None else None,
                "non_linear": self._non_linear_for(appid),
                "overlay_menu": self.overlay_menu.get(str(appid)) if appid is not None else None}

    @rpc
    async def enable_game(self, appid: int, launch_options: str) -> dict:
        # Pre-check and fetch optional network dependencies (REFramework / OptiPatcher) outside self.lock so a slow
        # download never blocks unrelated RPC calls or game session callbacks.
        game = self._game(appid)
        not_found_err = _tr(
            "游戏库扫描中未找到此游戏，请先在「设置」中重新扫描游戏库。",
            "Game not found in the library scan. Use Rescan library under Settings first.",
        )
        need_assets_err = _tr(
            "请先下载 OptiScaler 与 AMD FSR 4 组件文件。",
            "Download OptiScaler and AMD FSR 4 files first.",
        )
        if not game:
            return dk_rpc.fail(not_found_err, await self._state())
        if (self.registry.get(str(appid)) or {}).get("pending_uninstall"):
            return dk_rpc.fail(_pending_uninstall_err(), await self._state())
        if game.get("mode") == "native_vk":
            async with self.lock:
                game = self._game(appid)
                if not game:
                    return dk_rpc.fail(not_found_err, await self._state())
                key = str(appid)
                if (self.registry.get(key) or {}).get("pending_uninstall"):
                    return dk_rpc.fail(_pending_uninstall_err(), await self._state())
                broken_msg = ds4_native_vk.profile_texts(game.get("native_profile", ""))[3] or game.get("broken", "")
                if broken_msg:
                    return dk_rpc.fail(broken_msg, await self._state())
                try:
                    entry, new_opts = await asyncio.to_thread(
                        ds4_native_vk.install, game, NATIVE_VK_SO, _data_dir(), launch_options,
                        self.registry.get(key) if _is_native_entry(self.registry.get(key)) else None)
                except ds4_native_vk.NativeInstallError as e:
                    return dk_rpc.fail(str(e), await self._state())
                needs_sync = new_opts != launch_options
                if needs_sync:
                    entry["pending_launch_sync"] = True
                    entry["pending_launch_options"] = new_opts
                    entry["pending_launch_reason"] = "enable"
                self.registry[key] = entry
                await asyncio.to_thread(self._save_registry)
                self._event(f"enabled native_vk {appid} ({entry['native_profile']}, {entry['native_deploy']})")
                return dk_rpc.ok(await self._state(), launch_options=new_opts, pending_confirm=needs_sync)
        if not self.assets_ok:
            return dk_rpc.fail(need_assets_err, await self._state())
        blocked = _game_block_reason(appid, game)
        if blocked:
            return dk_rpc.fail(blocked, await self._state())
        data = _data_dir()
        reframework = None
        if ds4_opti.needs_reframework(game["name"], game["exe_name"]):
            try:
                reframework = await asyncio.to_thread(ds4_assets.fetch_reframework, data, None, REFRAMEWORK_ARCHIVE)
            except (dk_net.NetError, OSError, RuntimeError) as e:
                return dk_rpc.fail(_tr(
                    f"无法获取此游戏所需的 REFramework（{e}），请重试。",
                    f"Couldn't obtain REFramework, which this game needs ({e}). Try again.",
                ), await self._state())
        optipatcher_asi = optipatcher_tag = None
        if ds4_opti.needs_optipatcher(game["name"], game["exe_name"]):
            try:
                optipatcher_asi = await asyncio.to_thread(ds4_assets.fetch_optipatcher, data)
                optipatcher_tag = await asyncio.to_thread(ds4_assets.optipatcher_build, data) or ds4_assets.OPTIPATCHER["tag"]
            except (dk_net.NetError, OSError, RuntimeError) as e:
                decky.logger.warning(f"OptiPatcher fetch skipped ({e})")
        ub_enabled, ub_force_taa = self._unity_pref(appid, game)
        ub_asi = ub_ini = ub_tag = None
        if ub_enabled:
            try:
                ub_asi, ub_ini = await asyncio.to_thread(ds4_assets.fetch_unity_bridge, data)
                ub_tag = await asyncio.to_thread(ds4_assets.unity_bridge_build, data) or ds4_assets.UNITY_BRIDGE["tag"]
            except (dk_net.NetError, OSError, RuntimeError) as e:
                return dk_rpc.fail(_tr(
                    f"无法获取 UnityUpscalerBridge（{e}），请检查网络后重试，或先关闭 Unity 桥接开关。",
                    f"Couldn't fetch UnityUpscalerBridge ({e}). Check your network or turn off the Unity Bridge toggle.",
                ), await self._state())

        async with self.lock:
            game = self._game(appid)
            if not game:
                return dk_rpc.fail(not_found_err, await self._state())
            if not self.assets_ok:
                return dk_rpc.fail(need_assets_err, await self._state())
            key = str(appid)
            entry = self.registry.get(key, {})
            if entry.get("pending_uninstall"):
                return dk_rpc.fail(_pending_uninstall_err(), await self._state())
            blocked = _game_block_reason(appid, game)
            if blocked:
                return dk_rpc.fail(blocked, await self._state())
            if appid in self.sessions and not game["nonsteam"]:
                # The game is running: like the widget, set it up next to the exe that is the game right now (graphics
                # loaded, game-sized memory), not the folder guess. Only something small running yet (a launcher, a
                # game still starting): wait, as the widget only installs into the game on screen. Nothing seen at
                # all: the folder guess, as before.
                seen = await asyncio.to_thread(ds4_opti.running_processes, game["install_dir"])
                if seen:
                    self.seen[appid] = seen
                path, mb = ds4_opti.pick_game(seen)
                starting = time.time() - self.sessions[appid] < 90
                if path and (mb >= ds4_opti.GAME_MEMORY_MB or not starting):
                    await self._use_exe(appid, path)  # after 90 s a small game's own process counts too
                    game = self._game(appid)
                    blocked = _game_block_reason(appid, game)
                    if blocked:
                        return dk_rpc.fail(blocked, await self._state())
                elif path and starting:
                    # only something small draws yet (a launcher, a loading screen): the one case worth waiting for.
                    # Nothing seen drawing at all (graphics can't be read): the folder guess, never a refusal.
                    return dk_rpc.fail(_tr(
                        "游戏仍在启动中，请等待进入主菜单后再点「安装」。",
                        "The game is still starting. Wait until it reaches the main menu before clicking Install.",
                    ), await self._state())
            if ds4_opti.needs_reframework(game["name"], game["exe_name"]) and not reframework:
                try:
                    reframework = await asyncio.to_thread(ds4_assets.fetch_reframework, data, None, REFRAMEWORK_ARCHIVE)
                except (dk_net.NetError, OSError, RuntimeError) as e:
                    return dk_rpc.fail(_tr(
                        f"无法获取此游戏所需的 REFramework（{e}），请重试。",
                        f"Couldn't obtain REFramework, which this game needs ({e}). Try again.",
                    ), await self._state())
            # Avoid any proxy DLL where the user's launch options explicitly specify a non-native override (e.g. dxgi=b,n)
            # without misclassifying a native override missing %command% (e.g. WINEDLLOVERRIDES=dxgi=n,b)!
            avoid_proxies = _non_native_proxies(launch_options)
            try:
                manifest = await asyncio.to_thread(
                    ds4_opti.install, game["exe_dir"], game["exe_name"], ds4_assets.package_dir(data),
                    ds4_assets.fsr4_paths(data), self._settings_for_ini(appid=appid), entry.get("next_proxy"),
                    game["upscalers"], self.loaders.get(game["exe_name"].lower()), reframework, **self._builds(),
                    game_name=game["name"], avoid_proxies=avoid_proxies)
            except ds4_opti.InstallError as e:
                return dk_rpc.fail(str(e), await self._state())
            if optipatcher_asi and optipatcher_tag:
                try:
                    await asyncio.to_thread(ds4_opti.add_optipatcher, game["exe_dir"], optipatcher_asi, optipatcher_tag)
                except (OSError, ds4_opti.InstallError) as e:
                    decky.logger.warning(f"OptiPatcher not added in {game['exe_dir']} ({dk_fs.shown(e)})")
            ub_added = False
            if ub_enabled and ub_asi and ub_tag:
                try:
                    await asyncio.to_thread(
                        ds4_opti.add_unity_bridge, game["exe_dir"], ub_asi, ub_ini, ub_tag, ub_force_taa)
                    ub_added = True
                except (OSError, ds4_opti.InstallError) as e:
                    decky.logger.warning(f"UnityUpscalerBridge not added in {game['exe_dir']} ({dk_fs.shown(e)})")
            original = entry.get("launch_original", launch_options)
            story_mode = _gta_story(appid, game)
            new = _with_overrides(launch_options, manifest, story_mode)
            added_args = list(entry.get("added_args", []))
            replaced_args = list(entry.get("replaced_args", []))
            rec_arg, rec_req = _recommended_launch_arg(game)
            if rec_arg and rec_req and not ds4_opti.has_argument(new, rec_arg):
                # Auto-apply SteamOS-required launch flag (e.g. Palworld -dx12) while keeping Mako/CheatDeck/LSFG intact
                # and recording any mutually exclusive original user argument (e.g. -dx11) for exact uninstall restore.
                new, removed_args = ds4_opti.with_argument_diff(new, rec_arg, replace_conflicts=True)
                for tok in removed_args:
                    if ds4_opti.has_argument(original, tok) and tok.lower() not in [r.lower() for r in replaced_args]:
                        replaced_args.append(tok)
                if rec_arg not in added_args and not ds4_opti.has_argument(original, rec_arg):
                    added_args.append(rec_arg)
            needs_sync = new != launch_options
            self.registry[key] = {"exe_dir": game["exe_dir"], "proxy": manifest["proxy"],
                                  "tried": sorted(set(entry.get("tried", [])) | {manifest["proxy"]}),
                                  "launch_original": original, "launch_applied": new,
                                  "added_overrides": _compute_added_overrides(original, manifest,
                                                                              entry.get("added_overrides")),
                                  "added_args": added_args, "replaced_args": replaced_args,
                                  "reframework": bool(manifest.get("reframework")), "story_mode": story_mode,
                                  "unity_bridge": ub_added, "unity_force_taa": bool(ub_force_taa) if ub_added else False,
                                  "pending_launch_sync": needs_sync,
                                  "pending_launch_options": new if needs_sync else "",
                                  "pending_launch_reason": "enable" if needs_sync else "",
                                  "installed_at": time.time(), "verdict": "unplayed", "detail": ""}
            await asyncio.to_thread(self._save_registry)
            self._event(f"enabled {appid} in {game['exe_dir']} as {manifest['proxy']}")
            return dk_rpc.ok(await self._state(), launch_options=new, pending_confirm=needs_sync)

    async def _disable(self, appid, launch_options, keep_retry=False, staged=False, restore_ue=None):
        """Uninstall a game's files & compute restored Steam launch options.
        When staged=True (all user-facing uninstalls & cleanup flows):
        - Runs file cleanup idempotently (skipping already-cleaned files on retry).
        - If restored launch options differ from current launch_options, marks entry['pending_uninstall']=True
          and keeps the registry record persisted until confirm_disable_game() verifies Steam saved & read back
          the restored launch options.
        Returns (restored, pending_confirm) when staged=True, else restored."""
        key = str(appid)
        entry = self.registry.get(key)
        if not entry:
            return (launch_options, False) if staged else launch_options
        if _is_native_entry(entry):
            restored = await asyncio.to_thread(ds4_native_vk.uninstall, entry, launch_options)
            entry["files_cleaned"] = True
            if staged and restored != launch_options:
                entry.pop("pending_launch_sync", None)
                entry.pop("pending_launch_reason", None)
                entry["pending_uninstall"] = True
                entry["pending_launch_options"] = restored
                await asyncio.to_thread(self._save_registry)
                self._event(f"prepared native_vk uninstall {appid} (awaiting Steam launch options confirmation)")
                return restored, True
            del self.registry[key]
            await asyncio.to_thread(self._save_registry)
            self._event(f"disabled native_vk {appid} ({entry.get('native_profile', '')})")
            return (restored, False) if staged else restored
        if not _is_opti_entry(entry):
            if not keep_retry:
                del self.registry[key]
                await asyncio.to_thread(self._save_registry)
            return (launch_options, False) if staged else launch_options
        should_restore_ue = (not keep_retry) if restore_ue is None else bool(restore_ue)
        if not entry.get("files_cleaned"):
            if should_restore_ue and key in self.ue_dx11_fixes:
                # Restore Engine.ini FIRST so a restore failure aborts uninstall cleanly without dropping records
                try:
                    ue_res = await asyncio.to_thread(ds4_opti.restore_ue_dx11_fix, self.ue_dx11_fixes[key])
                except OSError as e:
                    raise ds4_opti.InstallError(_tr(
                        f"无法还原 Engine.ini（{dk_fs.shown(e)}），已保留游戏安装记录以便重试。",
                        f"Could not restore Engine.ini ({dk_fs.shown(e)}). Kept game record so you can retry.",
                    )) from e
                backup_dir = os.path.join(_data_dir(), "ue_backups", key)
                if ue_res["remaining"]:
                    self.ue_dx11_fixes[key] = ue_res["remaining"]
                    await asyncio.to_thread(ds4_opti.write_ue_journal, backup_dir, ue_res["remaining"])
                    await asyncio.to_thread(dk_fs.write_json, self.ue_dx11_path, self.ue_dx11_fixes)
                    err_txt = "; ".join(ue_res["errors"]) or _tr("备份或写入失败", "backup or write failed")
                    raise ds4_opti.InstallError(_tr(
                        f"无法完整还原 Engine.ini（{err_txt}），已保留安装与修复记录，请检查文件权限后重试。",
                        f"Could not fully restore Engine.ini ({err_txt}). Kept setup and fix records so you can retry.",
                    ))
                del self.ue_dx11_fixes[key]
                await asyncio.to_thread(ds4_opti.write_ue_journal, backup_dir, [])
                await asyncio.to_thread(dk_fs.write_json, self.ue_dx11_path, self.ue_dx11_fixes)
            game_rec = self._game(appid)
            await asyncio.to_thread(
                ds4_opti.uninstall, entry["exe_dir"], None,
                (game_rec or {}).get("install_dir"),
            )
            hdr = await asyncio.to_thread(ds4_opti.hdr_tool, entry["exe_dir"])
            reshade_dll = hdr[1] if (hdr and hdr[0] in ("reshade", "luma")) else ""
            managed_proxies = {p.lower() for p in ([entry.get("proxy", "")] + list(entry.get("tried", []))) if p}
            entry["reshade_kept_override"] = bool(reshade_dll and reshade_dll.lower() in managed_proxies)
            if entry["reshade_kept_override"]:
                entry["reshade_proxy"] = reshade_dll
            entry["files_cleaned"] = True
        cur_opts = launch_options
        restored = _restore_opti_launch_options(entry, cur_opts)
        if keep_retry:
            kept_entry = {"tried": entry.get("tried", []), "launch_original": entry.get("launch_original"),
                          "added_args": list(entry.get("added_args", [])),
                          "replaced_args": list(entry.get("replaced_args", [])),
                          "exe_dir": entry["exe_dir"], "reframework": entry.get("reframework", False),
                          "reshade_kept_override": bool(entry.get("reshade_kept_override", False)),
                          "reshade_proxy": entry.get("reshade_proxy", "") if entry.get("reshade_kept_override") else "",
                          "story_mode": entry.get("story_mode", False)}
            if isinstance(entry.get("added_overrides"), list):
                kept_entry["added_overrides"] = list(entry["added_overrides"])
            self.registry[key] = kept_entry
            await asyncio.to_thread(self._save_registry)
            return restored
        if staged and restored != cur_opts:
            entry.pop("pending_launch_sync", None)
            entry.pop("pending_launch_reason", None)
            entry.pop("pending_launch_arg_state", None)
            entry["pending_uninstall"] = True
            entry["pending_launch_options"] = restored
            await asyncio.to_thread(self._save_registry)
            self._event(f"prepared uninstall {appid} (awaiting Steam launch options confirmation)")
            return restored, True
        del self.registry[key]
        await asyncio.to_thread(self._save_registry)
        return (restored, False) if staged else restored

    @rpc
    async def set_launch_arg(self, appid: int, arg: str, enabled: bool, launch_options: str) -> dict:
        """One-click add or remove a whitelisted graphics launch option (-dx12, -force-d3d12, -dx11) strictly after
        %command%, preserving Mako, CheatDeck, LSFG, Gamescope, and all user prefixes byte-for-byte.
        For active managed games, stages the tracked added_args/replaced_args change until confirm_launch_options()
        verifies Steam actually saved & read back the updated launch options."""
        arg = str(arg or "").strip().lower()
        if arg not in ds4_opti.LAUNCH_ARG_CHOICES:
            return dk_rpc.fail(_tr(
                f"不支持的启动参数：{arg}（仅允许 {', '.join(ds4_opti.LAUNCH_ARG_CHOICES)}）。",
                f"Unsupported launch option: {arg} (allowed: {', '.join(ds4_opti.LAUNCH_ARG_CHOICES)}).",
            ), await self._state())
        async with self.lock:
            key = str(appid)
            entry = self.registry.get(key)
            if entry and entry.get("pending_uninstall"):
                return dk_rpc.fail(_pending_uninstall_err(), await self._state())
            if _is_native_entry(entry):
                return dk_rpc.fail(_tr(
                    "Linux 原生 Vulkan 游戏无需 DirectX 启动参数。",
                    "Native Linux Vulkan games do not use DirectX launch options.",
                ), await self._state())
            base_opts = launch_options
            prev_pending = bool(entry and entry.get("pending_launch_sync")) if _is_active_opti(entry) else False
            prev_reason = (entry.get("pending_launch_reason", "") if prev_pending else "")
            keep_pending_reason = prev_reason if prev_reason not in ("", "launch_arg") else ""
            if keep_pending_reason and _is_active_opti(entry):
                # Preserve active enable/retry/target_exe launch-option delta (WINEDLLOVERRIDES, dinput8, -nobattleye,
                # new proxy) when toggling a launch arg BEFORE the earlier sync was confirmed!
                base_opts = _apply_active_opti_launch_sync(entry, launch_options, self._game(appid))
            removed_args = []
            if enabled:
                new, removed_args = ds4_opti.with_argument_diff(base_opts, arg, replace_conflicts=True)
            else:
                new = ds4_opti.without_argument(base_opts, arg)
            pending_confirm = False
            if _is_active_opti(entry):
                original = entry.get("launch_original", "")
                added = [a for a in entry.get("added_args", []) if a in ds4_opti.LAUNCH_ARG_CHOICES]
                replaced = list(entry.get("replaced_args", []))
                if enabled:
                    added = [a for a in added if a not in ds4_opti._MUTEX_ARG_GROUP]
                    for tok in removed_args:
                        if ds4_opti.has_argument(original, tok) and tok.lower() not in [r.lower() for r in replaced]:
                            replaced.append(tok)
                    replaced = [r for r in replaced if r.lower() != arg]
                    if not ds4_opti.has_argument(original, arg):
                        added.append(arg)
                else:
                    added = [a for a in added if a != arg]
                if new != launch_options:
                    entry["pending_launch_sync"] = True
                    entry["pending_launch_options"] = new
                    entry["pending_launch_reason"] = keep_pending_reason or "launch_arg"
                    entry["pending_launch_arg_state"] = {
                        "arg": arg,
                        "enabled": bool(enabled),
                        "added_args": added,
                        "replaced_args": replaced,
                    }
                    pending_confirm = True
                else:
                    entry["added_args"] = added
                    entry["replaced_args"] = replaced
                    entry["launch_applied"] = new
                    entry.pop("pending_launch_sync", None)
                    entry.pop("pending_launch_options", None)
                    entry.pop("pending_launch_reason", None)
                    entry.pop("pending_launch_arg_state", None)
                await asyncio.to_thread(self._save_registry)
            self._event(f"launch_arg {appid}: {'add' if enabled else 'remove'} {arg}")
            return dk_rpc.ok(await self._state(), launch_options=new, pending_confirm=pending_confirm)

    @rpc
    async def set_target_exe(self, appid: int, rel_exe: str, launch_options: str) -> dict:
        """Manually choose the target Windows .exe inside a game's install folder, migrating an active setup if needed."""
        rel = str(rel_exe or "").replace("\\", "/").strip("/")
        if not rel or not rel.lower().endswith(".exe") or rel.startswith("/") or ".." in rel.split("/"):
            return dk_rpc.fail(_tr("无效的可执行文件路径。", "Invalid executable path."), await self._state())
        async with self.lock:
            key = str(appid)
            game = self._game(appid)
            entry = self.registry.get(key)
            if entry and entry.get("pending_uninstall"):
                return dk_rpc.fail(_pending_uninstall_err(), await self._state())
            if not game or game.get("mode") == "native_vk" or _is_native_entry(entry):
                return dk_rpc.fail(_tr(
                    "仅 Windows / Proton 游戏支持切换目标主程序。",
                    "Target executable switching is only available for Windows / Proton games.",
                ), await self._state())
            root = game.get("install_dir", "")
            root_real = os.path.realpath(root) if root else ""
            target = os.path.join(root, *rel.split("/")) if root else ""
            if (not root_real or not os.path.isfile(target) or os.path.islink(target)
                    or not (os.path.realpath(target) == root_real or os.path.realpath(target).startswith(root_real + os.sep))):
                return dk_rpc.fail(_tr(
                    "所选 .exe 不存在于该游戏目录内。",
                    "Selected .exe does not exist inside this game's folder.",
                ), await self._state())
            info = await asyncio.to_thread(ds4_opti.analyze, root, target)
            if not info:
                return dk_rpc.fail(_tr(
                    "无法识别所选 .exe。",
                    "Could not analyze the selected .exe.",
                ), await self._state())
            candidate = {**game, **info}
            blocked = _game_block_reason(appid, candidate)
            if blocked:
                return dk_rpc.fail(blocked, await self._state())

            new_opts = launch_options
            pending_confirm = False
            if _is_active_opti(entry):
                old_dir = os.path.normpath(entry["exe_dir"])
                new_dir = os.path.normpath(candidate["exe_dir"])
                old_exe = game.get("exe_name", "")
                new_exe = candidate["exe_name"]
                if old_dir != new_dir or old_exe.lower() != new_exe.lower():
                    prev_ub = bool(entry.get("unity_bridge"))
                    prev_ub_ft = bool(entry.get("unity_force_taa"))
                    story_mode = bool(entry.get("story_mode"))
                    added_args = list(entry.get("added_args", []))
                    replaced_args = list(entry.get("replaced_args", []))
                    old_proxy = entry.get("proxy", "")
                    try:
                        restored = await self._disable(appid, launch_options, keep_retry=True)
                    except ds4_opti.InstallError as e:
                        return dk_rpc.fail(str(e), await self._state(), launch_options=launch_options)
                    data = _data_dir()
                    ref = ds4_assets.reframework_path(data)
                    need_ref = ds4_opti.needs_reframework(candidate["name"], candidate["exe_name"])
                    if need_ref and not os.path.isfile(ref):
                        try:
                            await asyncio.to_thread(ds4_assets.bootstrap_reframework, data, REFRAMEWORK_ARCHIVE)
                        except (OSError, RuntimeError):
                            pass
                    reframework = ref if need_ref and os.path.isfile(ref) else None
                    try:
                        manifest = await asyncio.to_thread(
                            ds4_opti.install, candidate["exe_dir"], candidate["exe_name"], ds4_assets.package_dir(data),
                            ds4_assets.fsr4_paths(data), self._settings_for_ini(appid=appid), None,
                            candidate["upscalers"], self.loaders.get(candidate["exe_name"].lower()), reframework,
                            **self._builds(), game_name=candidate["name"], avoid_proxies=_non_native_proxies(restored))
                    except ds4_opti.InstallError as e:
                        needs_sync = restored != launch_options
                        if needs_sync:
                            self.registry[key]["pending_launch_sync"] = True
                            self.registry[key]["pending_launch_options"] = restored
                            self.registry[key]["pending_launch_reason"] = "turned_off"
                        await asyncio.to_thread(self._save_registry)
                        return dk_rpc.fail(str(e), await self._state(), launch_options=restored,
                                           pending_confirm=needs_sync)
                    await self._add_optipatcher(candidate, candidate["exe_dir"])
                    ub_added = False
                    if prev_ub:
                        ub_asi = ds4_assets.unity_bridge_path(data)
                        ub_ini = ds4_assets.unity_bridge_ini_path(data)
                        ub_tag = ds4_assets.unity_bridge_build(data)
                        if ub_tag and os.path.isfile(ub_asi):
                            try:
                                await asyncio.to_thread(
                                    ds4_opti.add_unity_bridge, candidate["exe_dir"], ub_asi,
                                    ub_ini if os.path.isfile(ub_ini) else None, ub_tag, prev_ub_ft)
                                ub_added = True
                            except (OSError, ds4_opti.InstallError):
                                pass
                    new_opts = _with_overrides(restored, manifest, story_mode, added_args)
                    pending_confirm = new_opts != launch_options
                    kept = self.registry.get(key, {})
                    orig_lo = kept.get("launch_original")
                    old_tried = set(kept.get("tried", []))
                    if old_proxy:
                        old_tried.add(old_proxy)
                    old_tried.add(manifest["proxy"])
                    self.registry[key] = {
                        "exe_dir": candidate["exe_dir"], "proxy": manifest["proxy"],
                        "tried": sorted(old_tried),
                        "launch_original": orig_lo, "launch_applied": new_opts,
                        "added_overrides": _compute_added_overrides(orig_lo, manifest, kept.get("added_overrides")),
                        "added_args": added_args, "replaced_args": replaced_args,
                        "reframework": bool(manifest.get("reframework")),
                        "story_mode": story_mode, "unity_bridge": ub_added,
                        "unity_force_taa": prev_ub_ft if ub_added else False,
                        "pending_launch_sync": pending_confirm,
                        "pending_launch_options": new_opts if pending_confirm else "",
                        "pending_launch_reason": "retry" if pending_confirm else "",
                        "installed_at": time.time(), "verdict": "unplayed", "detail": "",
                    }
                    await asyncio.to_thread(self._save_registry)
            # Commit user's explicit selection only after validation & any migration succeed
            if key in self.launchers and rel in self.launchers[key]:
                self.launchers[key] = [x for x in self.launchers[key] if x != rel]
            self.exes[key] = rel
            await asyncio.to_thread(dk_fs.write_json, self.exes_path, {**self.exes, "launchers": self.launchers})
            game.update(info)
            game.pop("_view_static", None)
            self._event(f"set_target_exe {appid}: {rel}")
            return dk_rpc.ok(await self._state(), launch_options=new_opts, pending_confirm=pending_confirm)

    @rpc
    async def remove_manual(self, appid: int) -> dict:
        """OptiScaler from another install (a manual one) moved out of the game's folder into the plugin's data, so FSR
        4.1 Lite can be installed. Nothing is deleted: the result says where the files went."""
        async with self.lock:
            game = self._game(appid)
            if not game:
                return dk_rpc.fail(_tr(
                    "游戏库扫描中未找到此游戏，请先重新扫描游戏库。",
                    "Game not found in the library scan. Rescan library first.",
                ), await self._state())
            if (self.registry.get(str(appid)) or {}).get("proxy"):
                return dk_rpc.fail(_tr(
                    "此游戏已由本插件安装 FSR 4.1 Lite，请直接点击卸载。",
                    "This game was set up by this plugin—use Uninstall instead.",
                ), await self._state())
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = os.path.join(_data_dir(), "old-optiscaler", f"{appid}-{stamp}")
            try:
                moved = await asyncio.to_thread(ds4_opti.remove_manual, game["exe_dir"], backup)
            except ds4_opti.InstallError as e:
                return dk_rpc.fail(str(e), await self._state())
            game["manual_optiscaler"] = await asyncio.to_thread(ds4_opti._manual_optiscaler, game["exe_dir"])
            decky.logger.info(f"{appid}: moved a manual OptiScaler ({', '.join(moved)}) to {backup}")
            return dk_rpc.ok(await self._state(), moved=moved, backup=backup)

    @rpc
    async def disable_game(self, appid: int, launch_options: str) -> dict:
        async with self.lock:
            try:
                restored, pending_confirm = await self._disable(appid, launch_options, staged=True)
            except (ds4_opti.InstallError, ds4_native_vk.NativeInstallError) as e:
                return dk_rpc.fail(str(e), await self._state(), launch_options=launch_options)
            return dk_rpc.ok(await self._state(), launch_options=restored, pending_confirm=pending_confirm)

    @rpc
    async def confirm_disable_game(self, appid: int, verified_launch_options: str) -> dict:
        """Phase 2 of staged uninstall: finalize and delete the game's registry record ONLY after the frontend
        saved Steam launch options and confirmed readback matches the expected restored value."""
        async with self.lock:
            key = str(appid)
            entry = self.registry.get(key)
            if not entry:
                return dk_rpc.ok(await self._state())
            if not entry.get("pending_uninstall") or not entry.get("files_cleaned"):
                return dk_rpc.fail(_tr(
                    "当前游戏未处于待确认清理状态，已保留安装记录。",
                    "Game is not awaiting uninstall confirmation; kept setup record.",
                ), await self._state())
            expected = entry.get("pending_launch_options", "")
            if (verified_launch_options or "").strip() != (expected or "").strip():
                return dk_rpc.fail(_tr(
                    "Steam 启动选项回读与预期不一致，已保留待清理记录，请重试。",
                    "Steam launch options readback did not match expected value; kept pending cleanup record for retry.",
                ), await self._state())
            del self.registry[key]
            await asyncio.to_thread(self._save_registry)
            self._event(f"confirmed uninstall {appid}")
            return dk_rpc.ok(await self._state())

    @rpc
    async def set_setting(self, key: str, value) -> dict:
        ok = key in DEFAULT_SETTINGS and (isinstance(value, bool) if isinstance(DEFAULT_SETTINGS[key], bool)
                                          else value in CHOICES.get(key, ()))
        if not ok:
            return dk_rpc.fail(_tr("未知设置项。", "Unknown setting."), await self._state())
        failed = []
        async with self.lock:
            self.settings[key] = value
            await asyncio.to_thread(dk_fs.write_json, self.settings_path, self.settings)
            if key == "language":
                self._apply_lang()
            elif key == "freeze_catcher":
                self._sync_freeze_task()
            elif key not in NOT_INI:
                for k, entry in list(self.registry.items()):
                    if _is_active_opti(entry):
                        aid = int(k) if k.isdigit() else None
                        gname = (self._game(aid) or {}).get("name", "") if aid is not None else ""
                        try:
                            await asyncio.to_thread(ds4_opti.apply_settings, entry["exe_dir"],
                                                    self._settings_for_ini(entry.get("height"), k), gname or None)
                        except (OSError, ds4_opti.InstallError) as e:
                            decky.logger.warning(f"set_setting({key}) failed in {entry['exe_dir']} ({dk_fs.shown(e)})")
                            failed.append(f"{gname or k}: {dk_fs.shown(e)}")
        if failed:
            return dk_rpc.fail(_tr(
                f"设置已保存，但有 {len(failed)} 款游戏的 OptiScaler.ini 写入失败（{failed[0]}）。",
                f"Setting saved, but failed to update OptiScaler.ini for {len(failed)} game(s) ({failed[0]}).",
            ), await self._state())
        return dk_rpc.ok(await self._state())

    @rpc
    async def set_sharpness(self, appid: int, value=None) -> dict:
        """One game's sharpness: a number from 0 to 1, or None for the game's own. Written into its OptiScaler.ini
        right away; OptiScaler reads it when the game starts."""
        if value is not None and ds4_opti.clean_sharpness(value) is None:
            return dk_rpc.fail(_tr("无效的锐化值。", "Invalid sharpness value."), await self._state())
        async with self.lock:
            key = str(appid)
            game = self._game(appid)
            entry = self.registry.get(key, {})
            if (game and game.get("mode") == "native_vk") or _is_native_entry(entry):
                return dk_rpc.fail(_tr(
                    "原生 Linux Vulkan 游戏不使用 OptiScaler 锐化配置。",
                    "Native Linux Vulkan games do not use OptiScaler sharpness settings.",
                ), await self._state())
            if value is None:
                self.sharpness.pop(key, None)
            else:
                self.sharpness[key] = ds4_opti.clean_sharpness(value)
            await asyncio.to_thread(dk_fs.write_json, self.sharpness_path, self.sharpness)
            if _is_active_opti(entry):
                try:
                    await asyncio.to_thread(ds4_opti.apply_settings, entry["exe_dir"],
                                            self._settings_for_ini(entry.get("height"), key),
                                            (game or {}).get("name", "") or None)
                except (OSError, ds4_opti.InstallError) as e:
                    return dk_rpc.fail(_tr(
                        f"无法修改游戏设置（{dk_fs.shown(e)}）。",
                        f"Could not update game settings ({dk_fs.shown(e)}).",
                    ), await self._state())
        return dk_rpc.ok(await self._state())

    def _compat_pfx(self, game):
        """Locate the Proton pfx directory for game across its Steam library and default Steam root."""
        if not game:
            return ""
        root = game.get("install_dir", "")
        libs = []
        if "/steamapps/" in root:
            libs.append(root.split("/steamapps/")[0])
        libs.append(_steam_root())
        for lib in dict.fromkeys(libs):
            pfx = os.path.join(lib, "steamapps", "compatdata", str(game["appid"]), "pfx")
            if os.path.isdir(pfx):
                return pfx
        return ""

    @rpc
    async def set_ue_dx11_fix(self, appid: int, enabled: bool) -> dict:
        """One-click toggle for UE4/UE5 DX11 Engine.ini DilateMotionVectors=0 fix (backs up before edit, restores cleanly)."""
        if not isinstance(enabled, bool):
            return dk_rpc.fail(_tr("无效的开关值。", "Invalid toggle value."), await self._state())
        async with self.lock:
            key = str(appid)
            game = self._game(appid)
            entry = self.registry.get(key, {})
            if (game and game.get("mode") == "native_vk") or _is_native_entry(entry):
                return dk_rpc.fail(_tr(
                    "原生 Linux Vulkan 游戏不使用 UE Engine.ini 配置。",
                    "Native Linux Vulkan games do not use UE Engine.ini.",
                ), await self._state())
            if enabled and entry.get("pending_uninstall"):
                return dk_rpc.fail(_pending_uninstall_err(), await self._state())
            if enabled and not _is_active_opti(entry):
                return dk_rpc.fail(_tr(
                    "请先为此游戏开启 FSR 4.1 Lite，再启用 UE 防闪烁修复。",
                    "Enable FSR 4.1 Lite for this game before turning on the UE shimmer fix.",
                ), await self._state())
            if not enabled:
                recs = self.ue_dx11_fixes.get(key)
                if recs:
                    backup_dir = os.path.join(_data_dir(), "ue_backups", key)
                    try:
                        ue_res = await asyncio.to_thread(ds4_opti.restore_ue_dx11_fix, recs)
                    except OSError as e:
                        return dk_rpc.fail(_tr(
                            f"无法还原 Engine.ini（{dk_fs.shown(e)}），已保留记录以便重试。",
                            f"Could not restore Engine.ini ({dk_fs.shown(e)}). Kept record so you can retry.",
                        ), await self._state())
                    if ue_res["remaining"]:
                        self.ue_dx11_fixes[key] = ue_res["remaining"]
                        await asyncio.to_thread(ds4_opti.write_ue_journal, backup_dir, ue_res["remaining"])
                        await asyncio.to_thread(dk_fs.write_json, self.ue_dx11_path, self.ue_dx11_fixes)
                        err_txt = "; ".join(ue_res["errors"]) or _tr("备份缺失或写入失败", "backup missing or write failed")
                        return dk_rpc.fail(_tr(
                            f"Engine.ini 还原未完成（{err_txt}），已保留记录以便检查后重试。",
                            f"Engine.ini restore incomplete ({err_txt}). Kept record so you can retry.",
                        ), await self._state())
                    del self.ue_dx11_fixes[key]
                    await asyncio.to_thread(ds4_opti.write_ue_journal, backup_dir, [])
                    await asyncio.to_thread(dk_fs.write_json, self.ue_dx11_path, self.ue_dx11_fixes)
                return dk_rpc.ok(await self._state())
            pfx = self._compat_pfx(game)
            inis = await asyncio.to_thread(ds4_opti.find_ue_engine_inis, pfx) if pfx else []
            if not inis:
                return dk_rpc.fail(_tr(
                    "未在 Proton 前缀中找到 UE Engine.ini，请先启动游戏进入主菜单一次后再试。",
                    "No UE Engine.ini found in this game's Proton prefix. Launch the game to its main menu once, then try again.",
                ), await self._state())
            backup_dir = os.path.join(_data_dir(), "ue_backups", key)

            def _persist_ue(recs_now):
                if recs_now:
                    self.ue_dx11_fixes[key] = list(recs_now)
                else:
                    self.ue_dx11_fixes.pop(key, None)
                dk_fs.write_json(self.ue_dx11_path, self.ue_dx11_fixes)

            try:
                recs = await asyncio.to_thread(
                    ds4_opti.apply_ue_dx11_fix, inis, backup_dir, self.ue_dx11_fixes.get(key), _persist_ue
                )
            except ds4_opti.InstallError as e:
                return dk_rpc.fail(str(e), await self._state())
            except OSError as e:
                return dk_rpc.fail(_tr(
                    f"无法写入 Engine.ini（{dk_fs.shown(e)}）。",
                    f"Could not update Engine.ini ({dk_fs.shown(e)}).",
                ), await self._state())
            self._event(f"ue_dx11_fix {appid}: patched {len(recs)} Engine.ini file(s)")
            return dk_rpc.ok(await self._state())

    @rpc
    async def set_overlay_menu(self, appid: int, enabled: bool) -> dict:
        """Toggle per-game OptiScaler in-game menu ([Menu] OverlayMenu=true|false) in OptiScaler.ini."""
        if not isinstance(enabled, bool):
            return dk_rpc.fail(_tr("无效的开关值。", "Invalid toggle value."), await self._state())
        async with self.lock:
            key = str(appid)
            game = self._game(appid)
            entry = self.registry.get(key, {})
            if (game and game.get("mode") == "native_vk") or _is_native_entry(entry):
                return dk_rpc.fail(_tr(
                    "原生 Linux Vulkan 游戏不使用 OptiScaler 菜单配置。",
                    "Native Linux Vulkan games do not use OptiScaler menu settings.",
                ), await self._state())
            self.overlay_menu[key] = enabled
            await asyncio.to_thread(dk_fs.write_json, self.overlay_menu_path, self.overlay_menu)
            if _is_active_opti(entry):
                try:
                    await asyncio.to_thread(ds4_opti.apply_settings, entry["exe_dir"],
                                            self._settings_for_ini(entry.get("height"), key),
                                            (game or {}).get("name", "") or None)
                except (OSError, ds4_opti.InstallError) as e:
                    return dk_rpc.fail(_tr(
                        f"无法修改游戏设置（{dk_fs.shown(e)}）。",
                        f"Could not update game settings ({dk_fs.shown(e)}).",
                    ), await self._state())
        return dk_rpc.ok(await self._state())

    @rpc
    async def set_non_linear(self, appid: int, enabled: bool) -> dict:
        """Toggle per-game FSR 4 Non-Linear Color Space anti-flicker setting (sRGB / PQ / ColorSpace) in OptiScaler.ini."""
        if not isinstance(enabled, bool):
            return dk_rpc.fail(_tr("无效的开关值。", "Invalid toggle value."), await self._state())
        async with self.lock:
            key = str(appid)
            game = self._game(appid)
            entry = self.registry.get(key, {})
            if (game and game.get("mode") == "native_vk") or _is_native_entry(entry):
                return dk_rpc.fail(_tr(
                    "原生 Linux Vulkan 游戏不使用 OptiScaler 色彩空间配置。",
                    "Native Linux Vulkan games do not use OptiScaler color space settings.",
                ), await self._state())
            self.nonlinear[key] = enabled
            await asyncio.to_thread(dk_fs.write_json, self.nonlinear_path, self.nonlinear)
            if _is_active_opti(entry):
                try:
                    await asyncio.to_thread(ds4_opti.apply_settings, entry["exe_dir"],
                                            self._settings_for_ini(entry.get("height"), key),
                                            (game or {}).get("name", "") or None)
                except (OSError, ds4_opti.InstallError) as e:
                    return dk_rpc.fail(_tr(
                        f"无法修改游戏设置（{dk_fs.shown(e)}）。",
                        f"Could not update game settings ({dk_fs.shown(e)}).",
                    ), await self._state())
        return dk_rpc.ok(await self._state())

    @rpc
    async def set_unity_bridge(self, appid: int, enabled: bool) -> dict:
        """Toggle experimental UnityUpscalerBridge (.asi) per Unity game. Works both before and after install."""
        if not isinstance(enabled, bool):
            return dk_rpc.fail(_tr("无效的开关值。", "Invalid toggle value."), await self._state())
        game = self._game(appid)
        if not game or not game.get("unity"):
            return dk_rpc.fail(_tr(
                "此游戏不是受支持的 64 位 Unity 2019.4+ 游戏。",
                "This game is not an eligible 64-bit Unity 2019.4+ title.",
            ), await self._state())
        data = _data_dir()
        entry = self.registry.get(str(appid), {})
        if entry.get("pending_uninstall"):
            return dk_rpc.fail(_pending_uninstall_err(), await self._state())
        ub_asi = ub_ini = ub_tag = None
        if enabled and _is_active_opti(entry):
            try:
                ub_asi, ub_ini = await asyncio.to_thread(ds4_assets.fetch_unity_bridge, data)
                ub_tag = await asyncio.to_thread(ds4_assets.unity_bridge_build, data) or ds4_assets.UNITY_BRIDGE["tag"]
            except (dk_net.NetError, OSError, RuntimeError) as e:
                return dk_rpc.fail(_tr(
                    f"无法下载 UnityUpscalerBridge（{e}）。",
                    f"Could not download UnityUpscalerBridge ({e}).",
                ), await self._state())
        for _attempt in range(2):
            need_fetch = False
            async with self.lock:
                key = str(appid)
                game = self._game(appid)
                if not game or not game.get("unity"):
                    return dk_rpc.fail(_tr(
                        "此游戏不是受支持的 64 位 Unity 2019.4+ 游戏。",
                        "This game is not an eligible 64-bit Unity 2019.4+ title.",
                    ), await self._state())
                entry = self.registry.get(key)
                if entry and entry.get("pending_uninstall"):
                    return dk_rpc.fail(_pending_uninstall_err(), await self._state())
                _cur_en, cur_ft = self._unity_pref(appid, game)
                if _is_active_opti(entry):
                    if enabled and not (ub_asi and ub_tag):
                        cand_asi = ds4_assets.unity_bridge_path(data)
                        cand_tag = ds4_assets.unity_bridge_build(data)
                        if cand_tag and os.path.isfile(cand_asi):
                            ub_asi = cand_asi
                            ub_ini = ds4_assets.unity_bridge_ini_path(data)
                            ub_tag = cand_tag
                        else:
                            need_fetch = True
                    if not need_fetch:
                        try:
                            if enabled and ub_asi and ub_tag:
                                await asyncio.to_thread(
                                    ds4_opti.add_unity_bridge, entry["exe_dir"], ub_asi,
                                    ub_ini if ub_ini and os.path.isfile(ub_ini) else None, ub_tag, cur_ft)
                                entry["unity_bridge"] = True
                                entry["unity_force_taa"] = cur_ft
                            elif not enabled:
                                await asyncio.to_thread(ds4_opti.remove_unity_bridge, entry["exe_dir"])
                                entry["unity_bridge"] = False
                                entry["unity_force_taa"] = False
                            await asyncio.to_thread(self._save_registry)
                        except ds4_opti.InstallError as e:
                            return dk_rpc.fail(str(e), await self._state())
                        except OSError as e:
                            return dk_rpc.fail(_tr(
                                f"无法更新 Unity 桥接配置（{dk_fs.shown(e)}）。",
                                f"Could not update Unity Bridge files ({dk_fs.shown(e)}).",
                            ), await self._state())
                if not need_fetch:
                    self.unity_prefs[key] = {"enabled": enabled, "force_taa": cur_ft}
                    await asyncio.to_thread(dk_fs.write_json, self.unity_path, self.unity_prefs)
                    return dk_rpc.ok(await self._state())
            # Game finished installing while we awaited self.lock: fetch UnityUpscalerBridge outside lock and retry.
            try:
                ub_asi, ub_ini = await asyncio.to_thread(ds4_assets.fetch_unity_bridge, data)
                ub_tag = await asyncio.to_thread(ds4_assets.unity_bridge_build, data) or ds4_assets.UNITY_BRIDGE["tag"]
            except (dk_net.NetError, OSError, RuntimeError) as e:
                return dk_rpc.fail(_tr(
                    f"无法下载 UnityUpscalerBridge（{e}）。",
                    f"Could not download UnityUpscalerBridge ({e}).",
                ), await self._state())
        return dk_rpc.ok(await self._state())

    @rpc
    async def set_unity_force_taa(self, appid: int, enabled: bool) -> dict:
        """Toggle ForceTaa in UnityUpscalerBridge.ini for one 64-bit Unity game."""
        if not isinstance(enabled, bool):
            return dk_rpc.fail(_tr("无效的开关值。", "Invalid toggle value."), await self._state())
        game = self._game(appid)
        if not game or not game.get("unity"):
            return dk_rpc.fail(_tr(
                "此游戏不是受支持的 64 位 Unity 2019.4+ 游戏。",
                "This game is not an eligible 64-bit Unity 2019.4+ title.",
            ), await self._state())
        async with self.lock:
            key = str(appid)
            cur_en, _cur_ft = self._unity_pref(appid, game)
            self.unity_prefs[key] = {"enabled": cur_en, "force_taa": enabled}
            await asyncio.to_thread(dk_fs.write_json, self.unity_path, self.unity_prefs)
            entry = self.registry.get(key)
            if _is_active_opti(entry) and entry.get("unity_bridge"):
                try:
                    await asyncio.to_thread(ds4_opti.set_unity_bridge_ini, entry["exe_dir"], enabled)
                    entry["unity_force_taa"] = enabled
                    await asyncio.to_thread(self._save_registry)
                except (OSError, ds4_opti.InstallError) as e:
                    return dk_rpc.fail(
                        str(e) if isinstance(e, ds4_opti.InstallError) else _tr(
                            f"无法写入 UnityUpscalerBridge.ini（{dk_fs.shown(e)}）。",
                            f"Could not update UnityUpscalerBridge.ini ({dk_fs.shown(e)}).",
                        ),
                        await self._state(),
                    )
        return dk_rpc.ok(await self._state())

    # ---- sessions ----

    async def _resolve(self, appid):
        """The game behind a running app id: itself when the scan knows it, else the non-Steam shortcut whose exe is
        running (remembered for the rest of the session, so the end of it maps the same way)."""
        if appid in self.aliases:
            return self.aliases[appid]
        if self._game(appid) or str(appid) in self.registry:
            return appid
        for g in self.games:
            if not g["nonsteam"]:
                continue
            target_exe = os.path.join(g["exe_dir"], g["exe_name"])
            launch_exe = g.get("launch_exe") or target_exe
            if g.get("mode") == "native_vk":
                running = await asyncio.to_thread(ds4_native_vk.process_running, launch_exe)
            else:
                running = await asyncio.to_thread(ds4_opti.exe_running, target_exe)
                if not running and os.path.normpath(launch_exe) != os.path.normpath(target_exe):
                    running = await asyncio.to_thread(ds4_opti.exe_running, launch_exe)
            if running:
                real_id = g["appid"]
                self.aliases[appid] = real_id
                # If session_started() ran before Proton spawned the game exe, migrate self.sessions[appid] -> real_id
                if appid != real_id and appid in self.sessions:
                    started_ts = self.sessions.pop(appid)
                    self.sessions.setdefault(real_id, started_ts)
                    ent = self.registry.get(str(real_id))
                    if _is_active_native(ent):
                        log_path = ent.get("log_path", "")
                        saved_off = ent.get("log_offset", 0)
                        try:
                            cur_size = os.path.getsize(log_path) if log_path and os.path.isfile(log_path) else 0
                        except OSError:
                            cur_size = 0
                        self.native_offsets.setdefault(real_id, saved_off if 0 <= saved_off <= cur_size else 0)
                    elif _is_active_opti(ent):
                        self._session_event.set()
                        if ent.get("verdict") != "lite" and real_id not in self._watchers:
                            self._watchers[real_id] = asyncio.create_task(self._watch_exe(real_id, self.sessions[real_id]))
                decky.logger.info(f"app {appid} is the non-Steam shortcut {real_id} ({g['name']})")
                return real_id
        return appid

    @rpc
    async def resolve_running(self, appid: int) -> dict:
        """For Now playing: the game in the library list that the running app id is (see _resolve)."""
        return dk_rpc.ok(appid=await self._resolve(appid))

    @rpc
    async def session_started(self, appid: int) -> dict:
        # Every game's start is kept: setting a game up while it runs needs a restart, and the panel says so.
        appid = await self._resolve(appid)
        self.sessions[appid] = time.time()
        self._event(f"game {appid} started")
        entry = self.registry.get(str(appid))
        game_name = (self._game(appid) or {}).get("name", "")
        toast = bool(self.settings.get("session_toast", True))
        if _is_active_native(entry):
            log_path = entry.get("log_path", "")
            if log_path:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
            saved_off = entry.get("log_offset", 0)
            try:
                cur_size = os.path.getsize(log_path) if log_path and os.path.isfile(log_path) else 0
            except OSError:
                cur_size = 0
            self.native_offsets[appid] = saved_off if 0 <= saved_off <= cur_size else 0
            return dk_rpc.ok(managed=True, appid=appid, name=game_name, session_toast=toast)
        if _is_active_opti(entry):
            self._session_event.set()
            if entry.get("verdict") != "lite" and appid not in self._watchers:
                self._watchers[appid] = asyncio.create_task(self._watch_exe(appid, self.sessions[appid]))
            async with self.lock:  # a game update since the last check removed OptiScaler: put back, and say to restart
                await self._repair(appid, entry, running=True)
        return dk_rpc.ok(managed=_is_active_opti(entry), appid=appid, name=game_name, session_toast=toast)

    @rpc
    async def live_status(self, appid: int) -> dict:
        """The running game's status right now, for the Now playing card:
        active: this session's log shows the Lite model; restart: set up after the game started;
        starting: running, no answer yet; inactive: running and log says Lite isn't on (with why);
        idle: the game isn't running (the card shows the last session instead)."""
        appid = await self._resolve(appid)
        started = self.sessions.get(appid)
        entry = self.registry.get(str(appid))
        if not started:
            return dk_rpc.ok(status="idle")
        if _is_active_native(entry):
            if entry.get("installed_at", 0) > started:
                return dk_rpc.ok(status="restart", detail=_tr(
                    "已于本次运行期间安装，请重启游戏使原生 FSR 4.1.2 生效。",
                    "Installed during this session—restart the game for native FSR 4.1.2 to load.",
                ))
            off = self.native_offsets.get(appid, entry.get("log_offset", 0))
            res = await asyncio.to_thread(
                ds4_native_vk.evaluate_session, entry, _home(), off, started, entry.get("launch_applied", ""), True)
            if res["verdict"] == "lite":
                return dk_rpc.ok(status="active", detail=res["detail"], telemetry=res.get("telemetry"))
            if res["verdict"] == "paused":
                return dk_rpc.ok(status="paused", detail=res["detail"])
            if res["verdict"] == "waiting" and time.time() - started < 60:
                return dk_rpc.ok(status="starting", detail=_tr(
                    "正在等待游戏启用原生 FSR 4.1.2…",
                    "Waiting for the game to start native FSR 4.1.2…",
                ))
            return dk_rpc.ok(status="inactive", detail=res["detail"])
        if not _is_active_opti(entry):
            return dk_rpc.ok(status="off")
        if entry.get("installed_at", 0) > started:
            return dk_rpc.ok(status="restart", detail=_tr(
                "已于本次运行期间安装，请重启游戏使 OptiScaler 生效。",
                "Installed during this session—restart the game for OptiScaler to load.",
            ))
        game = self._game(appid)
        if game and self._elsewhere(game, entry):
            return dk_rpc.ok(status="inactive", detail=ds4_opti.elsewhere_text())
        exe_dir = entry["exe_dir"]
        mtime, live_v, detail, _summ = await asyncio.to_thread(ds4_opti.live_log_status, exe_dir)
        if mtime < started - 2:
            waited = time.time() - started
            return dk_rpc.ok(status="inactive" if waited > 90 else "starting",
                             detail=_tr(
                                 "OptiScaler 尚未加载，退出后插件将检查代理配置。",
                                 "OptiScaler has not loaded yet; the plugin will check loader settings after exit.",
                             ) if waited > 90 else _tr("正在等待游戏启动超分器…", "Waiting for the game's upscaler…"))
        if live_v == "active":
            tel = await asyncio.to_thread(ds4_opti.live_telemetry, exe_dir)
            return dk_rpc.ok(status="active", detail=detail, telemetry=tel)
        if live_v == "paused":
            return dk_rpc.ok(status="paused", detail=detail)
        if live_v == "waiting" and time.time() - started < 120:
            return dk_rpc.ok(status="starting", detail=_tr("正在等待游戏启动超分器…", "Waiting for the game's upscaler…"))
        return dk_rpc.ok(status="inactive", detail=detail)

    @rpc
    async def session_check(self, appid: int) -> dict:
        """While the game runs: whether this session's log already shows the Lite model, with what it runs
        (summary: input, render and output resolution, mode), checked until it does, however late in the session.
        hint: once the game has run 90 seconds without Lite, why (pick an upscaler, the FSR 4 file, ...)."""
        appid = await self._resolve(appid)
        entry = self.registry.get(str(appid))
        started = self.sessions.get(appid)
        if _is_active_native(entry):
            if not started or entry.get("installed_at", 0) > started:
                return dk_rpc.ok(lite=False, done=True)
            waited = time.time() - started
            off = self.native_offsets.get(appid, entry.get("log_offset", 0))
            res = await asyncio.to_thread(
                ds4_native_vk.evaluate_session, entry, _home(), off, started, entry.get("launch_applied", ""))
            if res["verdict"] == "lite":
                return dk_rpc.ok(lite=True, done=False, summary=res["summary"], minutes=int(waited // 60))
            return dk_rpc.ok(lite=False, done=False, hint=res["detail"] if waited > 90 and res["verdict"] != "fsr4" else "")
        if not _is_active_opti(entry) or not started or entry.get("installed_at", 0) > started:
            return dk_rpc.ok(lite=False, done=True)
        waited = time.time() - started
        mtime, verdict, detail, is_lite, summ = await asyncio.to_thread(ds4_opti.log_status, entry["exe_dir"])
        if mtime < started - 2:
            return dk_rpc.ok(lite=False, done=False, hint=_tr(
                "OptiScaler 尚未加载，退出后插件将检查代理配置。",
                "OptiScaler has not loaded yet; the plugin will check loader settings after exit.",
            ) if waited > 90 else "")
        if is_lite:
            return dk_rpc.ok(lite=True, done=False, summary=summ, minutes=int(waited // 60))
        return dk_rpc.ok(lite=False, done=False, hint=detail if waited > 90 and verdict != "fsr4" else "")

    @rpc
    async def session_ended(self, appid: int, launch_options: str | None = "") -> dict:
        raw_appid = appid
        appid = self.aliases.pop(raw_appid, raw_appid)
        self._event(f"game {appid} ended")
        options_ok = launch_options is not None
        opts = launch_options or ""
        key = str(appid)
        async with self.lock:
            entry = self.registry.get(key)
            started = self.sessions.pop(appid, None)
            raw_started = self.sessions.pop(raw_appid, None) if raw_appid != appid else None
            if started is None:
                started = raw_started
            if not any(_is_active_opti(self.registry.get(str(a))) for a in self.sessions):
                self._session_event.clear()
            if _is_active_native(entry):
                off = self.native_offsets.pop(appid, entry.get("log_offset", 0))
                if started and entry.get("installed_at", 0) > started:
                    return dk_rpc.ok(managed=True, verdict="unplayed", detail=_tr(
                        "已于本次运行期间安装，下次启动生效。",
                        "Installed during this session; takes effect on next launch.",
                    ))
                res = await asyncio.to_thread(
                    ds4_native_vk.evaluate_session, entry, _home(), off,
                    started or entry.get("installed_at", 0),
                    opts if options_ok else entry.get("launch_applied", ""))
                entry["verdict"], entry["detail"] = res["verdict"], res["detail"]
                trimmed = await asyncio.to_thread(ds4_native_vk.trim_log_if_huge, entry.get("log_path", ""))
                entry["log_offset"] = 0 if trimmed else res["log_offset"]
                await asyncio.to_thread(self._save_registry)
                return dk_rpc.ok(managed=True, verdict=res["verdict"], detail=res["detail"])
            if not _is_active_opti(entry):
                return dk_rpc.ok(managed=False)
            if options_ok:
                moved = await self._move_to_real_exe(appid, entry, opts, started)
                if moved:
                    return dk_rpc.ok(**moved)
            if started and entry.get("installed_at", 0) > started:
                # set up during this session: OptiScaler couldn't load yet, so nothing is judged
                return dk_rpc.ok(managed=True, verdict="unplayed", detail=_tr(
                    "已于本次运行期间安装，下次启动生效。",
                    "Installed during this session; takes effect on next launch.",
                ))
            exe_dir = entry["exe_dir"]
            fresh = ds4_opti.log_time(exe_dir) >= (started or entry.get("installed_at", 0)) - 2
            log = await asyncio.to_thread(ds4_opti.read_log, exe_dir) if fresh else ""
            verdict, detail = ds4_opti.verdict(log)
            game = self._game(appid)
            exe_key = (game or {}).get("exe_name", "").lower()
            if verdict == "none" and started:
                # OptiScaler didn't load. Keep the current loader when our launch option wasn't used, when this loader
                # already worked before, or when this game has a pinned LOADER_RULES proxy (e.g. RDR2 -> winmm.dll)
                # so a launcher-stage exit never switches RDR2 onto unstable dxgi.dll.
                pinned = ds4_opti.LOADER_RULES.get(exe_key) == entry["proxy"]
                skipped = (
                    ds4_opti.skipped_no_override_text() if (options_ok and not ds4_opti.has_override(opts, entry["proxy"]))
                    else ds4_opti.skipped_proven_text() if entry.get("loaded") or self.loaders.get(exe_key) == entry["proxy"]
                    else _tr(
                        f"本次 OptiScaler 未加载（可能是在启动器阶段退出）。该游戏固定使用 {entry['proxy']}，已保留原配置，请正常进入游戏后再试。",
                        f"OptiScaler did not load (possibly exited at the launcher). This game is pinned to {entry['proxy']}, so your setup was kept.",
                    ) if pinned else ""
                )
                if skipped:
                    entry["detail"] = skipped
                    self._event(f"game {appid}: OptiScaler didn't load, setup kept ({entry['proxy']})")
                    await asyncio.to_thread(self._save_registry)
                    return dk_rpc.ok(managed=True, verdict=entry.get("verdict", "unplayed"), detail=skipped)
            if verdict != "none":
                entry["loaded"] = True  # OptiScaler loaded under this name in this game: never moved off it again
            entry["verdict"], entry["detail"] = verdict, detail
            height = ds4_opti.display_height(log) if log else None
            if height and height != entry.get("height"):
                entry["height"] = height  # the overlay is sized for what the game really draws at
                try:
                    await asyncio.to_thread(ds4_opti.apply_settings, exe_dir, self._settings_for_ini(height, appid),
                                            (game or {}).get("name", "") or None)
                except OSError as e:
                    decky.logger.warning(f"session_ended height refresh failed in {exe_dir} ({dk_fs.shown(e)})")
            result = {"managed": True, "verdict": verdict, "detail": detail}
            if options_ok:
                off = await self._quick_exit(appid, entry, verdict, fresh, started, opts, game)
                if off:
                    await asyncio.to_thread(self._save_registry)
                    return dk_rpc.ok(**off)
            if verdict != "none" and exe_key and self.loaders.get(exe_key) != entry["proxy"]:
                self.loaders[exe_key] = entry["proxy"]  # OptiScaler loaded under this name: remember it
                await asyncio.to_thread(dk_fs.write_json, self.loaders_path, self.loaders)
            # OptiScaler loaded but looked for AMD's FSR 4 file in another folder (its DllPath, the folder Steam starts
            # some games in): the files go there too, and the next session can run Lite
            if detail in (ds4_opti.NO_FSR4_FILE, ds4_opti.NO_FSR4_FILE_EN) and game:
                target = ds4_opti.local_dir(game["install_dir"], ds4_opti.logged_dll_dir(log))
                copied_extra = False
                if target and os.path.normpath(target) != os.path.normpath(exe_dir):
                    try:
                        copied_extra = await asyncio.to_thread(
                            ds4_opti.add_fsr4_copy, exe_dir, target, ds4_assets.fsr4_paths(_data_dir()),
                            game["install_dir"])
                    except (OSError, ds4_opti.InstallError) as e:
                        decky.logger.warning(f"{appid}: add_fsr4_copy failed ({e})")
                if copied_extra:
                    where = os.path.relpath(target, game["install_dir"]).replace(os.sep, "/")
                    detail = _tr(
                        f"已同步将 AMD FSR 4 文件补放到 {where}，请再次启动游戏。",
                        f"Copied AMD FSR 4 files into {where} as well. Launch the game once more.",
                    )
                    entry["verdict"], entry["detail"] = "unplayed", detail
                    result.update(verdict="unplayed", detail=detail, retry=entry["proxy"],
                                  **({"launch_options": opts} if options_ok else {}))
                    decky.logger.info(f"{appid}: FSR 4 files added to {target}")
            # OptiScaler never loaded: the game skipped that file name. Next name, like the widget's game watcher.
            if verdict == "none" and started and options_ok:
                ref = ds4_assets.reframework_path(_data_dir()) if entry.get("reframework") else None
                nxt = game and ds4_opti.pick_proxy(
                    exe_dir, game["exe_name"],
                    list(entry.get("tried", [])) + [entry["proxy"]] + sorted(_non_native_proxies(opts)),
                    game_name=game["name"],
                )
                if nxt:
                    try:
                        restored = await self._disable(appid, opts, keep_retry=True)
                    except ds4_opti.InstallError as e:
                        decky.logger.warning(f"{appid}: proxy retry disable failed ({e})")
                        entry["detail"] = str(e)
                        result["detail"] = str(e)
                        await asyncio.to_thread(self._save_registry)
                        return dk_rpc.ok(**result)
                    self.registry[key]["next_proxy"] = nxt
                    try:
                        manifest = await asyncio.to_thread(
                            ds4_opti.install, exe_dir, game["exe_name"], ds4_assets.package_dir(_data_dir()),
                            ds4_assets.fsr4_paths(_data_dir()), self._settings_for_ini(appid=appid), nxt,
                            game["upscalers"], None, ref if ref and os.path.isfile(ref) else None, **self._builds(),
                            game_name=game["name"])
                    except ds4_opti.InstallError as e:
                        needs_sync = restored != opts
                        if needs_sync:
                            self.registry[key]["pending_launch_sync"] = True
                            self.registry[key]["pending_launch_options"] = restored
                            self.registry[key]["pending_launch_reason"] = "turned_off"
                        await asyncio.to_thread(self._save_registry)
                        return dk_rpc.ok(managed=True, verdict="none", detail=str(e),
                                         launch_options=restored, pending_confirm=needs_sync)
                    await self._add_optipatcher(game, exe_dir)
                    ub_ok = False
                    if entry.get("unity_bridge"):
                        ub_asi = ds4_assets.unity_bridge_path(_data_dir())
                        ub_ini = ds4_assets.unity_bridge_ini_path(_data_dir())
                        ub_tag = ds4_assets.unity_bridge_build(_data_dir()) or ds4_assets.UNITY_BRIDGE["tag"]
                        if os.path.isfile(ub_asi):
                            try:
                                await asyncio.to_thread(
                                    ds4_opti.add_unity_bridge, exe_dir, ub_asi,
                                    ub_ini if os.path.isfile(ub_ini) else None, ub_tag,
                                    bool(entry.get("unity_force_taa")),
                                )
                                ub_ok = True
                            except (OSError, ds4_opti.InstallError):
                                pass
                    story_mode = entry.get("story_mode", False)
                    added_args = list(entry.get("added_args", []))
                    replaced_args = list(entry.get("replaced_args", []))
                    new = _with_overrides(restored, manifest, story_mode, added_args)
                    self.registry[key] = {"exe_dir": exe_dir, "proxy": manifest["proxy"],
                                          "tried": sorted(set(self.registry[key].get("tried", [])) |
                                                          {manifest["proxy"]}),
                                          "reframework": bool(manifest.get("reframework")), "story_mode": story_mode,
                                          "added_overrides": _compute_added_overrides(entry.get("launch_original"), manifest,
                                                                                      self.registry[key].get("added_overrides")),
                                          "added_args": added_args, "replaced_args": replaced_args,
                                          "unity_bridge": ub_ok,
                                          "unity_force_taa": bool(entry.get("unity_force_taa")) if ub_ok else False,
                                          "launch_original": entry.get("launch_original"), "launch_applied": new,
                                          "pending_launch_sync": new != opts,
                                          "pending_launch_options": new if new != opts else "",
                                          "pending_launch_reason": "retry" if new != opts else "",
                                          "installed_at": time.time(), "verdict": "unplayed",
                                          "detail": _tr(
                                              f"已改用 {manifest['proxy']}，请再次启动游戏。",
                                              f"Switched loader to {manifest['proxy']}. Launch the game once more.",
                                          )}
                    result.update(retry=manifest["proxy"], launch_options=new,
                                  pending_confirm=new != opts,
                                  detail=_tr(
                                      f"使用 {entry['proxy']} 未能加载，已自动切换为 {manifest['proxy']}，请再进一次游戏。",
                                      f"OptiScaler did not load as {entry['proxy']}; switched to {manifest['proxy']}. Launch once more.",
                                  ))
            await asyncio.to_thread(self._save_registry)
            return dk_rpc.ok(**result)

    async def _quick_exit(self, appid, entry, verdict, fresh, started, launch_options, game):
        """Crash protection: a game that closes within QUICK_EXIT seconds of starting, with OptiScaler loaded and Lite
        never running, QUICK_EXITS_OFF times in a row, gets FSR 4.1 Lite turned off (DOA6 Last Round and the Ubisoft
        Connect games closed at launch with OptiScaler loaded). The card says why until it's turned on again. Returns
        session_ended's answer when it turned the game off."""
        quick = bool(started) and fresh and verdict not in ("lite", "none") and time.time() - started < QUICK_EXIT
        if not quick:
            entry.pop("quick_exits", None)
            return None
        entry["quick_exits"] = entry.get("quick_exits", 0) + 1
        if entry["quick_exits"] < QUICK_EXITS_OFF:
            return None
        name = (game or {}).get("name", _tr("此游戏", "This game"))
        why = _tr(
            f"《{name}》开启 FSR 4.1 Lite 后连续 {QUICK_EXITS_OFF} 次启动即退出，已自动为您关闭保护。排除问题后可重新开启。",
            f"{name} exited right after launch {QUICK_EXITS_OFF} times in a row with FSR 4.1 Lite, so it was disabled automatically. You can re-enable it anytime.",
        )
        try:
            restored = await self._disable(appid, launch_options, keep_retry=True, restore_ue=True)
        except ds4_opti.InstallError as e:
            decky.logger.warning(f"{appid}: quick_exit auto-disable failed ({e})")
            entry["detail"] = str(e)
            return {"managed": True, "verdict": verdict, "detail": str(e)}
        self.registry[str(appid)]["turned_off"] = why
        needs_sync = restored != launch_options
        if needs_sync:
            self.registry[str(appid)]["pending_launch_sync"] = True
            self.registry[str(appid)]["pending_launch_options"] = restored
            self.registry[str(appid)]["pending_launch_reason"] = "turned_off"
        decky.logger.info(f"{appid}: closed at launch {QUICK_EXITS_OFF} times with OptiScaler loaded, turned off")
        return {"managed": True, "verdict": "off", "detail": why, "turned_off": True,
                "launch_options": restored, "pending_confirm": needs_sync}

    @rpc
    async def retry_launch_sync(self, appid: int, current_launch_options: str) -> dict:
        """Re-compute ONLY the plugin's delta against freshly read Steam launch options when retrying a failed
        enable, launch-arg toggle, auto-disable (turned_off), or proxy auto-retry launch-option save—strictly
        preserving any arguments or wrappers (-windowed, gamescope, mangohud, lsfg, etc.) the player added afterwards."""
        async with self.lock:
            key = str(appid)
            entry = self.registry.get(key)
            if not entry or entry.get("pending_uninstall") or not entry.get("pending_launch_sync"):
                return dk_rpc.ok(await self._state(), launch_options=current_launch_options, pending_confirm=False)
            cur = current_launch_options or ""
            orig = entry.get("launch_original")
            reason = entry.get("pending_launch_reason", "")
            arg_st = entry.get("pending_launch_arg_state")
            if reason == "launch_arg" and isinstance(arg_st, dict) and _is_active_opti(entry):
                target_arg = str(arg_st.get("arg") or "").lower()
                want_en = bool(arg_st.get("enabled"))
                removed_args = []
                if want_en:
                    computed, removed_args = ds4_opti.with_argument_diff(cur, target_arg, replace_conflicts=True)
                else:
                    computed = ds4_opti.without_argument(cur, target_arg)
                added = [a for a in entry.get("added_args", []) if a in ds4_opti.LAUNCH_ARG_CHOICES]
                replaced = list(entry.get("replaced_args", []))
                if want_en:
                    added = [a for a in added if a not in ds4_opti._MUTEX_ARG_GROUP]
                    for tok in removed_args:
                        if orig and ds4_opti.has_argument(orig, tok) and tok.lower() not in [r.lower() for r in replaced]:
                            replaced.append(tok)
                    replaced = [r for r in replaced if r.lower() != target_arg]
                    if not (orig and ds4_opti.has_argument(orig, target_arg)):
                        added.append(target_arg)
                else:
                    added = [a for a in added if a != target_arg]
                arg_st["added_args"] = added
                arg_st["replaced_args"] = replaced
            elif _is_active_native(entry):
                env_map = {}
                if entry.get("native_deploy") == "env" and entry.get("native_env_var") and entry.get("target_so"):
                    env_map[entry["native_env_var"]] = entry["target_so"]
                if entry.get("log_path"):
                    env_map[ds4_native_vk.LOG_ENV] = entry["log_path"]
                computed = ds4_native_vk.with_env_vars(cur, env_map) if env_map else cur
            elif reason == "turned_off" or not entry.get("proxy"):
                computed = _restore_opti_launch_options(entry, cur)
            else:
                # Active enable / proxy auto-retry / exe move: apply active proxy + REFramework + story_mode + args
                computed = _apply_active_opti_launch_sync(entry, cur, self._game(appid))
                if isinstance(arg_st, dict) and _is_active_opti(entry):
                    # Also re-apply any staged set_launch_arg toggle layered on top of an unconfirmed enable/retry
                    target_arg = str(arg_st.get("arg") or "").lower()
                    want_en = bool(arg_st.get("enabled"))
                    removed_args = []
                    if want_en:
                        computed, removed_args = ds4_opti.with_argument_diff(computed, target_arg, replace_conflicts=True)
                    else:
                        computed = ds4_opti.without_argument(computed, target_arg)
                    added = [a for a in entry.get("added_args", []) if a in ds4_opti.LAUNCH_ARG_CHOICES]
                    replaced = list(entry.get("replaced_args", []))
                    if want_en:
                        added = [a for a in added if a not in ds4_opti._MUTEX_ARG_GROUP]
                        for tok in removed_args:
                            if orig and ds4_opti.has_argument(orig, tok) and tok.lower() not in [r.lower() for r in replaced]:
                                replaced.append(tok)
                        replaced = [r for r in replaced if r.lower() != target_arg]
                        if not (orig and ds4_opti.has_argument(orig, target_arg)):
                            added.append(target_arg)
                    else:
                        added = [a for a in added if a != target_arg]
                    arg_st["added_args"] = added
                    arg_st["replaced_args"] = replaced
            if computed == cur:
                st_commit = entry.pop("pending_launch_arg_state", None)
                if isinstance(st_commit, dict) and _is_active_opti(entry):
                    if isinstance(st_commit.get("added_args"), list):
                        entry["added_args"] = list(st_commit["added_args"])
                    if isinstance(st_commit.get("replaced_args"), list):
                        entry["replaced_args"] = list(st_commit["replaced_args"])
                entry.pop("pending_launch_sync", None)
                entry.pop("pending_launch_options", None)
                entry.pop("pending_launch_reason", None)
                if _is_active_opti(entry) or _is_active_native(entry):
                    entry["launch_applied"] = computed
                await asyncio.to_thread(self._save_registry)
                return dk_rpc.ok(await self._state(), launch_options=computed, pending_confirm=False)
            entry["pending_launch_options"] = computed
            await asyncio.to_thread(self._save_registry)
            return dk_rpc.ok(await self._state(), launch_options=computed, pending_confirm=True)

    @rpc
    async def confirm_launch_options(self, appid: int, verified_launch_options: str) -> dict:
        """Confirm Steam saved & read back launch options for enable, launch-arg toggle, turned_off, or proxy retry."""
        async with self.lock:
            key = str(appid)
            entry = self.registry.get(key)
            if not entry or entry.get("pending_uninstall") or not entry.get("pending_launch_sync"):
                return dk_rpc.ok(await self._state())
            expected = entry.get("pending_launch_options", "")
            if (verified_launch_options or "").strip() != (expected or "").strip():
                return dk_rpc.fail(_tr(
                    "Steam 启动选项回读与预期不一致，已保留待同步状态以便重试。",
                    "Steam launch options readback did not match expected value; kept pending sync state for retry.",
                ), await self._state())
            st_commit = entry.pop("pending_launch_arg_state", None)
            if isinstance(st_commit, dict) and _is_active_opti(entry):
                if isinstance(st_commit.get("added_args"), list):
                    entry["added_args"] = list(st_commit["added_args"])
                if isinstance(st_commit.get("replaced_args"), list):
                    entry["replaced_args"] = list(st_commit["replaced_args"])
            entry.pop("pending_launch_sync", None)
            entry.pop("pending_launch_options", None)
            entry.pop("pending_launch_reason", None)
            if _is_active_opti(entry) or _is_active_native(entry):
                entry["launch_applied"] = verified_launch_options
            await asyncio.to_thread(self._save_registry)
            self._event(f"confirmed session launch options sync for {appid}")
            return dk_rpc.ok(await self._state())

    # ---- check setup and the support report ----

    @rpc
    async def diagnose(self, appid: int) -> dict:
        return dk_rpc.ok(report=await asyncio.to_thread(self._diagnose, appid))

    def _proton(self, game):
        root = game["install_dir"]
        lib = root.split("/steamapps/")[0] if "/steamapps/" in root else _steam_root()
        try:
            with open(os.path.join(lib, "steamapps", "compatdata", str(game["appid"]), "config_info"),
                      encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            return ""
        for line in lines:
            if "/compatibilitytools.d/" in line:
                return line.split("/compatibilitytools.d/")[1].split("/")[0]
            if "/common/Proton" in line:
                return line.split("/common/")[1].split("/")[0]
        return lines[0].strip() if lines else ""

    def _rdr2_vulkan(self, game):
        """True when Red Dead Redemption 2's system.xml is configured for Vulkan (crashes with OptiScaler)."""
        if not game or (game.get("exe_name") or "").lower() != "rdr2.exe":
            return False
        root = game.get("install_dir", "")
        sep_sa = os.sep + "steamapps" + os.sep
        lib = root.split(sep_sa)[0] if sep_sa in root else root.split("/steamapps/")[0] if "/steamapps/" in root else _steam_root()
        rel = ("steamapps", "compatdata", str(game["appid"]), "pfx", "drive_c", "users", "steamuser",
               "Documents", "Rockstar Games", "Red Dead Redemption 2", "Settings", "system.xml")
        for base in dict.fromkeys((lib, _steam_root())):
            try:
                with open(os.path.join(base, *rel), encoding="utf-8", errors="replace") as f:
                    text = f.read(65536)
                return "kSettingAPI_Vulkan" in text and "kSettingAPI_DX12" not in text
            except OSError:
                continue
        return False

    def _diagnose(self, appid):
        game = self._game(appid) or {}
        entry = self.registry.get(str(appid)) or {}
        if game.get("mode") == "native_vk" or _is_native_entry(entry):
            installed = _is_native_entry(entry)
            exe_dir = entry.get("exe_dir") or game.get("exe_dir", "")
            files_ok, missing = ds4_native_vk.files_status(entry) if installed else (False, [])
            return {
                "appid": appid,
                "name": game.get("name", f"App {appid}"), "installed": installed,
                "exe_dir": exe_dir, "exe_name": game.get("exe_name") or entry.get("exe_name", ""),
                "proxy": entry.get("proxy", ""), "files_ok": files_ok, "missing": missing,
                "upscalers": game.get("upscalers", []), "anticheat": "",
                "proton": "", "rdr2_vulkan": False,
                "pending_uninstall": bool(entry.get("pending_uninstall", False)),
                "verdict": entry.get("verdict", ""), "detail": entry.get("detail", ""),
                "opti_build": "", "opti_current": "",
                "native_vk": True,
                "native_profile": entry.get("native_profile") or game.get("native_profile", ""),
                "native_deploy": entry.get("native_deploy") or game.get("native_deploy", ""),
                "native_env_var": entry.get("native_env_var") or game.get("native_env_var", ""),
                "native_target_so": entry.get("target_so", ""),
                "native_log_path": entry.get("log_path", ""),
                "native_game_log": ds4_native_vk.game_log_path(entry, _home()) if installed else "",
                "log_lines": ds4_native_vk.collect_diag_lines(entry, _home()) if installed else [],
            }
        exe_dir = entry.get("exe_dir") or game.get("exe_dir", "")
        manifest = ds4_opti.load_manifest(exe_dir) if exe_dir else None
        missing = [r for r in (manifest or {}).get("created", []) if not os.path.exists(os.path.join(exe_dir, r))]
        log = ds4_opti.read_log(exe_dir) if exe_dir else ""
        cmeta = ds4_opti.compat_meta(game.get("name", ""), game.get("exe_name", "")) if game else {}
        bridge = ds4_opti.compat_bridge(game.get("name", ""), game.get("exe_name", "")) if game else {}
        rec_arg, rec_req = _recommended_launch_arg(game, cmeta, bridge)
        root = game.get("install_dir", "")
        cur_rel = ""
        if root and exe_dir and game.get("exe_name"):
            try:
                cur_rel = os.path.relpath(os.path.join(exe_dir, game["exe_name"]), root).replace(os.sep, "/")
            except ValueError:
                cur_rel = game.get("exe_name", "")
        cands = []
        if root and os.path.isdir(root):
            exes_list = ds4_opti.game_exes(root)
            cands = [{"rel": p, "mb": round(mb, 1)} for p, mb in exes_list[:15]]
            if cur_rel and not any(c["rel"].lower() == cur_rel.lower() for c in cands):
                cands.insert(0, {"rel": cur_rel, "mb": 0.0})
        return {
            "appid": appid,
            "name": game.get("name", f"App {appid}"), "installed": _is_opti_entry(entry),
            "exe_dir": exe_dir, "exe_name": game.get("exe_name", ""), "exe_rel": cur_rel,
            "exe_candidates": cands, "proxy": entry.get("proxy", ""),
            "files_ok": bool(manifest) and not missing, "missing": missing[:5],
            "upscalers": game.get("upscalers", []), "anticheat": game.get("anticheat", ""),
            "proton": self._proton(game) if game else "", "rdr2_vulkan": self._rdr2_vulkan(game),
            "compat_dx12": cmeta.get("dx12", ""), "compat_fsr4_nl": cmeta.get("fsr4_nl", ""),
            "recommended_arg": rec_arg, "recommended_arg_required": rec_req,
            "added_args": list(entry.get("added_args", [])) if _is_active_opti(entry) else [],
            "pending_uninstall": bool(entry.get("pending_uninstall", False)),
            "non_linear": bool(self.nonlinear.get(str(appid), False)),
            "hdr": game.get("hdr", ""), "luma": bool((manifest or {}).get("luma") or game.get("hdr") == "luma"),
            "unity": game.get("unity", ""),
            "unity_bridge": str((manifest or {}).get("unity_bridge") or ""),
            "unity_force_taa": bool((manifest or {}).get("unity_force_taa", False)),
            "verdict": entry.get("verdict", ""), "detail": entry.get("detail", ""),
            "opti_build": ds4_assets.label((manifest or {}).get("opti_build", "")),
            "opti_current": ds4_assets.label(ds4_assets.current(_data_dir())),
            "log_lines": [l for l in log.splitlines() if any(k in l for k in (
                "FSR4", "Fsr4", "amdxcffx64", "amdvkffx64", "Lite", "upscaler", "Upscaler", "error", "Error"))][-12:],
        }

    def _report_finding(self, appid):
        """How the plugin picked the exe: the remembered one, launchers it ruled out, the folder guess, and the game's
        processes the last watch saw (memory, graphics loaded)."""
        game = self._game(appid) or {}
        root = game.get("install_dir", "")
        rel = (lambda p: os.path.relpath(p, root).replace(os.sep, "/")) if root else (lambda p: p)
        guess = ds4_opti.analyze(root) if root and os.path.isdir(root) else None
        seen = self.seen.get(appid, [])
        entry = self.registry.get(str(appid)) or {}
        return ["== How the plugin found the game ==",
                f"Game folder: {root}",
                f"Seen running and remembered: {self.exes.get(str(appid), '(none)')}",
                f"Ruled out as launchers: {', '.join(self.launchers.get(str(appid), [])) or '(none)'}",
                f"Folder guess: {rel(os.path.join(guess['exe_dir'], guess['exe_name'])) if guess else '(none)'}",
                f"Launch options set: {entry.get('launch_applied', '')}",
                "Processes from the game folder at the last check (first two minutes of a session):",
                *([f"  {rel(p['path'])}: {p['mb']} MB, graphics {'loaded' if p['graphics'] else 'not loaded'}"
                   for p in seen] or ["  (none seen since the plugin loaded)"]),
                "", "== Windows programs running ==",
                "At the last check in the game's first two minutes:",
                *self._programs_lines(self.programs.get(appid)),
                "Now, as this report was saved:",
                *self._programs_lines(ds4_opti.windows_programs()),
                "", "== Every .exe in the game folder ==",
                *([f"  {p} ({mb:.1f} MB)" for p, mb in ds4_opti.game_exes(root)] if root and os.path.isdir(root)
                  else ["  (game folder not found)"])]

    @staticmethod
    def _programs_lines(programs):
        if programs is None:
            return ["  (no check yet since the plugin loaded)"]
        return [f"  {p['exe']}  [{p['mb']} MB, graphics {'loaded' if p['graphics'] else 'not loaded'}, "
                f"started in {p['cwd']}]" for p in programs] or ["  (none)"]

    def _report_other_logs(self, appid, exe_dir):
        """Every other OptiScaler.log in the game folder (a launcher's, an older setup's), newest first."""
        game = self._game(appid) or {}
        root = game.get("install_dir", "")
        logs = ds4_opti.all_logs(root) if root and os.path.isdir(root) else []
        logs = [p for p in logs if os.path.normpath(os.path.dirname(p)) != os.path.normpath(exe_dir or "")]
        out = ["== Other OptiScaler logs in the game folder =="]
        if not logs:
            return out + ["(none)"]
        for path in logs:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))
            out += ["", f"-- {os.path.relpath(path, root).replace(os.sep, '/')} ({when}) --",
                    *ds4_opti.read_log(os.path.dirname(path), 64 * 1024).splitlines()[-150:]]
        return out

    @staticmethod
    def _log_ends(log):
        lines = log.splitlines()
        return lines if len(lines) <= 600 else lines[:250] + ["[...]"] + lines[-350:]

    @rpc
    async def save_report(self, appid: int) -> dict:
        return await asyncio.to_thread(self._save_report, appid)

    def _save_report(self, appid):
        d = self._diagnose(appid)
        if d.get("native_vk"):
            entry = self.registry.get(str(appid)) or {}
            fsr_log, _ = ds4_native_vk.read_tail(d.get("native_log_path", ""), 64 * 1024) if d.get("native_log_path") else ("", 0.0)
            g_log, _ = ds4_native_vk.read_tail(d.get("native_game_log", ""), 64 * 1024) if d.get("native_game_log") else ("", 0.0)
            text = "\n".join([
                f"FSR 4.1 Lite {VERSION} native Linux Vulkan support report",
                f"Game: {d['name']} ({appid})",
                f"Binary: {d['exe_dir']}/{d['exe_name']}",
                f"Profile: {d.get('native_profile', '')} (deploy: {d.get('native_deploy', '')})",
                f"Target .so: {d.get('native_target_so', '')} (present: {d['files_ok']})",
                f"Launch options set: {entry.get('launch_applied', '')}",
                f"Last verdict: {d['verdict']} {d['detail']}",
                "", "== FSR4UP_LOG ==",
                *(self._log_ends(fsr_log) or ["(no FSR4UP_LOG yet)"]),
                "", "== Game log (tail) ==",
                *(g_log.splitlines()[-150:] or ["(no game log found)"]),
            ])
            try:
                downloads = os.path.join(_home(), "Downloads")
                os.makedirs(downloads, exist_ok=True)
                path = os.path.join(downloads, f"deckscale4-report-{appid}.txt")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text + "\n")
            except OSError as e:
                return dk_rpc.fail(_tr(
                    f"无法保存到 Downloads 目录（{dk_fs.shown(e)}）。",
                    f"Could not save report to Downloads ({dk_fs.shown(e)}).",
                ))
            return dk_rpc.ok(saved=path)
        exe_dir = d["exe_dir"]
        log = ds4_opti.read_log(exe_dir, 256 * 1024) if exe_dir else ""
        note = ds4_opti.log_note(exe_dir) if exe_dir else ""
        try:
            with open(os.path.join(exe_dir, "OptiScaler.ini"), encoding="utf-8", errors="replace") as f:
                ini = [l for l in f.read().splitlines() if l and not l.startswith(";")]
        except OSError:
            ini = []
        hdr = ds4_opti.hdr_tool(exe_dir) if exe_dir else None
        shared = (ds4_opti.load_manifest(exe_dir) or {}).get("reshade_from") if exe_dir else None
        text = "\n".join([
            f"FSR 4.1 Lite {VERSION} support report",
            f"OptiScaler: {d['opti_current']} (this game: {d['opti_build'] or 'set up before nightly updates'})",
            f"Game: {d['name']} ({appid})", f"Exe: {d['exe_dir']}/{d['exe_name']}", f"Loader: {d['proxy']}",
            f"Proton: {d['proton']}", f"Upscalers found: {', '.join(d['upscalers']) or 'none'}",
            f"Files in place: {d['files_ok']} {d['missing']}", f"Last verdict: {d['verdict']} {d['detail']}",
            f"HDR mod: {(hdr[0] + ' as ' + hdr[1]) if hdr else 'none'}"
            + (f" (moved from {shared}, OptiScaler loads it)" if shared else ""),
            "Sharpness: " + (f"{round(self.sharpness[str(appid)] * 100)}% (set in the plugin)"
                             if str(appid) in self.sharpness else "the game's own"),
            "Last Steam freeze: " + self._last_freeze(),
            "", "== OptiScaler.ini (set values) ==", *ini, "",
            f"== OptiScaler.log (start and end{'; ' + note if note else ''}) ==",
            *(self._log_ends(log) or ["(no log: OptiScaler hasn't run in this game yet)"]),
            "", *self._report_finding(appid), "", *self._report_other_logs(appid, exe_dir),
        ])
        try:
            downloads = os.path.join(_home(), "Downloads")
            os.makedirs(downloads, exist_ok=True)
            path = os.path.join(downloads, f"deckscale4-report-{appid}.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError as e:
            return dk_rpc.fail(_tr(
                f"无法保存到 Downloads 目录（{dk_fs.shown(e)}）。",
                f"Could not save report to Downloads ({dk_fs.shown(e)}).",
            ))
        return dk_rpc.ok(saved=path)

    # ---- the previous version (1.x) ----

    @rpc
    async def cleanup_legacy(self, appid: int, launch_options: str) -> dict:
        """Staged Phase 1 cleanup of legacy FSR 4.1 Lite 1.x files; keeps manifest entry until confirm_cleanup_legacy
        verifies Steam saved & read back the restored launch options."""
        import ds4_legacy
        async with self.lock:
            manifest = await asyncio.to_thread(
                ds4_legacy.Manifest, os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "manifest.json"))
            if manifest.problem:
                return dk_rpc.fail(manifest.problem, await self._state(), launch_options=launch_options)
            if appid not in manifest.entries:
                self.legacy = [a for a in self.legacy if a != appid]
                return dk_rpc.ok(await self._state(), launch_options=launch_options, pending_confirm=False)
            try:
                result = await asyncio.to_thread(ds4_legacy.disable, manifest, appid, launch_options, True)
            except ds4_legacy.InstallError as e:
                self.legacy = await asyncio.to_thread(self._legacy_entries)
                return dk_rpc.fail(str(e), await self._state(), launch_options=launch_options)
            kept = result.get("kept") or []
            if kept:
                decky.logger.warning(f"cleanup_legacy {appid}: preserved conflicting/modified file(s): {', '.join(kept)}")
            self.legacy = await asyncio.to_thread(self._legacy_entries)
            return dk_rpc.ok(
                await self._state(),
                launch_options=result["launch_options"],
                kept=kept,
                conflicts=result.get("conflicts") or [],
                status=result.get("status", "restored"),
                unresolved=bool(result.get("unresolved")),
                message=result.get("message", ""),
                pending_confirm=bool(result.get("pending_confirm")),
            )

    @rpc
    async def confirm_cleanup_legacy(self, appid: int, verified_launch_options: str) -> dict:
        """Staged Phase 2 legacy cleanup confirmation after Steam launch options readback verification."""
        import ds4_legacy
        async with self.lock:
            manifest = await asyncio.to_thread(
                ds4_legacy.Manifest, os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "manifest.json"))
            if manifest.problem:
                return dk_rpc.fail(manifest.problem, await self._state())
            try:
                ok = await asyncio.to_thread(ds4_legacy.confirm_disable, manifest, appid, verified_launch_options)
            except ds4_legacy.InstallError as e:
                self.legacy = await asyncio.to_thread(self._legacy_entries)
                return dk_rpc.fail(str(e), await self._state())
            self.legacy = await asyncio.to_thread(self._legacy_entries)
            if not ok:
                return dk_rpc.fail(_tr(
                    "旧版清理后的 Steam 启动选项回读与预期不一致，已保留记录以便重试。",
                    "Legacy cleanup Steam launch options readback did not match; kept record for retry.",
                ), await self._state())
            return dk_rpc.ok(await self._state())

    # ---- manual updates (strictly on-demand, zero background polling) ----

    @rpc
    async def check_plugin_update(self) -> dict:
        """Manually check GitHub Releases for a newer matching-edition (full/lite) plugin ZIP."""
        return await asyncio.to_thread(self.updates.check, True)

    @rpc
    async def download_plugin_update(self, expected_version: str) -> dict:
        """Download and verify the matching-edition (full/lite) release ZIP into ~/Downloads."""
        return await asyncio.to_thread(self.updates.download, expected_version)

    @rpc
    async def update_components(self) -> dict:
        """Manually check and update OptiScaler + OptiPatcher + Compatibility List local caches, auto-clean historical
        caches, and sync updated binaries/rules (removing orphaned old package files) into installed non-running games."""
        if self._updating_components:
            return dk_rpc.fail(_tr("组件正在更新中，请稍候。", "Components are already updating."), await self._state())
        dl_task = getattr(self, "_download_task", None)
        if dl_task is not None and not dl_task.done():
            return dk_rpc.fail(_tr(
                "正在下载组件，请等待下载完成后再更新。",
                "Components are currently downloading; wait for download to finish.",
            ), await self._state())
        self._updating_components = True
        upd_cancel = threading.Event()
        self._update_cancel = upd_cancel
        try:
            data = _data_dir()
            opti_res = await asyncio.to_thread(ds4_assets.manual_update_optiscaler, data, SEVENZIP, upd_cancel.is_set)
            op_err = ""
            try:
                op_res = await asyncio.to_thread(ds4_assets.manual_update_optipatcher, data, upd_cancel.is_set)
            except (dk_net.NetError, OSError, RuntimeError) as e:
                op_err = str(e)
                op_res = {"updated": False, "previous": "", "current": ds4_assets.optipatcher_build(data),
                          "freed_bytes": 0, "cleaned": 0}
                decky.logger.warning(f"manual OptiPatcher update skipped ({e})")

            ub_err = ""
            try:
                ub_res = await asyncio.to_thread(ds4_assets.manual_update_unity_bridge, data, upd_cancel.is_set, True)
            except (dk_net.NetError, OSError, RuntimeError) as e:
                ub_err = str(e)
                ub_res = {"updated": False, "previous": "", "current": ds4_assets.unity_bridge_build(data),
                          "skipped": False, "freed_bytes": 0, "cleaned": 0}
                decky.logger.warning(f"manual UnityUpscalerBridge update skipped ({e})")

            compat_err = ""
            try:
                compat_res = await asyncio.to_thread(
                    ds4_assets.manual_update_compat, data, ds4_opti.BUNDLED_COMPAT_PATH, upd_cancel.is_set
                )
            except (dk_net.NetError, OSError, RuntimeError, ValueError) as e:
                compat_err = str(e)
                cinfo = ds4_opti.compat_info()
                compat_res = {
                    "updated": False, "count": cinfo["count"], "bridges_count": cinfo["bridges_count"],
                    "date": cinfo["date"], "rules_count": cinfo["rules_count"], "added": 0,
                    "path": ds4_opti.active_compat_path(), "freed_bytes": 0, "cleaned": 0,
                }
                decky.logger.warning(f"manual compat list update skipped ({e})")

            synced = 0
            skipped_running = 0
            game_freed = 0
            async with self.lock:
                if compat_res.get("updated") and compat_res.get("path"):
                    ds4_opti.set_compat_path(compat_res["path"])
                    for g in self.games:
                        g.pop("_view_static", None)
                self.assets_ok = await asyncio.to_thread(ds4_assets.ready, data)
                pkg_dir = ds4_assets.package_dir(data)
                fsr4_files = ds4_assets.fsr4_paths(data)
                build_name = ds4_assets.current(data)
                op_asi = ds4_assets.optipatcher_path(data)
                op_tag = ds4_assets.optipatcher_build(data)
                ub_asi = ds4_assets.unity_bridge_path(data)
                ub_ini = ds4_assets.unity_bridge_ini_path(data)
                ub_tag = ds4_assets.unity_bridge_build(data)
                running = None
                for key, entry in list(self.registry.items()):
                    if not _is_active_opti(entry):
                        continue
                    appid = int(key) if key.isdigit() else None
                    game = self._game(appid) if appid is not None else None
                    if appid in self.sessions:
                        skipped_running += 1
                        continue
                    if game and not game["nonsteam"]:
                        if running is None:
                            running = await asyncio.to_thread(ds4_opti.running_folders)
                        if os.path.basename(game["install_dir"].rstrip("/\\")).lower() in running:
                            skipped_running += 1
                            continue
                    gname = game.get("name", "") if game else ""
                    gexe = game.get("exe_name", "") if game else ""
                    ensure_op = bool(compat_res.get("updated") and gname and ds4_opti.needs_optipatcher(gname, gexe))
                    try:
                        changed, freed_g = await asyncio.to_thread(
                            ds4_opti.sync_game_components,
                            entry["exe_dir"],
                            pkg_dir,
                            fsr4_files,
                            self._settings_for_ini(entry.get("height"), appid),
                            op_asi if op_tag and os.path.isfile(op_asi) else None,
                            op_tag,
                            game.get("upscalers") if game else None,
                            build_name,
                            gname,
                            ensure_op,
                            bool(compat_res.get("updated")),
                            ub_asi if ub_tag and os.path.isfile(ub_asi) else None,
                            ub_ini if ub_tag and os.path.isfile(ub_ini) else None,
                            ub_tag,
                        )
                        if changed:
                            synced += 1
                        game_freed += freed_g
                    except (OSError, ds4_opti.InstallError) as e:
                        decky.logger.warning(f"sync_game_components failed for {key}: {dk_fs.shown(e)}")

            total_freed = (int(opti_res["freed_bytes"]) + int(op_res["freed_bytes"]) +
                           int(ub_res["freed_bytes"]) + int(compat_res["freed_bytes"]) + int(game_freed))
            cleaned_items = (int(opti_res["cleaned"]) + int(op_res["cleaned"]) +
                             int(ub_res["cleaned"]) + int(compat_res["cleaned"]))
            freed_mb = total_freed / (1024 * 1024)
            freed_txt = (f"{freed_mb:.1f} MB" if freed_mb >= 0.1 else f"{total_freed // 1024} KB") if total_freed else ""
            added_n = int(compat_res.get("added") or 0)
            opti_lbl = opti_res["label"] or "OptiScaler"
            short_compat_err = (compat_err.strip().splitlines()[0][:60] if compat_err else "")
            if ds4_i18n.is_en():
                added_en = f", +{added_n} new" if added_n else ""
                compat_skip_en = f" (skipped: {short_compat_err})" if short_compat_err else " (up to date)"
                compat_note = (
                    f"Compat list: {compat_res['count']} games ({compat_res['date']})"
                    + (f" (updated{added_en})" if compat_res["updated"] else compat_skip_en)
                )
                parts = [
                    opti_lbl + (" (updated)" if opti_res["updated"] else " (up to date)"),
                    f"OptiPatcher: {op_res['current'] or 'N/A'}" + (" (updated)" if op_res["updated"] else (" (skipped)" if op_err else " (up to date)")),
                ]
                if not ub_res.get("skipped"):
                    parts.append(
                        f"Unity Bridge: {ub_res['current'] or 'N/A'}"
                        + (" (updated)" if ub_res["updated"] else (" (skipped)" if ub_err else " (up to date)"))
                    )
                parts.append(compat_note)
                if synced:
                    parts.append(f"synced {synced} game(s)")
                if skipped_running:
                    parts.append(f"skipped {skipped_running} running game(s)")
                if total_freed or cleaned_items:
                    parts.append(f"cleaned {freed_txt or f'{cleaned_items} old item(s)'} of historical cache")
                summary = "; ".join(parts) + "."
            else:
                added_zh = f"，新增 {added_n} 款" if added_n else ""
                compat_skip_zh = f"（跳过：{short_compat_err}）" if short_compat_err else "（已是最新）"
                compat_note = (
                    f"兼容库：{compat_res['count']} 款（{compat_res['date']}）"
                    + (f"（已更新{added_zh}）" if compat_res["updated"] else compat_skip_zh)
                )
                parts = [
                    opti_lbl + ("（已更新）" if opti_res["updated"] else "（已是最新）"),
                    f"OptiPatcher：{op_res['current'] or '未缓存'}" + ("（已更新）" if op_res["updated"] else ("（跳过）" if op_err else "（已是最新）")),
                ]
                if not ub_res.get("skipped"):
                    parts.append(
                        f"Unity 桥接：{ub_res['current'] or '未缓存'}"
                        + ("（已更新）" if ub_res["updated"] else ("（跳过）" if ub_err else "（已是最新）"))
                    )
                parts.append(compat_note)
                if synced:
                    parts.append(f"已同步 {synced} 款游戏")
                if skipped_running:
                    parts.append(f"跳过 {skipped_running} 款运行中游戏")
                if total_freed or cleaned_items:
                    parts.append(f"已自动清理历史缓存 {freed_txt or f'{cleaned_items} 项'}")
                summary = "；".join(parts) + "。"
            return dk_rpc.ok(
                await self._state(),
                optiscaler=opti_res,
                optipatcher=op_res,
                unity_bridge=ub_res,
                compat=compat_res,
                synced=synced,
                skipped_running=skipped_running,
                freed_bytes=total_freed,
                cleaned_items=cleaned_items,
                summary=summary,
            )
        except (dk_net.NetError, OSError, RuntimeError, ds4_opti.InstallError) as e:
            return dk_rpc.fail(_tr(f"更新组件失败：{e}", f"Component update failed: {e}"), await self._state())
        finally:
            self._updating_components = False

    async def _unload(self):
        self._cancel = True
        if hasattr(self, "_dl_cancel"):
            self._dl_cancel.set()
        if hasattr(self, "_update_cancel"):
            self._update_cancel.set()
        if hasattr(self, "updates"):
            self.updates.close()
        for task in (getattr(self, "_scan_task", None), getattr(self, "_repair_task", None),
                     getattr(self, "_log_guard", None), getattr(self, "_freeze_task", None),
                     getattr(self, "_download_task", None),
                     *list(getattr(self, "_watchers", {}).values())):
            if task:
                task.cancel()

    async def _uninstall(self):
        # Decky invokes _uninstall() during every plugin upgrade too, so game setups are intentionally kept here.
        # For permanent removal, users should run "Settings -> Uninstall from all games" beforehand.
        n = len(getattr(self, "registry", {}))
        if n:
            decky.logger.warning(
                f"uninstall/update: leaving {n} game(s) set up to preserve plugin upgrades; "
                "if removing DeckScale 4 permanently, run 'Uninstall from all games' in Settings first."
            )
        else:
            decky.logger.info("uninstall/update: no configured games remaining")
