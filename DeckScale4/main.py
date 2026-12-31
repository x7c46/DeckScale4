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
                    "overlay_pos": "topleft", "freeze_catcher": False, "language": "auto"}
NOT_INI = ("session_toast", "freeze_catcher", "language")  # settings that don't go into OptiScaler.ini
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


def _is_native_entry(entry):
    return bool(entry and entry.get("mode") == "native_vk")


def _is_opti_entry(entry):
    return bool(entry and entry.get("proxy") and entry.get("mode") != "native_vk")


def _with_overrides(options, manifest, story_mode=False):
    """Steam launch options with OptiScaler's loader name, REFramework when used, and GTA's Story Mode switch."""
    options = ds4_opti.with_override(options, manifest["proxy"])
    options = ds4_opti.with_override(options, "dinput8.dll") if manifest.get("reframework") else options
    if story_mode and GTA_STORY_ARG not in options.split():
        options = f"{options} {GTA_STORY_ARG}".strip()
    return options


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
            games.append((appid, name, root, exe, True))
    out = []
    seen_ids = set()
    for appid, name, root, exe, nonsteam in games:
        info = ds4_opti.analyze(root, exe)
        if not info:
            if linux is not None and not nonsteam and ds4_opti.linux_build(root):
                linux.append(appid)
            continue
        seen_ids.add(appid)
        out.append({"appid": appid, "name": name, "install_dir": root, "nonsteam": nonsteam, **info,
                    **({"launch_exe": exe} if nonsteam else {})})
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
            self.games, self.scanned, self._scan_task = [], False, None
            self.linux = []  # app ids of games installed as their Linux version (scan_library)
            self.download = {"state": "idle", "done": 0, "total": ds4_assets.TOTAL, "error": ""}
            self.assets_ok = False
            self.lock = asyncio.Lock()
            self._cancel = False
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
        finally:
            _ready.set()

    # ---- state ----

    def _legacy_entries(self):
        """Games still set up by FSR 4.1 Lite 1.x (its own DLL, before OptiScaler): they need cleaning first."""
        try:
            data = dk_fs.read_json(os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "manifest.json"), {},
                                   validate=dk_fs.require_object)
            return sorted(int(k) for k in (data.get("entries") or {}))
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
        if not any(_is_native_entry(e) for e in self.registry.values()):
            return
        if not ds4_native_vk.source_ready(NATIVE_VK_SO):
            return
        changed = False
        for key, entry in self.registry.items():
            if not _is_native_entry(entry):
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
                "native_vk": True, "native_profile": g.get("native_profile", ""),
                "native_deploy": g.get("native_deploy", ""),
                "native_env_var": g.get("native_env_var", ""),
                "native_experimental": bool(g.get("native_experimental", False)),
                "native_ready": native_ready,
            }
            if installed:
                view["verdict"] = entry.get("verdict", "unplayed")
                view["detail"] = entry.get("detail", "")
                view["proxy"] = entry.get("proxy", "")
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
        if view["installed"] and entry.get("unity_bridge") is not None:
            ub_en = bool(entry.get("unity_bridge"))
            ub_ft = bool(entry.get("unity_force_taa", ub_ft))
        view["unity_bridge"] = ub_en
        view["unity_force_taa"] = ub_ft
        view["sharpness"] = self.sharpness.get(str(g["appid"]))
        view["non_linear"] = bool(self.nonlinear.get(str(g["appid"]), False))
        lang = ds4_i18n.get_lang()
        cache_key = (lang, g["name"], g["exe_name"], tuple(g["upscalers"]), g["anticheat"],
                     g.get("ubisoft", False), g.get("hdr", ""), g.get("unity", ""), g.get("bits32", False), story_mode)
        cached = g.get("_view_static")
        if cached and cached[0] == cache_key:
            (view["broken"], view["tip"], view["compat"], view["fsr4_nl"],
             view["bridge_kind"], view["bridge_info"], view["bridge_tip"]) = cached[1]
        else:
            broken = ds4_opti.not_working(g["exe_name"]) or (ds4_opti.bits32_text() if g.get("bits32") else "")
            blocked = broken or (g["anticheat"] and not story_mode)
            tip = " ".join(filter(None, [
                _gta_story_tip() if story_mode else "" if blocked else ds4_opti.tested_text(g["name"], g["exe_name"]),
                ds4_opti.tips(g["exe_name"], g["upscalers"], g["name"], g.get("ubisoft", False),
                              g.get("hdr", ""), unity=g.get("unity", ""))]))
            compat = ds4_opti.compat_text(g["name"], g["exe_name"])
            fsr4_nl = ds4_opti.compat_meta(g["name"], g["exe_name"]).get("fsr4_nl", "")
            bridge = ds4_opti.compat_bridge(g["name"], g["exe_name"])
            bkind = bridge.get("kind", "")
            binfo = bridge.get("info", {}) if bkind else {}
            btip = ds4_compat.format_bridge_tip(bkind, binfo) if bkind else ""
            g["_view_static"] = (cache_key, (broken, tip, compat, fsr4_nl, bkind, binfo, btip))
            (view["broken"], view["tip"], view["compat"], view["fsr4_nl"],
             view["bridge_kind"], view["bridge_info"], view["bridge_tip"]) = (
                broken, tip, compat, fsr4_nl, bkind, binfo, btip)
        view["verdict"], view["detail"] = ("", "")
        view["turned_off"] = (entry or {}).get("turned_off", "")
        if view["installed"]:
            view["verdict"], view["detail"] = entry.get("verdict", "unplayed"), entry.get("detail", "")
            view["proxy"] = entry.get("proxy", "")
            if self._elsewhere(g, entry):
                view["verdict"], view["detail"] = "none", ds4_opti.elsewhere_text()
        return view

    async def _state(self):
        data = _data_dir()
        build = await asyncio.to_thread(ds4_assets.current, data)
        op_tag = await asyncio.to_thread(ds4_assets.optipatcher_build, data)
        ub_tag = await asyncio.to_thread(ds4_assets.unity_bridge_build, data)
        cinfo = ds4_opti.compat_info()
        native_ready = ds4_native_vk.source_ready(NATIVE_VK_SO)
        return {
            "version": VERSION, "variant": self.variant, "lang": ds4_i18n.get_lang(),
            "home": _home(), "assets_ready": self.assets_ok,
            "native_vk_ready": native_ready,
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
        await asyncio.gather(self._log_loop(), self._freeze_loop(), self._freeze_notice())

    def _event(self, text):
        """One line in the plugin's timeline for freeze reports, also in the log."""
        self.events.append((time.time(), text))
        decky.logger.info(text)

    async def _freeze_loop(self):
        """Steam's interface asked every FREEZE_LOOK_EVERY seconds whether it answers. Opt-in (disabled by default)."""
        if os.name != "posix" or not self.settings.get("freeze_catcher"):
            return
        frozen = None
        while True:
            await asyncio.sleep(FREEZE_LOOK_EVERY)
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
            active = [a for a in list(self.sessions) if _is_opti_entry(self.registry.get(str(a)))]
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
        if not _is_opti_entry(entry):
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
        except OSError as e:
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
        if self.sessions or not any(_is_opti_entry(e) for e in self.registry.values()):
            return
        async with self.lock:
            running = None  # the process list, read once for all games and only when a game is set up
            for key, entry in list(self.registry.items()):
                if not _is_opti_entry(entry):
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

    @rpc
    async def download_assets(self) -> dict:
        if self.download["state"] == "running":
            return dk_rpc.ok(await self._state())
        self.download.update(state="running", done=0, total=ds4_assets.TOTAL, error="")
        self._cancel = False

        def progress(done, total):
            self.download.update(done=done, total=total)
        try:
            await asyncio.to_thread(ds4_assets.fetch, _data_dir(), SEVENZIP, progress, lambda: self._cancel)
            self.download["state"] = "done"
        except Exception as e:  # noqa: BLE001 - every failure is shown in the panel
            self.download.update(
                state="error",
                error=_tr("已取消下载。", "Download cancelled.") if self._cancel else str(e) or type(e).__name__,
            )
            decky.logger.warning(f"download: {e!r}")
        self.assets_ok = await asyncio.to_thread(ds4_assets.ready, _data_dir())
        if self.download["state"] == "error":
            return dk_rpc.fail(self.download["error"], await self._state())
        return dk_rpc.ok(await self._state())

    @rpc
    async def download_progress(self) -> dict:
        return dk_rpc.ok(download=dict(self.download), assets_ready=self.assets_ok)

    @rpc
    async def cancel_download(self) -> dict:
        self._cancel = True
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
            if _is_opti_entry(entry):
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
        key, proxy = str(appid), entry["proxy"]
        restored = await self._disable(appid, launch_options, keep_retry=True)
        ref = ds4_assets.reframework_path(_data_dir())
        try:
            manifest = await asyncio.to_thread(
                ds4_opti.install, game["exe_dir"], game["exe_name"], ds4_assets.package_dir(_data_dir()),
                ds4_assets.fsr4_paths(_data_dir()), self._settings_for_ini(appid=appid), proxy, game["upscalers"], None,
                ref if entry.get("reframework") and os.path.isfile(ref) else None, **self._builds(),
                game_name=game["name"])
        except ds4_opti.InstallError as e:
            await asyncio.to_thread(self._save_registry)
            return {"managed": True, "verdict": "none", "detail": str(e), "launch_options": restored}
        await self._add_optipatcher(game, game["exe_dir"])
        story_mode = entry.get("story_mode", False)
        new = _with_overrides(restored, manifest, story_mode)
        detail = _tr(
            f"已自动迁移至游戏实际主程序 {game['exe_name']} 同目录，请再次启动游戏。",
            f"Moved setup next to the real game executable ({game['exe_name']}). Launch the game once more.",
        )
        self.registry[key] = {"exe_dir": game["exe_dir"], "proxy": manifest["proxy"], "tried": [manifest["proxy"]],
                              "launch_original": entry.get("launch_original"), "launch_applied": new,
                              "reframework": bool(manifest.get("reframework")), "story_mode": story_mode,
                              "installed_at": time.time(), "verdict": "unplayed", "detail": detail}
        await asyncio.to_thread(self._save_registry)
        decky.logger.info(f"moved {appid} from {entry['exe_dir']} to {game['exe_dir']}")
        return {"managed": True, "verdict": "unplayed", "retry": manifest["proxy"], "launch_options": new,
                "detail": detail}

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
                "non_linear": self._non_linear_for(appid)}

    @rpc
    async def enable_game(self, appid: int, launch_options: str) -> dict:
        # Pre-check and fetch optional network dependencies (REFramework / OptiPatcher) outside self.lock so a slow
        # download never blocks unrelated RPC calls or game session callbacks.
        game = self._game(appid)
        not_found_err = _tr(
            "游戏库扫描中未找到此游戏，请先在「更多」中重新扫描游戏库。",
            "Game not found in the library scan. Use Rescan library under More first.",
        )
        need_assets_err = _tr(
            "请先下载 OptiScaler 与 AMD FSR 4 组件文件。",
            "Download OptiScaler and AMD FSR 4 files first.",
        )
        manual_err = _tr(
            "此游戏目录中已存在其他来源安装的 OptiScaler，请先将其移除。",
            "Another OptiScaler installation exists in this game folder; move it out first.",
        )
        if not game:
            return dk_rpc.fail(not_found_err, await self._state())
        if game.get("mode") == "native_vk":
            async with self.lock:
                game = self._game(appid)
                if not game:
                    return dk_rpc.fail(not_found_err, await self._state())
                if game.get("broken"):
                    return dk_rpc.fail(game["broken"], await self._state())
                key = str(appid)
                try:
                    entry, new_opts = await asyncio.to_thread(
                        ds4_native_vk.install, game, NATIVE_VK_SO, _data_dir(), launch_options,
                        self.registry.get(key) if _is_native_entry(self.registry.get(key)) else None)
                except ds4_native_vk.NativeInstallError as e:
                    return dk_rpc.fail(str(e), await self._state())
                self.registry[key] = entry
                await asyncio.to_thread(self._save_registry)
                self._event(f"enabled native_vk {appid} ({entry['native_profile']}, {entry['native_deploy']})")
                return dk_rpc.ok(await self._state(), launch_options=new_opts)
        if not self.assets_ok:
            return dk_rpc.fail(need_assets_err, await self._state())
        if game["anticheat"] and not _gta_story(appid, game):
            return dk_rpc.fail(ds4_opti.blocked_message(game["anticheat"]), await self._state())
        if ds4_opti.not_working(game["exe_name"]):
            return dk_rpc.fail(ds4_opti.not_working(game["exe_name"]), await self._state())
        if game.get("bits32"):
            return dk_rpc.fail(ds4_opti.bits32_text(), await self._state())
        if game["manual_optiscaler"]:
            return dk_rpc.fail(manual_err, await self._state())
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
            if game["anticheat"] and not _gta_story(appid, game):
                return dk_rpc.fail(ds4_opti.blocked_message(game["anticheat"]), await self._state())
            if ds4_opti.not_working(game["exe_name"]):
                return dk_rpc.fail(ds4_opti.not_working(game["exe_name"]), await self._state())
            if game.get("bits32"):
                return dk_rpc.fail(ds4_opti.bits32_text(), await self._state())
            if game["manual_optiscaler"]:
                return dk_rpc.fail(manual_err, await self._state())
            key = str(appid)
            entry = self.registry.get(key, {})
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
            try:
                manifest = await asyncio.to_thread(
                    ds4_opti.install, game["exe_dir"], game["exe_name"], ds4_assets.package_dir(data),
                    ds4_assets.fsr4_paths(data), self._settings_for_ini(appid=appid), entry.get("next_proxy"),
                    game["upscalers"], self.loaders.get(game["exe_name"].lower()), reframework, **self._builds(),
                    game_name=game["name"])
            except ds4_opti.InstallError as e:
                return dk_rpc.fail(str(e), await self._state())
            if optipatcher_asi and optipatcher_tag:
                try:
                    await asyncio.to_thread(ds4_opti.add_optipatcher, game["exe_dir"], optipatcher_asi, optipatcher_tag)
                except OSError as e:
                    decky.logger.warning(f"OptiPatcher not added in {game['exe_dir']} ({dk_fs.shown(e)})")
            ub_added = False
            if ub_enabled and ub_asi and ub_tag:
                try:
                    await asyncio.to_thread(
                        ds4_opti.add_unity_bridge, game["exe_dir"], ub_asi, ub_ini, ub_tag, ub_force_taa)
                    ub_added = True
                except OSError as e:
                    decky.logger.warning(f"UnityUpscalerBridge not added in {game['exe_dir']} ({dk_fs.shown(e)})")
            original = entry.get("launch_original", launch_options)
            story_mode = _gta_story(appid, game)
            new = _with_overrides(launch_options, manifest, story_mode)
            self.registry[key] = {"exe_dir": game["exe_dir"], "proxy": manifest["proxy"],
                                  "tried": sorted(set(entry.get("tried", [])) | {manifest["proxy"]}),
                                  "launch_original": original, "launch_applied": new,
                                  "reframework": bool(manifest.get("reframework")), "story_mode": story_mode,
                                  "unity_bridge": ub_added, "unity_force_taa": bool(ub_force_taa) if ub_added else False,
                                  "installed_at": time.time(), "verdict": "unplayed", "detail": ""}
            await asyncio.to_thread(self._save_registry)
            self._event(f"enabled {appid} in {game['exe_dir']} as {manifest['proxy']}")
            return dk_rpc.ok(await self._state(), launch_options=new)

    async def _disable(self, appid, launch_options, keep_retry=False):
        key = str(appid)
        entry = self.registry.get(key)
        if not entry:
            return launch_options
        if _is_native_entry(entry):
            restored = await asyncio.to_thread(ds4_native_vk.uninstall, entry, launch_options)
            del self.registry[key]
            await asyncio.to_thread(self._save_registry)
            self._event(f"disabled native_vk {appid} ({entry.get('native_profile', '')})")
            return restored
        await asyncio.to_thread(ds4_opti.uninstall, entry["exe_dir"])
        if entry.get("reframework"):
            launch_options = ds4_opti.without_override(launch_options, "dinput8.dll")
        hdr = await asyncio.to_thread(ds4_opti.hdr_tool, entry["exe_dir"])
        if hdr and hdr[1].lower() == entry["proxy"].lower():
            restored = launch_options  # ReShade got the name back and loads through the same override
        else:
            restored = ds4_opti.without_override(launch_options, entry["proxy"], entry.get("launch_original"))
        if entry.get("story_mode"):
            restored = ds4_opti.without_argument(restored, GTA_STORY_ARG, entry.get("launch_original"))
        if keep_retry:
            self.registry[key] = {"tried": entry.get("tried", []), "launch_original": entry.get("launch_original"),
                                  "exe_dir": entry["exe_dir"], "reframework": entry.get("reframework", False),
                                  "story_mode": entry.get("story_mode", False)}
        else:
            del self.registry[key]
        await asyncio.to_thread(self._save_registry)
        return restored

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
                restored = await self._disable(appid, launch_options)
            except (ds4_opti.InstallError, ds4_native_vk.NativeInstallError) as e:
                return dk_rpc.fail(str(e), await self._state(), launch_options=launch_options)
            if str(appid) in self.registry and "proxy" not in self.registry[str(appid)]:
                del self.registry[str(appid)]
                await asyncio.to_thread(self._save_registry)
            return dk_rpc.ok(await self._state(), launch_options=restored)

    @rpc
    async def set_setting(self, key: str, value) -> dict:
        ok = key in DEFAULT_SETTINGS and (isinstance(value, bool) if isinstance(DEFAULT_SETTINGS[key], bool)
                                          else value in CHOICES.get(key, ()))
        if not ok:
            return dk_rpc.fail(_tr("未知设置项。", "Unknown setting."), await self._state())
        async with self.lock:
            self.settings[key] = value
            await asyncio.to_thread(dk_fs.write_json, self.settings_path, self.settings)
            if key == "language":
                self._apply_lang()
            elif key not in NOT_INI:
                for k, entry in self.registry.items():
                    if _is_opti_entry(entry):
                        aid = int(k) if k.isdigit() else None
                        gname = (self._game(aid) or {}).get("name", "") if aid is not None else ""
                        await asyncio.to_thread(ds4_opti.apply_settings, entry["exe_dir"],
                                                self._settings_for_ini(entry.get("height"), k), gname or None)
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
            if _is_opti_entry(entry):
                try:
                    await asyncio.to_thread(ds4_opti.apply_settings, entry["exe_dir"],
                                            self._settings_for_ini(entry.get("height"), key),
                                            (game or {}).get("name", "") or None)
                except OSError as e:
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
            if _is_opti_entry(entry):
                try:
                    await asyncio.to_thread(ds4_opti.apply_settings, entry["exe_dir"],
                                            self._settings_for_ini(entry.get("height"), key),
                                            (game or {}).get("name", "") or None)
                except OSError as e:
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
        ub_asi = ub_ini = ub_tag = None
        if enabled and _is_opti_entry(entry):
            try:
                ub_asi, ub_ini = await asyncio.to_thread(ds4_assets.fetch_unity_bridge, data)
                ub_tag = await asyncio.to_thread(ds4_assets.unity_bridge_build, data) or ds4_assets.UNITY_BRIDGE["tag"]
            except (dk_net.NetError, OSError, RuntimeError) as e:
                return dk_rpc.fail(_tr(
                    f"无法下载 UnityUpscalerBridge（{e}）。",
                    f"Could not download UnityUpscalerBridge ({e}).",
                ), await self._state())
        async with self.lock:
            key = str(appid)
            _cur_en, cur_ft = self._unity_pref(appid, game)
            self.unity_prefs[key] = {"enabled": enabled, "force_taa": cur_ft}
            await asyncio.to_thread(dk_fs.write_json, self.unity_path, self.unity_prefs)
            entry = self.registry.get(key)
            if _is_opti_entry(entry):
                try:
                    if enabled and ub_asi and ub_tag:
                        await asyncio.to_thread(
                            ds4_opti.add_unity_bridge, entry["exe_dir"], ub_asi, ub_ini, ub_tag, cur_ft)
                        entry["unity_bridge"] = True
                        entry["unity_force_taa"] = cur_ft
                    elif not enabled:
                        await asyncio.to_thread(ds4_opti.remove_unity_bridge, entry["exe_dir"])
                        entry["unity_bridge"] = False
                        entry["unity_force_taa"] = False
                    await asyncio.to_thread(self._save_registry)
                except OSError as e:
                    return dk_rpc.fail(_tr(
                        f"无法更新 Unity 桥接配置（{dk_fs.shown(e)}）。",
                        f"Could not update Unity Bridge files ({dk_fs.shown(e)}).",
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
            if _is_opti_entry(entry) and entry.get("unity_bridge"):
                try:
                    await asyncio.to_thread(ds4_opti.set_unity_bridge_ini, entry["exe_dir"], enabled)
                    entry["unity_force_taa"] = enabled
                    await asyncio.to_thread(self._save_registry)
                except OSError as e:
                    return dk_rpc.fail(_tr(
                        f"无法写入 UnityUpscalerBridge.ini（{dk_fs.shown(e)}）。",
                        f"Could not update UnityUpscalerBridge.ini ({dk_fs.shown(e)}).",
                    ), await self._state())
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
            exe = g.get("launch_exe") or os.path.join(g["exe_dir"], g["exe_name"])
            if not g["nonsteam"]:
                continue
            running = (await asyncio.to_thread(ds4_native_vk.process_running, exe)
                       if g.get("mode") == "native_vk"
                       else await asyncio.to_thread(ds4_opti.exe_running, exe))
            if running:
                self.aliases[appid] = g["appid"]
                decky.logger.info(f"app {appid} is the non-Steam shortcut {g['appid']} ({g['name']})")
                return g["appid"]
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
        if _is_native_entry(entry):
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
        if _is_opti_entry(entry):
            self._session_event.set()
            if entry.get("verdict") != "lite" and appid not in self._watchers:
                self._watchers[appid] = asyncio.create_task(self._watch_exe(appid, self.sessions[appid]))
            async with self.lock:  # a game update since the last check removed OptiScaler: put back, and say to restart
                await self._repair(appid, entry, running=True)
        return dk_rpc.ok(managed=_is_opti_entry(entry), appid=appid, name=game_name, session_toast=toast)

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
        if _is_native_entry(entry):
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
        if not _is_opti_entry(entry):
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
        if _is_native_entry(entry):
            if not started or entry.get("installed_at", 0) > started:
                return dk_rpc.ok(lite=False, done=True)
            waited = time.time() - started
            off = self.native_offsets.get(appid, entry.get("log_offset", 0))
            res = await asyncio.to_thread(
                ds4_native_vk.evaluate_session, entry, _home(), off, started, entry.get("launch_applied", ""))
            if res["verdict"] == "lite":
                return dk_rpc.ok(lite=True, done=False, summary=res["summary"], minutes=int(waited // 60))
            return dk_rpc.ok(lite=False, done=False, hint=res["detail"] if waited > 90 and res["verdict"] != "fsr4" else "")
        if not _is_opti_entry(entry) or not started or entry.get("installed_at", 0) > started:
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
        appid = self.aliases.pop(appid, appid)
        self._event(f"game {appid} ended")
        options_ok = launch_options is not None
        opts = launch_options or ""
        key = str(appid)
        async with self.lock:
            entry = self.registry.get(key)
            started = self.sessions.pop(appid, None)
            if not any(_is_opti_entry(self.registry.get(str(a))) for a in self.sessions):
                self._session_event.clear()
            if _is_native_entry(entry):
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
            if not _is_opti_entry(entry):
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
                await asyncio.to_thread(ds4_opti.apply_settings, exe_dir, self._settings_for_ini(height, appid),
                                        (game or {}).get("name", "") or None)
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
            if detail == ds4_opti.NO_FSR4_FILE and game:
                target = ds4_opti.local_dir(game["install_dir"], ds4_opti.logged_dll_dir(log))
                if target and os.path.normpath(target) != os.path.normpath(exe_dir) and await asyncio.to_thread(
                        ds4_opti.add_fsr4_copy, exe_dir, target, ds4_assets.fsr4_paths(_data_dir())):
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
                nxt = game and ds4_opti.pick_proxy(exe_dir, game["exe_name"], entry.get("tried", []) +
                                                   [entry["proxy"]], game_name=game["name"])
                if nxt:
                    restored = await self._disable(appid, opts, keep_retry=True)
                    self.registry[key]["next_proxy"] = nxt
                    try:
                        manifest = await asyncio.to_thread(
                            ds4_opti.install, exe_dir, game["exe_name"], ds4_assets.package_dir(_data_dir()),
                            ds4_assets.fsr4_paths(_data_dir()), self._settings_for_ini(appid=appid), nxt,
                            game["upscalers"], None, ref if ref and os.path.isfile(ref) else None, **self._builds(),
                            game_name=game["name"])
                    except ds4_opti.InstallError as e:
                        await asyncio.to_thread(self._save_registry)
                        return dk_rpc.ok(managed=True, verdict="none", detail=str(e), launch_options=restored)
                    await self._add_optipatcher(game, exe_dir)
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
                            except OSError:
                                pass
                    story_mode = entry.get("story_mode", False)
                    new = _with_overrides(restored, manifest, story_mode)
                    self.registry[key] = {"exe_dir": exe_dir, "proxy": manifest["proxy"],
                                          "tried": sorted(set(self.registry[key].get("tried", [])) |
                                                          {manifest["proxy"]}),
                                          "reframework": bool(manifest.get("reframework")), "story_mode": story_mode,
                                          "unity_bridge": bool(entry.get("unity_bridge")),
                                          "unity_force_taa": bool(entry.get("unity_force_taa")),
                                          "launch_original": entry.get("launch_original"), "launch_applied": new,
                                          "installed_at": time.time(), "verdict": "unplayed",
                                          "detail": _tr(
                                              f"已改用 {manifest['proxy']}，请再次启动游戏。",
                                              f"Switched loader to {manifest['proxy']}. Launch the game once more.",
                                          )}
                    result.update(retry=manifest["proxy"], launch_options=new,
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
        restored = await self._disable(appid, launch_options, keep_retry=True)
        self.registry[str(appid)]["turned_off"] = why
        decky.logger.info(f"{appid}: closed at launch {QUICK_EXITS_OFF} times with OptiScaler loaded, turned off")
        return {"managed": True, "verdict": "off", "detail": why, "turned_off": True, "launch_options": restored}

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
                "name": game.get("name", f"App {appid}"), "installed": installed,
                "exe_dir": exe_dir, "exe_name": game.get("exe_name") or entry.get("exe_name", ""),
                "proxy": entry.get("proxy", ""), "files_ok": files_ok, "missing": missing,
                "upscalers": game.get("upscalers", []), "anticheat": "",
                "proton": "", "rdr2_vulkan": False,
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
        return {
            "name": game.get("name", f"App {appid}"), "installed": _is_opti_entry(entry),
            "exe_dir": exe_dir, "exe_name": game.get("exe_name", ""), "proxy": entry.get("proxy", ""),
            "files_ok": bool(manifest) and not missing, "missing": missing[:5],
            "upscalers": game.get("upscalers", []), "anticheat": game.get("anticheat", ""),
            "proton": self._proton(game) if game else "", "rdr2_vulkan": self._rdr2_vulkan(game),
            "compat_dx12": cmeta.get("dx12", ""), "compat_fsr4_nl": cmeta.get("fsr4_nl", ""),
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
        """Removes what FSR 4.1 Lite 1.x put in a game (its own amdxc64 and AMD files) and restores launch options."""
        import ds4_legacy
        async with self.lock:
            manifest = ds4_legacy.Manifest(os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "manifest.json"))
            if appid not in manifest.entries:
                self.legacy = [a for a in self.legacy if a != appid]
                return dk_rpc.ok(await self._state(), launch_options=launch_options)
            result = await asyncio.to_thread(ds4_legacy.disable, manifest, appid, launch_options)
            kept = result.get("kept") or []
            if kept:
                decky.logger.warning(f"cleanup_legacy {appid}: preserved conflicting/modified file(s): {', '.join(kept)}")
            self.legacy = await asyncio.to_thread(self._legacy_entries)
            return dk_rpc.ok(await self._state(), launch_options=result["launch_options"], kept=kept)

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
        self._updating_components = True
        try:
            data = _data_dir()
            opti_res = await asyncio.to_thread(ds4_assets.manual_update_optiscaler, data, SEVENZIP, lambda: self._cancel)
            op_err = ""
            try:
                op_res = await asyncio.to_thread(ds4_assets.manual_update_optipatcher, data, lambda: self._cancel)
            except (dk_net.NetError, OSError, RuntimeError) as e:
                op_err = str(e)
                op_res = {"updated": False, "previous": "", "current": ds4_assets.optipatcher_build(data),
                          "freed_bytes": 0, "cleaned": 0}
                decky.logger.warning(f"manual OptiPatcher update skipped ({e})")

            ub_err = ""
            try:
                ub_res = await asyncio.to_thread(ds4_assets.manual_update_unity_bridge, data, lambda: self._cancel, True)
            except (dk_net.NetError, OSError, RuntimeError) as e:
                ub_err = str(e)
                ub_res = {"updated": False, "previous": "", "current": ds4_assets.unity_bridge_build(data),
                          "skipped": False, "freed_bytes": 0, "cleaned": 0}
                decky.logger.warning(f"manual UnityUpscalerBridge update skipped ({e})")

            compat_err = ""
            try:
                compat_res = await asyncio.to_thread(
                    ds4_assets.manual_update_compat, data, ds4_opti.BUNDLED_COMPAT_PATH, lambda: self._cancel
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
                    if not _is_opti_entry(entry):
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
                    except OSError as e:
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
        except (dk_net.NetError, OSError, RuntimeError) as e:
            return dk_rpc.fail(_tr(f"更新组件失败：{e}", f"Component update failed: {e}"), await self._state())
        finally:
            self._updating_components = False

    async def _unload(self):
        self._cancel = True
        if hasattr(self, "updates"):
            self.updates.close()
        for task in (getattr(self, "_scan_task", None), getattr(self, "_repair_task", None), getattr(self, "_log_guard", None),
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
