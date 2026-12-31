import asyncio
import json
import logging
import os
import py_compile
import re
import socket
import sys
import tempfile
import threading
import types
import unittest

BUILD_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "DeckScale4"))
sys.path.insert(0, BUILD_DIR)


def make_fake_decky(tmp):
    m = types.ModuleType("decky")
    m.DECKY_PLUGIN_SETTINGS_DIR = os.path.join(tmp, "settings")
    m.DECKY_PLUGIN_RUNTIME_DIR = os.path.join(tmp, "runtime")
    m.DECKY_USER_HOME = os.path.join(tmp, "home")
    os.makedirs(m.DECKY_PLUGIN_SETTINGS_DIR, exist_ok=True)
    os.makedirs(m.DECKY_PLUGIN_RUNTIME_DIR, exist_ok=True)
    os.makedirs(m.DECKY_USER_HOME, exist_ok=True)
    m.logger = logging.getLogger("test_decky")
    m.logger.setLevel(logging.CRITICAL)
    m.emitted = []

    async def emit(event, *args):
        m.emitted.append((event, args))

    m.emit = emit
    return m


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


class TestFSR4LiteFixed(unittest.TestCase):
    def setUp(self):
        import ds4_i18n
        ds4_i18n.set_lang("zh")

    def test_01_compile_all_python(self):
        for fn in os.listdir(BUILD_DIR):
            if fn.endswith(".py"):
                py_compile.compile(os.path.join(BUILD_DIR, fn), doraise=True)

    def test_02_no_dead_db1522_in_runtime_files(self):
        runtime_files = [
            "plugin.json", "compat.json", "README.md", "NOTICE", "main.py", "ds4_assets.py", "ds4_native_vk.py",
            "ds4_opti.py", "ds4_watch.py", "ds4_games.py", "ds4_legacy.py",
            "dk_fs.py", "dk_net.py", "dk_process.py", "dk_rpc.py",
            os.path.join("dist", "index.js"),
        ]
        for rel in runtime_files:
            txt = read_text(os.path.join(BUILD_DIR, rel))
            self.assertNotIn("db1522", txt.lower(), f"Found dead db1522 in {rel}")
            self.assertNotIn("fsr4-lite-steam-machine", txt.lower(), f"Found dead repo in {rel}")

    def test_03_overrides_quoting_and_removal(self):
        import ds4_opti

        o1 = ds4_opti.with_override("", "dxgi.dll")
        self.assertEqual(o1, "WINEDLLOVERRIDES=dxgi=n,b %command%")
        self.assertTrue(ds4_opti.has_override(o1, "dxgi.dll"))

        # Dual override (OptiScaler + REFramework): MUST be double-quoted!
        o2 = ds4_opti.with_override(o1, "dinput8.dll")
        self.assertEqual(o2, 'WINEDLLOVERRIDES="dxgi=n,b;dinput8=n,b" %command%')
        self.assertTrue(ds4_opti.has_override(o2, "dxgi.dll"))
        self.assertTrue(ds4_opti.has_override(o2, "dinput8.dll"))
        self.assertEqual(ds4_opti.with_override(o2, "DXGI.dll"), o2)

        # Single-quoted existing override
        o3 = ds4_opti.with_override("WINEDLLOVERRIDES='foo=n,b' %command% -dx12", "dxgi.dll")
        self.assertEqual(o3, 'WINEDLLOVERRIDES="foo=n,b;dxgi=n,b" %command% -dx12')

        # Comma-separated existing override
        o4 = ds4_opti.with_override('WINEDLLOVERRIDES="foo,dxgi=n,b" %command%', "dxgi.dll")
        self.assertEqual(o4, 'WINEDLLOVERRIDES="foo,dxgi=n,b" %command%')
        self.assertTrue(ds4_opti.has_override(o4, "dxgi.dll"))
        self.assertEqual(ds4_opti.without_override(o4, "dxgi.dll"), "WINEDLLOVERRIDES=foo=n,b %command%")

        # Removing one of three preserves quotes around the remaining two
        o5 = 'WINEDLLOVERRIDES="foo=n,b;dxgi=n,b;bar=n,b" %command%'
        self.assertEqual(ds4_opti.without_override(o5, "dxgi.dll"), 'WINEDLLOVERRIDES="foo=n,b;bar=n,b" %command%')

        # Removing both restores original empty string
        r1 = ds4_opti.without_override(o2, "dinput8.dll")
        self.assertEqual(r1, "WINEDLLOVERRIDES=dxgi=n,b %command%")
        r2 = ds4_opti.without_override(r1, "dxgi.dll", "")
        self.assertEqual(r2, "")

        # Upstream v2.2.53 edge cases: repair unquoted/mixed-quote multi-overrides & preserve spaces in other args
        for broken in ("WINEDLLOVERRIDES=dxgi=n,b;dinput8=n,b %command%", "WINEDLLOVERRIDES='dxgi=n,b';dinput8=n,b %command%"):
            self.assertEqual(ds4_opti.with_override(broken, "dxgi.dll"), 'WINEDLLOVERRIDES="dxgi=n,b;dinput8=n,b" %command%')
        self.assertEqual(
            ds4_opti.without_override("WINEDLLOVERRIDES='dxgi=n,b;version=n,b' %command%", "dxgi.dll", ""),
            "WINEDLLOVERRIDES=version=n,b %command%",
        )
        trainer = "WINEDLLOVERRIDES=dxgi=n,b CMD=~/\"a  b.bat 'c  d.exe'\" %command%"
        self.assertEqual(
            ds4_opti.with_override(trainer, "dinput8.dll"),
            "WINEDLLOVERRIDES=\"dxgi=n,b;dinput8=n,b\" CMD=~/\"a  b.bat 'c  d.exe'\" %command%",
        )
        self.assertEqual(
            ds4_opti.without_override(trainer, "dxgi.dll", ""),
            "CMD=~/\"a  b.bat 'c  d.exe'\" %command%",
        )

    def test_04_optipatcher_rolling_detection(self):
        import ds4_assets

        releases_v1 = [
            {
                "tag_name": "v0.42", "draft": False, "prerelease": False,
                "published_at": "2026-10-18T12:28:51Z",
                "assets": [{
                    "name": "OptiPatcher_v0.42.asi",
                    "browser_download_url": "https://github.com/optiscaler/OptiPatcher/releases/download/v0.42/OptiPatcher_v0.42.asi",
                    "size": 107520, "state": "uploaded",
                    "digest": "sha256:" + "1" * 64, "updated_at": "2026-10-18T12:28:51Z",
                }],
            },
            {
                "tag_name": "rolling", "draft": False, "prerelease": False,
                "published_at": "2026-10-10T00:00:00Z",
                "assets": [{
                    "name": "OptiPatcher.asi",
                    "browser_download_url": "https://github.com/optiscaler/OptiPatcher/releases/download/rolling/OptiPatcher.asi",
                    "size": 115000, "state": "uploaded",
                    "digest": "sha256:" + "a" * 64, "updated_at": "2026-12-14T00:12:40Z",
                }],
            },
        ]
        s1 = ds4_assets.newest_optipatcher(releases_v1)
        self.assertEqual(s1["tag"], "rolling-" + "a" * 12)
        releases_v2 = json.loads(json.dumps(releases_v1))
        releases_v2[1]["assets"][0]["digest"] = "sha256:" + "b" * 64
        releases_v2[1]["assets"][0]["updated_at"] = "2026-12-15T00:12:40Z"
        s2 = ds4_assets.newest_optipatcher(releases_v2)
        self.assertEqual(s2["tag"], "rolling-" + "b" * 12)
        self.assertNotEqual(s1["tag"], s2["tag"])

    def test_05_bundled_reframework_and_optiscaler_label(self):
        import ds4_assets

        self.assertEqual(
            ds4_assets.label(ds4_assets.OPTISCALER["name"]),
            "OptiScaler v10.0.1-pre1 (Dec 30, 2026)",
        )
        self.assertEqual(ds4_assets.OPTIPATCHER["tag"], "v0.45")
        with tempfile.TemporaryDirectory() as tmp:
            arc = os.path.join(BUILD_DIR, "assets", "REFramework.zip")
            tag = ds4_assets.bootstrap_reframework(tmp, arc)
            self.assertEqual(tag, ds4_assets.REFRAMEWORK["tag"])
            dll = ds4_assets.reframework_path(tmp)
            with open(dll, "rb") as f:
                self.assertEqual(f.read(2), b"MZ")
            with open(os.path.join(tmp, "reframework", "latest.txt"), "w", encoding="utf-8") as f:
                f.write("nightly-01499-" + "f" * 40)
            self.assertEqual(ds4_assets.bootstrap_reframework(tmp, arc), "nightly-01499-" + "f" * 40)

    def test_06_compat_json_integrity(self):
        import ds4_opti

        path = os.path.join(BUILD_DIR, "compat.json")
        data = json.loads(read_text(path))
        self.assertGreaterEqual(data.get("schema", 1), 2)
        self.assertRegex(data["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertGreaterEqual(data["date"], "2026-12-29")
        names = [g[0] for g in data["games"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertGreaterEqual(len(names), 681)
        self.assertIn("DLSS", ds4_opti.compat_text("Silver Palace", "SilverPalace.exe", path))
        self.assertIn("FSR3.1", ds4_opti.compat_text("Yakuza Kiwami 2", "YakuzaKiwami2.exe", path))
        self.assertTrue(ds4_opti.needs_optipatcher("FINAL FANTASY XVI", "ffxvi.exe", path))
        self.assertTrue(ds4_opti.needs_optipatcher("Yakuza Kiwami 2", "YakuzaKiwami2.exe", path))
        self.assertIn("DLSS", ds4_opti.compat_text("Dead Space (2023)", "Dead Space.exe", path))
        self.assertIn("DLSS", ds4_opti.compat_text("The Witcher 3: Wild Hunt", "witcher3.exe", path))
        self.assertTrue(ds4_opti.needs_optipatcher("Doom Eternal", "DOOMEternalx64vk.exe", path))
        self.assertTrue(ds4_opti.needs_reframework("Monster Hunter Wilds", "MonsterHunterWilds.exe"))
        # Linux-aware ➖ status checks
        self.assertIn("DLSS", ds4_opti.compat_text("Wolfenstein: Youngblood", "Youngblood_x64vk.exe", path))
        self.assertIn("无法运行", ds4_opti.compat_text("Minecraft RTX", "Minecraft.Windows.exe", path))
        for exe in ("re2.exe", "re3.exe", "re4.exe", "re7.exe", "re8.exe"):
            self.assertTrue(ds4_opti.not_working(exe), f"{exe} should be blocked")
        self.assertEqual(ds4_opti.not_working("re9.exe"), "")

    def test_07_hdr_tool_single_pass_and_lite_ran(self):
        import ds4_opti

        with tempfile.TemporaryDirectory() as tmp:
            write_bytes(os.path.join(tmp, "dxgi.dll"), b"\x00" * 100 + b"crosire's ReShade" + b"\x00" * 100)
            self.assertEqual(ds4_opti.hdr_tool(tmp), ("reshade", "dxgi.dll"))
            write_bytes(os.path.join(tmp, "dxgi.dll"), b"\x00" * 100 + b"Kaldaien" + b"\x00" * 100)
            self.assertEqual(ds4_opti.hdr_tool(tmp), ("specialk", "dxgi.dll"))

        bad_log = "\n".join([
            "[00:00:01] Hooked ffxProvider_FSR4Lite_Int8",
            "[00:00:02] Loading amdxcffx64.dll",
            "[00:00:02] Failed to load amdxcffx64.dll",
            "[00:00:03] Render Resolution: 1280x720, Display Resolution 1920x1080",
        ])
        self.assertFalse(ds4_opti.lite_ran(bad_log))
        good_log = "\n".join([
            "[00:00:01] Hooked ffxProvider_FSR4Lite_Int8",
            "[00:00:02] Loaded amdxcffx64.dll successfully",
            "[00:00:03] Created driver upscaler context",
        ])
        self.assertTrue(ds4_opti.lite_ran(good_log))

    def test_08_install_repair_update_uninstall_partial_retry_and_logs(self):
        import ds4_opti

        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            game = os.path.join(tmp, "game")
            fsr4_dir = os.path.join(tmp, "fsr4")
            os.makedirs(pkg)
            os.makedirs(game)
            os.makedirs(fsr4_dir)
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ" + b"OptiScaler" * 100)
            with open(os.path.join(pkg, "OptiScaler.ini"), "w", encoding="utf-8") as f:
                f.write("[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        "[Menu]\r\n; FPS Overlay font size in pixels\r\nFpsOverlayFontSize=auto\r\n"
                        "[Hotfix]\r\nCheckForUpdate=auto\r\n")
            write_bytes(os.path.join(pkg, "a.dll"), b"NEW_A")
            write_bytes(os.path.join(pkg, "b.dll"), b"NEW_B")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            f2 = os.path.join(fsr4_dir, "amdvkffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(f2, b"VK")
            write_bytes(os.path.join(game, "game.exe"), b"MZ")
            write_bytes(os.path.join(game, "a.dll"), b"ORIG_A")
            write_bytes(os.path.join(game, "b.dll"), b"ORIG_B")

            settings = {"watermark": False, "overlay": True, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": 0.4}
            m = ds4_opti.install(game, "game.exe", pkg, [f1, f2], settings, upscalers=[], build="b1")
            self.assertEqual(m["proxy"], "dxgi.dll")
            self.assertEqual(set(m["backups"]), {"a.dll", "b.dll"})
            ini_initial = read_text(os.path.join(game, "OptiScaler.ini"))
            self.assertIn("CheckForUpdate=false", ini_initial)
            self.assertNotIn("CheckForUpdate=auto", ini_initial)

            # Simulate an already-installed game with CheckForUpdate=auto and verify apply_settings() disables it
            ds4_opti.set_ini(os.path.join(game, "OptiScaler.ini"), [("Hotfix", "CheckForUpdate", "auto")])
            self.assertIn("CheckForUpdate=auto", read_text(os.path.join(game, "OptiScaler.ini")))
            ds4_opti.apply_settings(game, settings)
            self.assertIn("CheckForUpdate=false", read_text(os.path.join(game, "OptiScaler.ini")))
            self.assertNotIn("CheckForUpdate=auto", read_text(os.path.join(game, "OptiScaler.ini")))

            # Delete OptiScaler.ini and verify repair() restores it WITH game_inputs
            os.remove(os.path.join(game, "OptiScaler.ini"))
            fixed = ds4_opti.repair(game, pkg, [f1, f2], settings, upscalers=[])
            self.assertIn("OptiScaler.ini", fixed)
            ini_txt = read_text(os.path.join(game, "OptiScaler.ini"))
            self.assertIn("Fsr2Pattern=true", ini_txt)
            self.assertIn("Fsr3Pattern=true", ini_txt)
            self.assertIn("FPS Overlay font size", ini_txt)

            # Empty-log head bug regression test
            log_path = os.path.join(game, "OptiScaler.log")
            write_bytes(log_path, b"")
            self.assertEqual(ds4_opti.read_log(game), "")
            write_bytes(log_path, b"[00:00:01] First session line\n")
            self.assertIn("First session line", ds4_opti.read_log(game))
            write_bytes(log_path, b"[00:00:09] Second session line with more bytes than before!\n")
            txt2 = ds4_opti.read_log(game)
            self.assertIn("Second session", txt2)
            self.assertNotIn("First session", txt2)

            # Uninstall restores both backups cleanly
            ds4_opti.uninstall(game)
            with open(os.path.join(game, "a.dll"), "rb") as f:
                self.assertEqual(f.read(), b"ORIG_A")
            with open(os.path.join(game, "b.dll"), "rb") as f:
                self.assertEqual(f.read(), b"ORIG_B")
            self.assertFalse(os.path.exists(os.path.join(game, "dxgi.dll")))
            self.assertFalse(os.path.exists(os.path.join(game, ".fsr4lite")))

    def test_09_sml_watch_websocket_buffering_and_ping(self):
        import ds4_watch

        def ws_frame(op, payload, fin=True):
            return bytes([(0x80 if fin else 0x00) | op, len(payload)]) + payload

        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(1)

        def serve():
            conn, _ = srv.accept()
            conn.recv(4096)
            p1 = ws_frame(0x1, b'{"id":1,', fin=False)
            ping = ws_frame(0x9, b"hi", fin=True)
            p2 = ws_frame(0x0, b'"result":{"ok":true}}', fin=True)
            conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n\r\n" + p1 + ping + p2)
            conn.close()
            srv.close()

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        cdp = ds4_watch.Cdp(f"ws://127.0.0.1:{port}/devtools/page/1", 5)
        try:
            self.assertEqual(cdp.recv(), {"id": 1, "result": {"ok": True}})
        finally:
            cdp.close()
            t.join(timeout=2)

    def test_10_fsr4_games_and_legacy_cleanup(self):
        import dk_fs
        import ds4_games
        import ds4_legacy

        with tempfile.TemporaryDirectory() as tmp:
            vdf = os.path.join(tmp, "steamapps", "libraryfolders.vdf")
            os.makedirs(os.path.dirname(vdf), exist_ok=True)
            with open(vdf, "w", encoding="utf-8") as f:
                f.write('"libraryfolders"\n{\n  "0"\n  {\n    "path" "' + tmp.replace("\\", "\\\\")
                        + '"\n    "apps"\n    {\n      "12345" "100"\n    }\n  }\n}\n')
            self.assertEqual(len(ds4_games.libraries(tmp)), 1)
            la = ds4_games.library_apps(tmp)
            self.assertIn("12345", la[os.path.realpath(tmp)])

            # Legacy v1.x cleanup test
            gdir = os.path.join(tmp, "g")
            os.makedirs(gdir)
            shim = os.path.join(gdir, "amdxc64.dll")
            write_bytes(shim, b"LEGACY_SHIM")
            mpath = os.path.join(tmp, "manifest.json")
            dk_fs.write_json(mpath, {
                "12345": {
                    "target_dir": gdir,
                    "files": {"amdxc64.dll": dk_fs.sha256_file(shim)},
                    "launch_original": "",
                    "launch_applied": "WINEDLLOVERRIDES=amdxc64=n,b %command%",
                }
            })
            mf = ds4_legacy.Manifest(mpath)
            res = ds4_legacy.disable(mf, 12345, "WINEDLLOVERRIDES=amdxc64=n,b %command%")
            self.assertEqual(res["launch_options"], "")
            self.assertEqual(res["kept"], [])
            self.assertFalse(os.path.exists(shim))

    def test_11_main_plugin_reframework_and_gta_flow(self):
        import ds4_assets

        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            # Stage fake ready OptiScaler + AMD files in runtime dir
            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", ds4_assets.OPTISCALER["name"])
            os.makedirs(opti_dir, exist_ok=True)
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ" + b"OptiScaler" * 50)
            with open(os.path.join(opti_dir, "OptiScaler.ini"), "w", encoding="utf-8") as f:
                f.write("[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        "[Menu]\r\n; FPS Overlay font size\r\nFpsOverlayFontSize=auto\r\n")
            with open(os.path.join(rt, "optiscaler", "latest.txt"), "w", encoding="utf-8") as f:
                f.write(ds4_assets.OPTISCALER["name"])
            # Create dummy game dir for Monster Hunter Wilds (needs REFramework!)
            mhw_dir = os.path.join(tmp, "mhw")
            os.makedirs(mhw_dir)
            write_bytes(os.path.join(mhw_dir, "MonsterHunterWilds.exe"), b"MZ")
            # Create dummy game dir for GTA V Enhanced (3240220, BattlEye Story Mode)
            gta_dir = os.path.join(tmp, "gta")
            os.makedirs(gta_dir)
            write_bytes(os.path.join(gta_dir, "GTA5_Enhanced.exe"), b"MZ")

            # Stage a legacy settings.json with old auto_update=True to verify it loads cleanly and is ignored
            with open(os.path.join(fake_decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json"), "w", encoding="utf-8") as f:
                json.dump({"auto_update": True, "session_toast": True}, f)

            async def run_lifecycle():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                p.assets_ok = True
                # Create fake fsr4 source files for install()
                os.makedirs(os.path.join(rt, "fsr4"), exist_ok=True)
                write_bytes(os.path.join(rt, "fsr4", "amdxcffx64.dll"), b"DX12")
                write_bytes(os.path.join(rt, "fsr4", "amdvkffx64.dll"), b"VK")

                self.assertFalse(p.settings["freeze_catcher"])
                self.assertNotIn("auto_update", p.settings)
                for removed in ("_update_loop", "_check_builds", "_check_builds_now", "_update_games", "check_optiscaler"):
                    self.assertFalse(hasattr(p, removed), f"Update method still present on Plugin: {removed}")
                for removed in ("update_optiscaler", "update_reframework", "update_optipatcher"):
                    self.assertFalse(hasattr(ds4_assets, removed), f"Update fn still present in ds4_assets: {removed}")
                import ds4_opti
                for removed in ("update_opti", "update_reframework"):
                    self.assertFalse(hasattr(ds4_opti, removed), f"Update fn still present in ds4_opti: {removed}")
                self.assertFalse(p._session_event.is_set())
                self.assertFalse(os.path.exists(os.path.join(rt, "reframework")))

                rdr_dir = os.path.join(tmp, "steamapps", "common", "Red Dead Redemption 2")
                os.makedirs(rdr_dir)
                write_bytes(os.path.join(rdr_dir, "RDR2.exe"), b"MZ")
                rdr_xml_dir = os.path.join(tmp, "steamapps", "compatdata", "1174180", "pfx", "drive_c",
                                           "users", "steamuser", "Documents", "Rockstar Games",
                                           "Red Dead Redemption 2", "Settings")
                os.makedirs(rdr_xml_dir)
                with open(os.path.join(rdr_xml_dir, "system.xml"), "w", encoding="utf-8") as f:
                    f.write("<Settings><advancedGraphics><API>kSettingAPI_Vulkan</API></advancedGraphics></Settings>")

                p.games = [
                    {"appid": 2246340, "name": "Monster Hunter Wilds", "install_dir": mhw_dir,
                     "exe_dir": mhw_dir, "exe_name": "MonsterHunterWilds.exe", "upscalers": ["FSR 3.1"],
                     "anticheat": "", "nonsteam": False, "manual_optiscaler": False, "ubisoft": False,
                     "bits32": False, "hdr": ""},
                    {"appid": 3240220, "name": "Grand Theft Auto V Enhanced", "install_dir": gta_dir,
                     "exe_dir": gta_dir, "exe_name": "GTA5_Enhanced.exe", "upscalers": ["DLSS", "FSR 3.1"],
                     "anticheat": "BattlEye", "nonsteam": False, "manual_optiscaler": False, "ubisoft": False,
                     "bits32": False, "hdr": ""},
                    {"appid": 1174180, "name": "Red Dead Redemption 2", "install_dir": rdr_dir,
                     "exe_dir": rdr_dir, "exe_name": "RDR2.exe", "upscalers": ["DLSS", "FSR 2"],
                     "anticheat": "", "nonsteam": False, "manual_optiscaler": False, "ubisoft": False,
                     "bits32": False, "hdr": ""},
                ]

                # Enable RDR2 -> installs as pinned winmm.dll; launcher exit with no log must NOT switch to dxgi.dll
                r_rdr = await p.enable_game(1174180, "")
                self.assertTrue(r_rdr["ok"], r_rdr)
                self.assertEqual(p.registry["1174180"]["proxy"], "winmm.dll")
                diag = p._diagnose(1174180)
                self.assertTrue(diag["rdr2_vulkan"])
                with open(os.path.join(rdr_xml_dir, "system.xml"), "w", encoding="utf-8") as f:
                    f.write("<Settings><advancedGraphics><API>kSettingAPI_DX12</API></advancedGraphics></Settings>")
                self.assertFalse(p._diagnose(1174180)["rdr2_vulkan"])

                # Starting managed game wakes _session_event; exiting without log keeps winmm.dll and clears event
                p.registry["1174180"]["installed_at"] = 1.0
                await p.session_started(1174180)
                self.assertTrue(p._session_event.is_set())
                end_rdr = await p.session_ended(1174180, r_rdr["launch_options"])
                self.assertTrue(end_rdr["ok"])
                self.assertEqual(p.registry["1174180"]["proxy"], "winmm.dll")
                self.assertNotIn("retry", end_rdr)
                self.assertFalse(p._session_event.is_set())
                await p.disable_game(1174180, r_rdr["launch_options"])

                # Enable Monster Hunter Wilds -> offline REFramework nightly-01481 + QUOTED WINEDLLOVERRIDES!
                r_mhw = await p.enable_game(2246340, "")
                self.assertTrue(r_mhw["ok"], r_mhw)
                self.assertEqual(r_mhw["launch_options"], 'WINEDLLOVERRIDES="dxgi=n,b;dinput8=n,b" %command%')
                self.assertTrue(os.path.isfile(os.path.join(mhw_dir, "dinput8.dll")))
                self.assertTrue(os.path.isfile(os.path.join(mhw_dir, "dxgi.dll")))

                # Disable Monster Hunter Wilds -> cleanly restores empty launch options & removes files
                d_mhw = await p.disable_game(2246340, r_mhw["launch_options"])
                self.assertTrue(d_mhw["ok"], d_mhw)
                self.assertEqual(d_mhw["launch_options"], "")
                self.assertFalse(os.path.exists(os.path.join(mhw_dir, "dinput8.dll")))
                self.assertFalse(os.path.exists(os.path.join(mhw_dir, "dxgi.dll")))

                # Enable GTA V Enhanced -> adds -nobattleye
                r_gta = await p.enable_game(3240220, "")
                self.assertTrue(r_gta["ok"], r_gta)
                self.assertEqual(r_gta["launch_options"], "WINEDLLOVERRIDES=dxgi=n,b %command% -nobattleye")
                d_gta = await p.disable_game(3240220, r_gta["launch_options"])
                self.assertTrue(d_gta["ok"], d_gta)
                self.assertEqual(d_gta["launch_options"], "")

                # session_started on unmanaged game does NOT spawn _watch_exe
                res_s = await p.session_started(999999)
                self.assertTrue(res_s["ok"])
                self.assertNotIn(999999, p._watchers)

                # session_ended with launch_options=None does not crash or emit launch_options
                res_e = await p.session_ended(999999, None)
                self.assertTrue(res_e["ok"])

                await p._unload()

            asyncio.run(run_lifecycle())

    def test_12_frontend_js_syntax_and_css(self):
        import ds4_opti
        self.assertEqual(ds4_opti.DEFAULT_HEIGHT, 800)
        self.assertEqual(ds4_opti.LOG_TRIM, 32 * 1024 * 1024)

        js = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        self.assertNotIn("sourceMappingURL", js)
        self.assertIn("nightly-01481", js)
        self.assertNotIn("nightly-01476", js)
        self.assertNotIn("nightly-01473", js)
        self.assertNotIn("Nightly 01471", js)
        self.assertNotIn("db1522", js)
        # Zero donation code / Ko-fi / component update-check remnants
        for forbidden in ("ko-fi", "KOFI", "openWeb", "NavigateToExternalWeb", "Buy me a coffee",
                          "Support Steam Machine Life", ".sml-linklabel.kofi",
                          "check_optiscaler", "checkOptiscaler", "auto_update", "opti_note", "games_updated"):
            self.assertNotIn(forbidden, js)
        # Chinese UI, conflict checks & native Vulkan support present
        for expected in ("正在运行", "游戏库", "检查配置", "mako-run", "rdr2_vulkan",
                         "native_vk", "FSR4UP_LOG", "fsr4up-vk", "暂不支持原生 FSR 4"):
            self.assertIn(expected, js)
        self.assertEqual(js.count('SP_JSX.jsx("style"'), 1)

        # Balanced delimiter & string & template literal check
        stack = []
        pairs = {")": "(", "]": "[", "}": "{"}
        i, n = 0, len(js)
        in_str = None
        while i < n:
            c = js[i]
            if in_str:
                if c == "\\":
                    i += 2
                    continue
                if in_str == "`" and c == "$" and i + 1 < n and js[i + 1] == "{":
                    stack.append("${")
                    in_str = None
                    i += 2
                    continue
                if c == in_str:
                    in_str = None
                i += 1
                continue
            if c == "/" and i + 1 < n and js[i + 1] == "/":
                nl = js.find("\n", i)
                i = n if nl < 0 else nl + 1
                continue
            if c == "/" and i + 1 < n and js[i + 1] == "*":
                end = js.find("*/", i + 2)
                self.assertGreater(end, 0)
                i = end + 2
                continue
            if c == "/":
                prev = js[:i].rstrip()
                if prev and prev[-1] in "(=,:!&|?{;[":
                    i += 1
                    in_cc = False
                    while i < n:
                        rc = js[i]
                        if rc == "\\":
                            i += 2
                            continue
                        if rc == "[":
                            in_cc = True
                        elif rc == "]":
                            in_cc = False
                        elif rc == "/" and not in_cc:
                            i += 1
                            while i < n and js[i].isalpha():
                                i += 1
                            break
                        i += 1
                    continue
            if c in "\"'`":
                in_str = c
                i += 1
                continue
            if c in "([{":
                stack.append(c)
            elif c in ")]}":
                self.assertTrue(stack, f"Unexpected {c} at {i}")
                top = stack.pop()
                if c == "}" and top == "${":
                    in_str = "`"
                else:
                    self.assertEqual(top, pairs[c], f"Mismatched {top} vs {c} at {i}")
            i += 1
        self.assertIsNone(in_str)
        self.assertEqual(stack, [])

        # Verify CSS cleanliness & coverage
        css_m = re.search(r"const CSS = `([\s\S]*?)`;", js)
        self.assertIsNotNone(css_m)
        css = css_m.group(1)
        self.assertEqual(css.count(".ds4-chev {"), 1)
        self.assertNotIn("sml-", js)
        for dead in (".sml-hero", ".sml-art", ".sml-stats", ".sml-top", ".sml-nowhead", ".sml-thumb"):
            self.assertNotIn(dead, css)
        # Ensure every className="sml-..." / "ds4-..." in JSX has a matching selector in CSS
        css_classes = set(re.findall(r"\.((?:sml|ds4)-[a-z0-9-]+)", css))
        js_no_css = js[:css_m.start()] + js[css_m.end():]
        used_classes = set(re.findall(r"\b((?:sml|ds4)-[a-z0-9-]+)\b", js_no_css))
        missing = used_classes - css_classes
        self.assertEqual(missing, set(), f"Missing CSS rules for: {missing}")
        for layout_token in ("ds4-titlebar", "ds4-title-back", "ds4-seg", "ds4-metric", "ds4-aboutcard",
                             "quickAccessControlsClasses", 'langAttr: "zh-CN"', 'langAttr: "en"',
                             "Noto Sans CJK SC", "font-synthesis: none",
                             "check_plugin_update", "download_plugin_update", "update_components"):
            self.assertIn(layout_token, js)
        self.assertNotIn("SML Barlow Condensed", js)
        self.assertNotIn("const BARLOW", js)
        self.assertNotRegex(css, r"font-weight:\s*(600|700)\b")

    def test_13_native_vk_profiles_and_shortcuts(self):
        import ds4_games
        import main
        import ds4_native_vk

        def vdf_str(k, v):
            return b"\x01" + k.encode() + b"\x00" + v.encode() + b"\x00"

        def vdf_u32(k, v):
            return b"\x02" + k.encode() + b"\x00" + int(v).to_bytes(4, "little")

        def vdf_entry(idx, appid, name, exe, startdir="", launch=""):
            return (b"\x00" + str(idx).encode() + b"\x00"
                    + vdf_u32("appid", appid)
                    + vdf_str("AppName", name)
                    + vdf_str("Exe", f'"{exe}"')
                    + vdf_str("StartDir", f'"{startdir}"')
                    + vdf_str("LaunchOptions", launch)
                    + b"\x08")

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Savage Wind AppImage
            sw_dir = os.path.join(tmp, "SavageWind")
            sw_exe = os.path.join(sw_dir, "Savage_Wind-x86_64.AppImage")
            write_bytes(sw_exe, b"\x7fELF" + b"\x00" * 60)

            # 2. Longshot ELF + longshot_vk.so
            ls_dir = os.path.join(tmp, "Longshot", "bin")
            ls_exe = os.path.join(ls_dir, "longshot")
            write_bytes(ls_exe, b"\x7fELF" + b"\x00" * 60)
            write_bytes(os.path.join(ls_dir, "longshot_vk.so"), b"\x7fELF")

            # 3. Longshot WITHOUT longshot_vk.so (must NOT match)
            ls_bad = os.path.join(tmp, "LongshotBad", "longshot")
            write_bytes(ls_bad, b"\x7fELF" + b"\x00" * 60)

            # 4. totk-pc-recomp Linux native ELF
            totk_dir = os.path.join(tmp, "totk-pc-recomp")
            totk_exe = os.path.join(totk_dir, "totk")
            write_bytes(totk_exe, b"\x7fELF" + b"\x00" * 60)
            write_bytes(os.path.join(totk_dir, "totk.ini"), b"scene_upscaler = fsr4\n")

            # 5. UltraTears AppImage (must be recognized as unsupported, NOT totk-recomp)
            ut_dir = os.path.join(tmp, "UltraTears")
            ut_exe = os.path.join(ut_dir, "UltraTears-0.4.0-x86_64.AppImage")
            write_bytes(ut_exe, b"\x7fELF" + b"\x00" * 60)

            # 6. Windows totk.exe (must stay on Windows OptiScaler path, NOT native_vk)
            win_totk_dir = os.path.join(tmp, "totk-win")
            win_totk_exe = os.path.join(win_totk_dir, "totk.exe")
            write_bytes(win_totk_exe, b"MZ" + b"\x00" * 62)

            # 7. Emulators (must be ignored by native_vk even if shortcut name says Zelda)
            cemu_exe = os.path.join(tmp, "Emulators", "Cemu-2.0-x86_64.AppImage")
            ryu_exe = os.path.join(tmp, "Emulators", "Ryujinx.AppImage")
            write_bytes(cemu_exe, b"\x7fELF" + b"\x00" * 60)
            write_bytes(ryu_exe, b"\x7fELF" + b"\x00" * 60)

            steam = os.path.join(tmp, "Steam")
            sc_path = os.path.join(steam, "userdata", "1001", "config", "shortcuts.vdf")
            vdf = (b"\x00shortcuts\x00"
                   + vdf_entry(0, 3000000001, "Breath of the Wild (Savage Wind)", sw_exe, sw_dir)
                   + vdf_entry(1, 3000000002, "Ocarina of Time (Longshot)", ls_exe, ls_dir)
                   + vdf_entry(2, 3000000003, "Longshot No VK", ls_bad, os.path.dirname(ls_bad))
                   + vdf_entry(3, 3000000004, "Tears of the Kingdom Recomp", totk_exe, totk_dir)
                   + vdf_entry(4, 3000000005, "Tears of the Kingdom UltraTears", ut_exe, ut_dir)
                   + vdf_entry(5, 3000000006, "TotK Windows", win_totk_exe, win_totk_dir)
                   + vdf_entry(6, 3000000007, "Breath of the Wild", cemu_exe, os.path.dirname(cemu_exe))
                   + vdf_entry(7, 3000000008, "Tears of the Kingdom", ryu_exe, os.path.dirname(ryu_exe))
                   + b"\x08\x08")
            write_bytes(sc_path, vdf)

            # Original shortcuts() still returns ONLY Windows .exe
            win_sc = ds4_games.shortcuts(steam)
            self.assertEqual([a for a, _, _ in win_sc], [3000000006])

            # native_shortcuts() returns non-.exe shortcuts; scan_library filters to profiles
            scanned = {g["appid"]: g for g in main.scan_library(steam)}
            self.assertEqual(scanned[3000000001]["native_profile"], "savagewind")
            self.assertEqual(scanned[3000000001]["native_deploy"], "env")
            self.assertEqual(scanned[3000000002]["native_profile"], "longshot")
            self.assertEqual(scanned[3000000002]["native_deploy"], "drop_in")
            self.assertNotIn(3000000003, scanned)
            self.assertEqual(scanned[3000000004]["native_profile"], "totk-recomp")
            self.assertTrue(scanned[3000000004]["native_experimental"])
            self.assertEqual(scanned[3000000005]["native_profile"], "ultratears")
            self.assertEqual(scanned[3000000005]["native_deploy"], "unsupported")
            self.assertTrue(scanned[3000000005]["broken"])
            # Windows totk.exe stays on original OptiScaler path
            self.assertIn(3000000006, scanned)
            self.assertFalse(scanned[3000000006].get("native_vk", False))
            # Emulators are never matched
            self.assertNotIn(3000000007, scanned)
            self.assertNotIn(3000000008, scanned)

            # totk binary inside an UltraTears folder must still classify as ultratears, never totk-recomp
            ut_totk = os.path.join(ut_dir, "totk")
            write_bytes(ut_totk, b"\x7fELF" + b"\x00" * 60)
            self.assertEqual(ds4_native_vk.match_profile(ut_totk)["id"], "ultratears")

            # Real-world Steam Deck deployed filenames & installer/helper exclusion regression
            # 1. Must be excluded from totk-recomp (even when totk.ini is in the same directory)
            totk_real = os.path.join(tmp, "Games", "TotK")
            write_bytes(os.path.join(totk_real, "totk.ini"), b"scene_upscaler = fsr4\n")
            excluded_paths = [
                os.path.join(tmp, "Games", "ZeldaRecomp", "TOTK", "TotK-Setup-0.5.4-rc1-x86_64-pgo.AppImage"),
                os.path.join(tmp, "Downloads", "TotK-Setup-x86_64.AppImage"),
                os.path.join(totk_real, "totk_xlate"),
                os.path.join(totk_real, "totk-config"),
                os.path.join(totk_real, "totk-installer"),
                os.path.join(totk_real, "totk-updater"),
            ]
            for p in excluded_paths:
                write_bytes(p, b"\x7fELF" + b"\x00" * 60)
                base_low = os.path.basename(p).lower()
                siblings_low = {n.lower() for n in os.listdir(os.path.dirname(p))}
                self.assertFalse(
                    ds4_native_vk._match_totk_recomp(p, os.path.dirname(p), base_low, "", siblings_low),
                    f"Installer/helper must NOT match _match_totk_recomp: {p}",
                )
                self.assertIsNone(ds4_native_vk.match_profile(p), f"Installer/helper must NOT match any profile: {p}")

            # UltraTears.AppImage stays owned by ultratears and rejected by _match_totk_recomp
            ut_plain = os.path.join(tmp, "Games", "ZeldaRecomp", "UltraTears.AppImage")
            write_bytes(ut_plain, b"\x7fELF" + b"\x00" * 60)
            self.assertFalse(
                ds4_native_vk._match_totk_recomp(ut_plain, os.path.dirname(ut_plain), "ultratears.appimage", "", {"ultratears.appimage"})
            )
            self.assertEqual(ds4_native_vk.match_profile(ut_plain)["id"], "ultratears")

            # 2. Real TotK game executables must match totk-recomp (drop_in, experimental)
            for name in ("totk", "totk-recomp", "totk-pc-recomp", "totk_recomp", "totk.x86_64", "my-totk-build"):
                p = os.path.join(totk_real, name)
                write_bytes(p, b"\x7fELF" + b"\x00" * 60)
                prof = ds4_native_vk.match_profile(p)
                self.assertIsNotNone(prof, f"Expected totk-recomp match for {name}")
                self.assertEqual(prof["id"], "totk-recomp")
                self.assertEqual(prof["deploy"], "drop_in")
                self.assertTrue(prof["experimental"])

            # 3. Savage Wind 0.7.1-beta.1 nightly AppImage regression (savagewind, env mode)
            sw_nightly = os.path.join(
                tmp, "Games", "ZeldaRecomp", "BOTW",
                "Savage_Wind-0.7.1-beta.1-nightly.202612192309-x86_64.AppImage",
            )
            write_bytes(sw_nightly, b"\x7fELF" + b"\x00" * 60)
            sw_prof = ds4_native_vk.match_profile(sw_nightly)
            self.assertIsNotNone(sw_prof)
            self.assertEqual(sw_prof["id"], "savagewind")
            self.assertEqual(sw_prof["deploy"], "env")
            self.assertEqual(sw_prof["env_var"], "SAVAGEWIND_FSR4_LIB")

    def test_14_native_vk_env_launch_options(self):
        import ds4_native_vk

        so_sp = "/home/deck/my games/fsr4/amd_fidelityfx_upscaler_vk.so"
        log_sp = "/home/deck/my data/logs/fsr4up-1.log"
        env_map = {"SAVAGEWIND_FSR4_LIB": so_sp, "FSR4UP_LOG": log_sp}

        # 1. Empty launch options -> injects vars + %command% -> restores empty
        applied1 = ds4_native_vk.with_env_vars("", env_map)
        self.assertEqual(applied1, f'SAVAGEWIND_FSR4_LIB="{so_sp}" FSR4UP_LOG="{log_sp}" %command%')
        self.assertTrue(ds4_native_vk.has_env_var(applied1, "SAVAGEWIND_FSR4_LIB"))
        self.assertTrue(ds4_native_vk.has_env_var(applied1, "FSR4UP_LOG"))
        self.assertEqual(ds4_native_vk.extract_env_var(applied1, "SAVAGEWIND_FSR4_LIB"), so_sp)
        self.assertEqual(ds4_native_vk.without_env_vars(applied1, env_map.keys(), "", applied1), "")

        # 2. Existing %command% + multiple env vars + quoted spaces + trailing game args
        orig2 = 'APPIMAGE_EXTRACT_AND_RUN=1 SAVAGEWIND_DATA_ROOT="/run/media/My SD/savage wind" %command% --fullscreen'
        applied2 = ds4_native_vk.with_env_vars(orig2, env_map)
        self.assertIn('APPIMAGE_EXTRACT_AND_RUN=1', applied2)
        self.assertIn('SAVAGEWIND_DATA_ROOT="/run/media/My SD/savage wind"', applied2)
        self.assertTrue(applied2.endswith("%command% --fullscreen"))
        self.assertEqual(ds4_native_vk.extract_env_var(applied2, "SAVAGEWIND_DATA_ROOT"),
                         "/run/media/My SD/savage wind")
        self.assertEqual(ds4_native_vk.without_env_vars(applied2, env_map.keys(), orig2, applied2), orig2)

        # 3. User edits launch options AFTER enabling (adds MANGOHUD=1), then uninstalls -> preserves MANGOHUD=1
        edited2 = applied2.replace("%command%", "MANGOHUD=1 %command%")
        restored2 = ds4_native_vk.without_env_vars(edited2, env_map.keys(), orig2, applied2)
        self.assertEqual(
            restored2,
            'APPIMAGE_EXTRACT_AND_RUN=1 SAVAGEWIND_DATA_ROOT="/run/media/My SD/savage wind" MANGOHUD=1 %command% --fullscreen',
        )

        # 4. Existing game args WITHOUT %command% -> places env before %command%, args after, restores original
        orig4 = "--fullscreen --fps 60"
        applied4 = ds4_native_vk.with_env_vars(orig4, env_map)
        self.assertEqual(applied4, f'SAVAGEWIND_FSR4_LIB="{so_sp}" FSR4UP_LOG="{log_sp}" %command% --fullscreen --fps 60')
        self.assertEqual(ds4_native_vk.without_env_vars(applied4, env_map.keys(), orig4, applied4), orig4)
        edited4 = applied4 + " --vsync"
        self.assertEqual(ds4_native_vk.without_env_vars(edited4, env_map.keys(), orig4, applied4),
                         "--fullscreen --fps 60 --vsync")

        # 5. User already had custom SAVAGEWIND_FSR4_LIB before enabling -> restored on uninstall even if edited
        orig5 = 'SAVAGEWIND_FSR4_LIB="/custom/user.so" %command%'
        applied5 = ds4_native_vk.with_env_vars(orig5, env_map)
        self.assertEqual(ds4_native_vk.extract_env_var(applied5, "SAVAGEWIND_FSR4_LIB"), so_sp)
        edited5 = applied5 + " --debug"
        self.assertEqual(ds4_native_vk.without_env_vars(edited5, env_map.keys(), orig5, applied5),
                         'SAVAGEWIND_FSR4_LIB="/custom/user.so" %command% --debug')

    def test_15_native_vk_drop_in_logs_and_proc(self):
        import ds4_native_vk

        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "data")
            src_so = os.path.join(tmp, "bundled.so")
            write_bytes(src_so, b"\x7fELF_PLUGIN_SO_V1")

            ls_dir = os.path.join(tmp, "Longshot", "bin")
            ls_exe = os.path.join(ls_dir, "longshot")
            write_bytes(ls_exe, b"\x7fELF_BIN")
            write_bytes(os.path.join(ls_dir, "longshot_vk.so"), b"\x7fELF_VK")
            game = {"appid": 3001, "name": "Longshot", "install_dir": ls_dir, "nonsteam": True,
                    "launch_exe": ls_exe, **ds4_native_vk.analyze(ls_exe, "Longshot")}

            # A. Preexisting user .so is backed up and restored verbatim on uninstall
            target_so = os.path.join(ls_dir, ds4_native_vk.SO_NAME)
            write_bytes(target_so, b"\x7fELF_USER_ORIGINAL_SO")
            entry, opts = ds4_native_vk.install(game, src_so, data, "")
            self.assertEqual(read_bytes(target_so), b"\x7fELF_PLUGIN_SO_V1")
            self.assertTrue(os.path.isfile(entry["backup_so"]))
            self.assertIn("FSR4UP_LOG=", opts)
            restored = ds4_native_vk.uninstall(entry, opts)
            self.assertEqual(restored, "")
            self.assertEqual(read_bytes(target_so), b"\x7fELF_USER_ORIGINAL_SO")

            # B. User replaces .so manually AFTER install -> uninstall must NOT delete user's newer file
            entry2, opts2 = ds4_native_vk.install(game, src_so, data, "")
            write_bytes(target_so, b"\x7fELF_USER_NEWER_SO")
            ds4_native_vk.uninstall(entry2, opts2)
            self.assertEqual(read_bytes(target_so), b"\x7fELF_USER_NEWER_SO")

            # C. fsr4up-vk log parsing (exact format from auz466/fsr4up-vk src/fsr4up.cpp)
            lite_log = (
                "context: 1280x800 from up to 853x533, flags 0x7, "
                "the INT8 FSR4L-i8 (family 0x90 revision 0x1; AMD's choice for it) network for up to 1920x1080\n"
                "network (re)started: the standard preset\n"
            )
            v, d, s = ds4_native_vk.parse_fsr4up_log(lite_log)
            self.assertEqual(v, "lite")
            self.assertIn("FSR4L-i8", d)
            self.assertIn("853×533 → 1280×800", s)
            self.assertIn("质量", s)

            v2, d2, _ = ds4_native_vk.parse_fsr4up_log(
                "context: 1920x1080 from up to 1280x720, flags 0x7, the INT8 FSR4-i8 (family 0x91 revision 0x1; AMD's choice for it) network for up to 1920x1080\n"
            )
            self.assertEqual(v2, "lite")
            self.assertIn("FSR4-i8", d2)

            v_fp8, d_fp8, _ = ds4_native_vk.parse_fsr4up_log(
                "context: 2560x1440 from up to 1706x960, flags 0x7, the FP8 (RDNA 4) network for up to 3840x2160\n"
            )
            self.assertEqual(v_fp8, "lite")
            self.assertIn("FP8", d_fp8)

            v3, d3, _ = ds4_native_vk.parse_fsr4up_log(
                "no FSR 4.1.2 on this device: it lacks shaderIntegerDotProduct (INT8, FSR4L-i8)\n"
            )
            self.assertEqual(v3, "unsupported")
            self.assertIn("shaderIntegerDotProduct", d3)

            v4, _, _ = ds4_native_vk.parse_fsr4up_log("create failed\n")
            self.assertEqual(v4, "none")

            # D. Native /proc process detection (AppImage via environ APPIMAGE= + ELF via cmdline)
            proc = os.path.join(tmp, "proc")
            sw_app = os.path.join(tmp, "Games", "Savage_Wind.AppImage")
            write_bytes(sw_app, b"\x7fELF")
            write_bytes(os.path.join(proc, "4242", "cmdline"), b"/tmp/.mount_SW/usr/bin/savagewind\x00")
            write_bytes(os.path.join(proc, "4242", "environ"), f"HOME=/home/deck\x00APPIMAGE={sw_app}\x00".encode())
            self.assertTrue(ds4_native_vk.process_running(sw_app, proc=proc))
            self.assertFalse(ds4_native_vk.process_running(ls_exe, proc=proc))
            write_bytes(os.path.join(proc, "4243", "cmdline"), f"{ls_exe}\x00--fullscreen\x00".encode())
            self.assertTrue(ds4_native_vk.process_running(ls_exe, proc=proc))

            # E. Game log resolution (SAVAGEWIND_DATA_ROOT vs default, totk logs/totk.log)
            sw_entry = {
                "native_profile": "savagewind",
                "launch_applied": 'SAVAGEWIND_DATA_ROOT="/mnt/sd/sw data" %command%',
            }
            self.assertEqual(
                ds4_native_vk.game_log_path(sw_entry, "/home/deck"),
                os.path.join("/mnt/sd/sw data", "savagewind.log"),
            )
            self.assertEqual(
                ds4_native_vk.game_log_path({"native_profile": "savagewind"}, "/home/deck"),
                os.path.join("/home/deck", ".local", "share", "savagewind", "savagewind.log"),
            )
            self.assertEqual(
                ds4_native_vk.game_log_path({"native_profile": "totk-recomp", "exe_dir": "/games/totk"}, "/home/deck"),
                os.path.join("/games/totk", "logs", "totk.log"),
            )
            g_v, _, _ = ds4_native_vk.parse_game_log("[info] FSR 4 provider: 4.1.2 (fsr4up-vk) FSR4L-i8 active\n")
            self.assertEqual(g_v, "lite")

    def test_16_main_native_vk_lifecycle_and_windows_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main
            import ds4_native_vk

            fake_so = os.path.join(tmp, "fake_amd_fidelityfx_upscaler_vk.so")
            write_bytes(fake_so, b"\x7fELF_FAKE_FSR4UP_SO")
            main.NATIVE_VK_SO = fake_so

            sw_dir = os.path.join(tmp, "Games", "SavageWind")
            sw_exe = os.path.join(sw_dir, "Savage_Wind-x86_64.AppImage")
            write_bytes(sw_exe, b"\x7fELF")

            ut_dir = os.path.join(tmp, "Games", "UltraTears")
            ut_exe = os.path.join(ut_dir, "UltraTears-x86_64.AppImage")
            write_bytes(ut_exe, b"\x7fELF")

            async def run_native():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                # Explicitly keep Windows OptiScaler assets NOT ready: native Linux games must work offline!
                self.assertFalse(p.assets_ok)

                p.games = [
                    {"appid": 400001, "name": "Savage Wind", "install_dir": sw_dir, "nonsteam": True,
                     "launch_exe": sw_exe, **ds4_native_vk.analyze(sw_exe, "Savage Wind")},
                    {"appid": 400002, "name": "UltraTears", "install_dir": ut_dir, "nonsteam": True,
                     "launch_exe": ut_exe, **ds4_native_vk.analyze(ut_exe, "UltraTears")},
                ]

                # UltraTears is blocked cleanly with Chinese explanation
                r_ut = await p.enable_game(400002, "")
                self.assertFalse(r_ut["ok"])
                self.assertIn("UltraTears", r_ut["error"])

                # Savage Wind installs offline without Windows OptiScaler
                orig_opts = 'APPIMAGE_EXTRACT_AND_RUN=1 SAVAGEWIND_DATA_ROOT="/home/deck/sw data" %command%'
                r_sw = await p.enable_game(400001, orig_opts)
                self.assertTrue(r_sw["ok"], r_sw)
                self.assertIn("SAVAGEWIND_FSR4_LIB=", r_sw["launch_options"])
                self.assertIn("FSR4UP_LOG=", r_sw["launch_options"])
                self.assertTrue(os.path.isfile(p.registry["400001"]["target_so"]))
                # OptiScaler.ini must NOT be created in AppImage folder
                self.assertFalse(os.path.exists(os.path.join(sw_dir, "OptiScaler.ini")))

                # set_sharpness refuses native games cleanly; set_setting does not touch native folder
                r_sharp = await p.set_sharpness(400001, 0.5)
                self.assertFalse(r_sharp["ok"])
                r_set = await p.set_setting("overlay", True)
                self.assertTrue(r_set["ok"])
                self.assertFalse(os.path.exists(os.path.join(sw_dir, "OptiScaler.ini")))

                # Simulate gameplay session: installed earlier, start -> starting -> write FSR4L-i8 log -> active -> ended
                p.registry["400001"]["installed_at"] = 1.0
                s_res = await p.session_started(400001)
                self.assertTrue(s_res["ok"] and s_res["managed"])
                self.assertNotIn(400001, p._watchers)
                self.assertFalse(p._session_event.is_set())

                live1 = await p.live_status(400001)
                self.assertEqual(live1["status"], "starting")

                with open(p.registry["400001"]["log_path"], "a", encoding="utf-8") as f:
                    f.write("context: 1280x800 from up to 853x533, flags 0x7, the INT8 FSR4L-i8 (family 0x90 revision 0x1; AMD's choice for it) network for up to 1920x1080\n")
                    f.write("network (re)started: the standard preset\n")

                live2 = await p.live_status(400001)
                self.assertEqual(live2["status"], "active")
                self.assertIn("FSR4L-i8", live2["detail"])
                chk = await p.session_check(400001)
                self.assertTrue(chk["lite"])
                self.assertIn("Vulkan → FSR4", chk["summary"])
                self.assertIn("853×533 → 1280×800", chk["summary"])

                end1 = await p.session_ended(400001, r_sw["launch_options"])
                self.assertTrue(end1["ok"] and end1["managed"])
                self.assertEqual(end1["verdict"], "lite")
                self.assertGreater(p.registry["400001"]["log_offset"], 0)
                self.assertNotIn("turned_off", end1)
                self.assertNotIn("retry", end1)

                # Next quick session with NO new log writes must NOT trigger OptiScaler crash protection or reuse stale lite
                await p.session_started(400001)
                end2 = await p.session_ended(400001, r_sw["launch_options"])
                self.assertEqual(end2["verdict"], "waiting")
                self.assertNotIn("turned_off", end2)

                # Diagnose & save_report work cleanly
                diag = (await p.diagnose(400001))["report"]
                self.assertTrue(diag["native_vk"])
                self.assertTrue(diag["files_ok"])
                self.assertTrue(any("FSR4L-i8" in l for l in diag["log_lines"]))
                rep = await p.save_report(400001)
                self.assertTrue(rep["ok"] and os.path.isfile(rep["saved"]))

                # Uninstall cleanly restores exact original launch options
                d_sw = await p.disable_game(400001, r_sw["launch_options"])
                self.assertTrue(d_sw["ok"], d_sw)
                self.assertEqual(d_sw["launch_options"], orig_opts)
                self.assertNotIn("400001", p.registry)

                await p._unload()

            asyncio.run(run_native())

    def test_17_bundled_native_so_elf_integrity(self):
        so_path = os.path.join(BUILD_DIR, "assets", "amd_fidelityfx_upscaler_vk.so")
        if not os.path.isfile(so_path) and os.environ.get("CI"):
            self.skipTest("Native .so is excluded from Git source tree in CI")
        self.assertTrue(os.path.isfile(so_path), f"Missing compiled native library: {so_path}")
        with open(so_path, "rb") as f:
            data = f.read()
        self.assertEqual(data[:4], b"\x7fELF", "Not an ELF binary")
        self.assertEqual(data[4], 2, "Must be ELF64")
        self.assertEqual(data[5], 1, "Must be little-endian")
        e_type = int.from_bytes(data[16:18], "little")
        e_machine = int.from_bytes(data[18:20], "little")
        self.assertEqual(e_type, 3, f"Expected ET_DYN (3), got {e_type}")
        self.assertEqual(e_machine, 62, f"Expected EM_X86_64 (62), got {e_machine}")

        # Parse section headers to inspect .dynsym, .dynstr, .dynamic, and GLIBC version requirements
        e_shoff = int.from_bytes(data[40:48], "little")
        e_shentsize = int.from_bytes(data[58:60], "little")
        e_shnum = int.from_bytes(data[60:62], "little")
        e_shstrndx = int.from_bytes(data[62:64], "little")
        shstr_off = int.from_bytes(data[e_shoff + e_shstrndx * e_shentsize + 24:e_shoff + e_shstrndx * e_shentsize + 32], "little")
        sections = {}
        for idx in range(e_shnum):
            base = e_shoff + idx * e_shentsize
            sh_name = int.from_bytes(data[base:base + 4], "little")
            sh_type = int.from_bytes(data[base + 4:base + 8], "little")
            sh_off = int.from_bytes(data[base + 24:base + 32], "little")
            sh_size = int.from_bytes(data[base + 32:base + 40], "little")
            sh_entsize = int.from_bytes(data[base + 56:base + 64], "little")
            end = data.index(b"\x00", shstr_off + sh_name)
            sname = data[shstr_off + sh_name:end].decode("ascii", "replace")
            sections[sname] = (sh_type, sh_off, sh_size, sh_entsize)

        _, dynstr_off, dynstr_size, _ = sections[".dynstr"]
        dynstr = data[dynstr_off:dynstr_off + dynstr_size]

        def get_cstr(off):
            end = dynstr.index(b"\x00", off)
            return dynstr[off:end].decode("ascii", "replace")

        # Verify exported FidelityFX API symbols
        _, dynsym_off, dynsym_size, dynsym_ent = sections[".dynsym"]
        exported = set()
        for off in range(dynsym_off, dynsym_off + dynsym_size, dynsym_ent):
            st_name = int.from_bytes(data[off:off + 4], "little")
            st_info = data[off + 4]
            st_shndx = int.from_bytes(data[off + 6:off + 8], "little")
            bind = st_info >> 4
            if st_shndx != 0 and bind in (1, 2):  # STB_GLOBAL or STB_WEAK, defined
                exported.add(get_cstr(st_name))
        self.assertEqual(
            exported,
            {"ffxCreateContext", "ffxDestroyContext", "ffxConfigure", "ffxQuery", "ffxDispatch"},
            f"Unexpected exported symbol set: {exported}",
        )

        # Verify DT_NEEDED only relies on core glibc/libm/libdl (no libstdc++ / libvulkan)
        _, dyn_off, dyn_size, dyn_ent = sections[".dynamic"]
        needed = []
        for off in range(dyn_off, dyn_off + dyn_size, dyn_ent or 16):
            tag = int.from_bytes(data[off:off + 8], "little", signed=True)
            val = int.from_bytes(data[off + 8:off + 16], "little")
            if tag == 0:
                break
            if tag == 1:  # DT_NEEDED
                needed.append(get_cstr(val))
        for lib in needed:
            self.assertNotIn("stdc++", lib, f"Unexpected dynamic C++ stdlib dependency: {lib}")
            self.assertNotIn("vulkan", lib, f"Unexpected dynamic libvulkan dependency: {lib}")

        # Verify every GLIBC_x.y symbol version requirement is <= 2.36 (SteamOS 3.6/3.7/3.8/3.9.8+ safe)
        glibc_vers = [tuple(int(x) for x in m.group(1).split(b"."))
                      for m in re.finditer(rb"GLIBC_(\d+\.\d+(?:\.\d+)?)", dynstr)]
        self.assertTrue(glibc_vers, "Expected GLIBC version references in .dynstr")
        self.assertLessEqual(max(glibc_vers), (2, 36), f"GLIBC requirement too high: {max(glibc_vers)}")

    def test_18_performance_optimizations(self):
        import dk_fs
        import ds4_native_vk
        import ds4_opti

        # 1. Single-pass DLL mark scan in analyze(): each candidate DLL is read at most once
        with tempfile.TemporaryDirectory() as tmp:
            write_bytes(os.path.join(tmp, "Game.exe"), b"MZ" + b"\x00" * 128)
            write_bytes(os.path.join(tmp, "dxgi.dll"), b"\x00" * 64)
            write_bytes(os.path.join(tmp, "dbghelp.dll"), b"\x00" * 64)
            write_bytes(os.path.join(tmp, "d3d12.dll"), b"\x00" * 64)
            reads = []
            orig_find = ds4_opti._find_marks

            def counted_find(path, marks):
                reads.append(os.path.basename(path).lower())
                return orig_find(path, marks)

            ds4_opti._find_marks = counted_find
            try:
                info = ds4_opti.analyze(tmp)
            finally:
                ds4_opti._find_marks = orig_find
            self.assertIsNotNone(info)
            self.assertFalse(info["manual_optiscaler"])
            self.assertEqual(info["hdr"], "")
            self.assertEqual(len(reads), len(set(reads)), f"Duplicate DLL reads in analyze(): {reads}")

            # Fast-path manual detection via OptiScaler.ini + HDR detection via ReShade64.dll
            write_bytes(os.path.join(tmp, "OptiScaler.ini"), b"[Menu]\n")
            write_bytes(os.path.join(tmp, "ReShade64.dll"), b"\x00" * 32 + b"crosire's ReShade" + b"\x00" * 32)
            info2 = ds4_opti.analyze(tmp)
            self.assertTrue(info2["manual_optiscaler"])
            self.assertEqual(info2["hdr"], "reshade")

        # 2. repair() fast path skips os.walk(package_dir) when all installed files are intact
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            game = os.path.join(tmp, "game")
            fsr4_dir = os.path.join(tmp, "fsr4")
            os.makedirs(pkg)
            os.makedirs(game)
            os.makedirs(fsr4_dir)
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ" + b"OptiScaler" * 64)
            with open(os.path.join(pkg, "OptiScaler.ini"), "w", encoding="utf-8") as f:
                f.write("[Upscalers]\nDx12Upscaler=auto\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"FSR4DX12")
            ds4_opti.install(game, "Game.exe", pkg, [f1], {}, proxy="dxgi.dll", upscalers=["FSR 3.1"])

            walks = []
            orig_walk = os.walk

            def counted_walk(*a, **kw):
                walks.append(a[0])
                return orig_walk(*a, **kw)

            os.walk = counted_walk
            try:
                self.assertEqual(ds4_opti.repair(game, pkg, [f1], {}, upscalers=["FSR 3.1"]), [])
                self.assertEqual(walks, [], f"repair() walked package_dir unnecessarily: {walks}")
                os.remove(os.path.join(game, "dxgi.dll"))
                fixed = ds4_opti.repair(game, pkg, [f1], {}, upscalers=["FSR 3.1"])
                self.assertEqual(fixed, ["dxgi.dll"])
                self.assertTrue(walks)
            finally:
                os.walk = orig_walk

        # 3. log_status() caches verdict/summary when no new bytes arrive and invalidates on append
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "OptiScaler.log")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(
                    "[00:00:01] Hooked ffxProvider_FSR4Lite_Int8\n"
                    "[00:00:02] Loaded amdxcffx64.dll\n"
                    "[00:00:03] Render Resolution: 853x533, Display Resolution 1280x800\n"
                )
            calls = []
            orig_verdict = ds4_opti.verdict

            def counted_verdict(text):
                calls.append(len(text))
                return orig_verdict(text)

            ds4_opti.verdict = counted_verdict
            try:
                r1 = ds4_opti.log_status(tmp)
                r2 = ds4_opti.log_status(tmp)
                self.assertEqual(r1[1], "lite")
                self.assertTrue(r1[3])
                self.assertEqual(r1[1:], r2[1:])
                self.assertEqual(len(calls), 1, "log_status() should reuse cached verdict when unchanged")
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write("[00:00:04] Frame 2\n")
                r3 = ds4_opti.log_status(tmp)
                self.assertEqual(r3[1], "lite")
                self.assertEqual(len(calls), 2, "log_status() should re-evaluate after new bytes arrive")
            finally:
                ds4_opti.verdict = orig_verdict

        # 4. Native .so drop_in install hashes source and target at most once each (cached across games)
        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "data")
            src_so = os.path.join(tmp, "bundled.so")
            write_bytes(src_so, b"\x7fELF_BUNDLED_SO")
            d1 = os.path.join(tmp, "g1")
            e1 = os.path.join(d1, "longshot")
            write_bytes(e1, b"\x7fELF")
            write_bytes(os.path.join(d1, "longshot_vk.so"), b"\x7fELF")
            write_bytes(os.path.join(d1, ds4_native_vk.SO_NAME), b"\x7fELF_USER_OLD")
            g1 = {"appid": 5001, "name": "L1", "install_dir": d1, "nonsteam": True,
                  "launch_exe": e1, **ds4_native_vk.analyze(e1, "L1")}
            d2 = os.path.join(tmp, "g2")
            e2 = os.path.join(d2, "longshot")
            write_bytes(e2, b"\x7fELF")
            write_bytes(os.path.join(d2, "longshot_vk.so"), b"\x7fELF")
            g2 = {"appid": 5002, "name": "L2", "install_dir": d2, "nonsteam": True,
                  "launch_exe": e2, **ds4_native_vk.analyze(e2, "L2")}

            ds4_native_vk._SHA_CACHE.clear()
            hashed = []
            orig_sha = dk_fs.sha256_file

            def counted_sha(p):
                hashed.append(os.path.basename(p))
                return orig_sha(p)

            dk_fs.sha256_file = counted_sha
            try:
                ds4_native_vk.install(g1, src_so, data, "")
                self.assertEqual(hashed.count("bundled.so"), 1, f"so_src hashed more than once: {hashed}")
                self.assertEqual(hashed.count(ds4_native_vk.SO_NAME), 1, f"target hashed more than once: {hashed}")
                ds4_native_vk.install(g2, src_so, data, "")
                self.assertEqual(hashed.count("bundled.so"), 1, f"so_src was not cached across installs: {hashed}")
            finally:
                dk_fs.sha256_file = orig_sha

        # 5. main.py REPAIR_LOOK_EVERY, _view() caching, and session_started() inline metadata
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            self.assertEqual(main.REPAIR_LOOK_EVERY, 1800)

            async def run_check():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                g = {"appid": 1091500, "name": "Cyberpunk 2077", "install_dir": tmp, "exe_dir": tmp,
                     "exe_name": "Cyberpunk2077.exe", "upscalers": ["DLSS", "FSR 3.1"], "anticheat": "",
                     "nonsteam": False, "manual_optiscaler": False, "ubisoft": False, "bits32": False, "hdr": ""}
                p.games = [g]
                compat_calls = []
                orig_compat = ds4_opti.compat_text

                def counted_compat(*a, **kw):
                    compat_calls.append(a[0])
                    return orig_compat(*a, **kw)

                ds4_opti.compat_text = counted_compat
                try:
                    v1 = p._view(g)
                    v2 = p._view(g)
                    self.assertEqual(v1["compat"], v2["compat"])
                    self.assertEqual(len(compat_calls), 1, "_view() should cache static game metadata")
                    g["exe_name"] = "Other.exe"
                    p._view(g)
                    self.assertEqual(len(compat_calls), 2, "_view() should invalidate when exe_name changes")
                finally:
                    ds4_opti.compat_text = orig_compat

                sres = await p.session_started(1091500)
                self.assertEqual(sres["name"], "Cyberpunk 2077")
                self.assertTrue(sres["session_toast"])
                await p._unload()

            asyncio.run(run_check())

        # 6. Frontend real-time polling (3s live, 15s restart), paused pill, & session_started inline shortcut
        js = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        self.assertIn('r.status === "restart" ? 15000 : 3000', js)
        self.assertIn('case "paused":', js)
        self.assertIn("已关闭超分", js)
        self.assertIn("Upscaler Off", js)
        self.assertIn("res.session_toast", js)

    def test_19_realtime_optiscaler_and_native_lifecycle(self):
        import ds4_native_vk
        import ds4_opti

        # 1. OptiScaler live tracker: active -> recreate-before-release (Native AA) -> DLSSG ignore -> paused -> >20x toggle -> session_ended stays lite
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "OptiScaler.log")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(
                    "[00:00:01] Hooked the support check of ffxProvider_FSR4Lite_Int8 in amdxcffx64.dll\n"
                    "[00:00:01] amdxcffx64.dll loaded from Z:\\game\\OptiScaler\n"
                    "[00:00:02] NVSDK_NGX_D3D12_Init\n"
                    "[00:00:02] Creating OptiScaler feature, HandleId: 1000000\n"
                    "[00:00:02] IFeature::SetHandle Handle: 1000000\n"
                    "[00:00:03] Render Resolution: 853x533, Display Resolution 1280x800, Quality: 2\n"
                    "[00:00:03] Created driver upscaler context, result: FFX_API_RETURN_OK\n"
                )
            _, st1, d1, s1 = ds4_opti.live_log_status(tmp)
            self.assertEqual(st1, "active")
            self.assertIn("DLSS", d1)
            self.assertIn("853×533 → 1280×800", d1)
            self.assertIn("质量", d1)
            self.assertIn("853×533 → 1280×800", s1)

            # Switch to Native AA by creating 1000001 BEFORE releasing 1000000, plus DLSSG FG create & release
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(
                    "[00:00:10] Creating OptiScaler feature, HandleId: 1000001\n"
                    "[00:00:10] IFeature::SetHandle Handle: 1000001\n"
                    "[00:00:10] Render Resolution: 1280x800, Display Resolution 1280x800, Quality: 5\n"
                    "[00:00:10] releasing feature with id 1000000\n"
                    "[00:00:11] Created modded DLSSG feature with HandleId: 2000000\n"
                    "[00:00:12] releasing feature with id 2000000\n"
                )
            _, st2, d2, _ = ds4_opti.live_log_status(tmp)
            self.assertEqual(st2, "active")
            self.assertIn("1280×800 → 1280×800", d2)
            self.assertIn("原生抗锯齿", d2)

            # Turn upscaling OFF -> releasing 1000001 -> immediately paused!
            with open(log_path, "a", encoding="utf-8") as f:
                f.write("[00:00:20] releasing feature with id 1000001\n")
            _, st3, d3, _ = ds4_opti.live_log_status(tmp)
            self.assertEqual(st3, "paused")
            self.assertIn("游戏已关闭超分", d3)

            # Session-wide verdict() must STILL be "lite" (so exiting the game never looks like a failure)
            v_sess, _ = ds4_opti.verdict(ds4_opti.read_log(tmp))
            self.assertEqual(v_sess, "lite")

            # Toggle Off/On 25 times (> LOG_REPEATS=20) with identical resolution line -> live tracker never drops it!
            with open(log_path, "a", encoding="utf-8") as f:
                for i in range(25):
                    hid = 1000010 + i
                    f.write(
                        f"[00:01:{i:02d}] IFeature::SetHandle Handle: {hid}\n"
                        f"[00:01:{i:02d}] Render Resolution: 753x471, Display Resolution 1280x800, Quality: 1\n"
                        f"[00:01:{i:02d}] releasing feature with id {hid}\n"
                    )
            _, st_after_many_off, _, _ = ds4_opti.live_log_status(tmp)
            self.assertEqual(st_after_many_off, "paused")

            with open(log_path, "a", encoding="utf-8") as f:
                f.write(
                    "[00:02:00] IFeature::SetHandle Handle: 1000099\n"
                    "[00:02:00] Render Resolution: 753x471, Display Resolution 1280x800, Quality: 1\n"
                )
            _, st_back_on, d_back_on, _ = ds4_opti.live_log_status(tmp)
            self.assertEqual(st_back_on, "active")
            self.assertIn("753×471 → 1280×800", d_back_on)
            self.assertIn("平衡", d_back_on)

        # 2. Native fsr4up-vk real-time lifecycle: dispatch resolution updates, recreate-before-destroy, destroy -> paused
        nlog_1 = (
            "context: 1280x800 from up to 1280x800, flags 0x1, the FSR4L-i8 network for up to 1920x1080 (id 0x100)\n"
            "network (re)started: the standard preset (853x533 -> 1280x800, id 0x100)\n"
        )
        nv1, nd1, _ = ds4_native_vk.parse_fsr4up_log(nlog_1, live=True)
        self.assertEqual(nv1, "lite")
        self.assertIn("853×533 → 1280×800 (质量)", nd1)

        nlog_2 = nlog_1 + "network (re)started: the standard preset (640x400 -> 1280x800, id 0x100)\n"
        nv2, nd2, _ = ds4_native_vk.parse_fsr4up_log(nlog_2, live=True)
        self.assertEqual(nv2, "lite")
        self.assertIn("640×400 → 1280×800 (性能)", nd2)

        nlog_3 = (
            nlog_2
            + "context: 1280x800 from up to 1280x800, flags 0x1, the FSR4L-i8 network for up to 1920x1080 (id 0x200)\n"
            + "network (re)started: the standard preset (753x471 -> 1280x800, id 0x200)\n"
            + "context destroyed (id 0x100)\n"
        )
        nv3, nd3, _ = ds4_native_vk.parse_fsr4up_log(nlog_3, live=True)
        self.assertEqual(nv3, "lite")
        self.assertIn("753×471 → 1280×800 (平衡)", nd3)

        nlog_4 = nlog_3 + "context destroyed (id 0x200)\n"
        nv4_live, nd4_live, _ = ds4_native_vk.parse_fsr4up_log(nlog_4, live=True)
        self.assertEqual(nv4_live, "paused")
        self.assertIn("已关闭原生 FSR 4.1.2", nd4_live)
        nv4_sess, nd4_sess, _ = ds4_native_vk.parse_fsr4up_log(nlog_4, live=False)
        self.assertEqual(nv4_sess, "lite")
        self.assertIn("753×471 → 1280×800", nd4_sess)

        # 3. sync_installed_so() refreshes managed copies & respects user-replaced drop_in .so
        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "data")
            src_v1 = os.path.join(tmp, "v1.so")
            src_v2 = os.path.join(tmp, "v2.so")
            write_bytes(src_v1, b"\x7fELF_V1_DATA")
            write_bytes(src_v2, b"\x7fELF_V2_WITH_DESTROY_LOG")

            gdir = os.path.join(tmp, "longshot")
            exe = os.path.join(gdir, "longshot")
            write_bytes(exe, b"\x7fELF")
            write_bytes(os.path.join(gdir, "longshot_vk.so"), b"\x7fELF")
            game = {"appid": 6001, "name": "Longshot", "install_dir": gdir, "nonsteam": True,
                    "launch_exe": exe, **ds4_native_vk.analyze(exe, "Longshot")}
            entry, _ = ds4_native_vk.install(game, src_v1, data, "")
            self.assertTrue(ds4_native_vk.sync_installed_so(entry, src_v2))
            self.assertEqual(read_bytes(entry["target_so"]), b"\x7fELF_V2_WITH_DESTROY_LOG")
            # Second sync is a no-op
            self.assertFalse(ds4_native_vk.sync_installed_so(entry, src_v2))
            # If user manually replaces drop_in .so, sync_installed_so must NOT overwrite it
            write_bytes(entry["target_so"], b"\x7fELF_USER_CUSTOM")
            src_v3 = os.path.join(tmp, "v3.so")
            write_bytes(src_v3, b"\x7fELF_V3_DATA")
            self.assertFalse(ds4_native_vk.sync_installed_so(entry, src_v3))
            self.assertEqual(read_bytes(entry["target_so"]), b"\x7fELF_USER_CUSTOM")

        # 4. End-to-end Plugin.live_status() + session_ended() for OptiScaler and Native Vulkan
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            gta_dir = os.path.join(tmp, "gta")
            os.makedirs(gta_dir)
            sw_dir = os.path.join(tmp, "sw")
            os.makedirs(sw_dir)
            sw_so = os.path.join(tmp, "sw_shared.so")
            write_bytes(sw_so, b"\x7fELF_SO")
            sw_log = os.path.join(tmp, "fsr4up-99001.log")

            async def run_e2e():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                p.games = [
                    {"appid": 3240220, "name": "Grand Theft Auto V Enhanced", "install_dir": gta_dir,
                     "exe_dir": gta_dir, "exe_name": "GTA5_Enhanced.exe", "upscalers": ["DLSS"],
                     "anticheat": "BattlEye", "nonsteam": False, "manual_optiscaler": False,
                     "ubisoft": False, "bits32": False, "hdr": ""},
                ]
                p.registry["3240220"] = {
                    "exe_dir": gta_dir, "proxy": "dxgi.dll", "tried": ["dxgi.dll"],
                    "launch_original": "", "launch_applied": "WINEDLLOVERRIDES=dxgi=n,b %command%",
                    "installed_at": 1.0, "verdict": "unplayed", "detail": "",
                }
                p.registry["99001"] = {
                    "mode": "native_vk", "native_profile": "savagewind", "native_deploy": "env",
                    "native_env_var": "SAVAGEWIND_FSR4_LIB", "exe_dir": sw_dir, "exe_name": "Savage_Wind.AppImage",
                    "proxy": "SAVAGEWIND_FSR4_LIB", "target_so": sw_so, "so_sha256": "abc",
                    "env_keys": ["SAVAGEWIND_FSR4_LIB", "FSR4UP_LOG"], "log_path": sw_log, "log_offset": 0,
                    "launch_original": "", "launch_applied": f"SAVAGEWIND_FSR4_LIB={sw_so} FSR4UP_LOG={sw_log} %command%",
                    "installed_at": 1.0, "verdict": "unplayed", "detail": "",
                }

                # OptiScaler live_status active -> paused -> session_ended lite
                await p.session_started(3240220)
                opti_log = os.path.join(gta_dir, "OptiScaler.log")
                with open(opti_log, "w", encoding="utf-8") as f:
                    f.write(
                        "[00:00:01] Hooked the support check of ffxProvider_FSR4Lite_Int8 in amdxcffx64.dll\n"
                        "[00:00:01] amdxcffx64.dll loaded from Z:\\gta\\OptiScaler\n"
                        "[00:00:02] NVSDK_NGX_D3D12_Init\n"
                        "[00:00:02] IFeature::SetHandle Handle: 1000000\n"
                        "[00:00:03] Render Resolution: 853x533, Display Resolution 1280x800, Quality: 2\n"
                    )
                ls1 = await p.live_status(3240220)
                self.assertEqual(ls1["status"], "active")
                self.assertIn("853×533 → 1280×800", ls1["detail"])
                with open(opti_log, "a", encoding="utf-8") as f:
                    f.write("[00:00:10] releasing feature with id 1000000\n")
                ls2 = await p.live_status(3240220)
                self.assertEqual(ls2["status"], "paused")
                end1 = await p.session_ended(3240220, p.registry["3240220"]["launch_applied"])
                self.assertEqual(end1["verdict"], "lite")

                # Native live_status active -> paused -> session_ended lite
                await p.session_started(99001)
                with open(sw_log, "w", encoding="utf-8") as f:
                    f.write(
                        "context: 1280x800 from up to 1280x800, flags 0x1, the FSR4L-i8 network for up to 1920x1080 (id 0x555)\n"
                        "network (re)started: the standard preset (853x533 -> 1280x800, id 0x555)\n"
                    )
                nls1 = await p.live_status(99001)
                self.assertEqual(nls1["status"], "active")
                self.assertIn("853×533 → 1280×800", nls1["detail"])
                with open(sw_log, "a", encoding="utf-8") as f:
                    f.write("context destroyed (id 0x555)\n")
                nls2 = await p.live_status(99001)
                self.assertEqual(nls2["status"], "paused")
                nend = await p.session_ended(99001, p.registry["99001"]["launch_applied"])
                self.assertEqual(nend["verdict"], "lite")

                await p._unload()

            asyncio.run(run_e2e())

    def test_20_v2263_github_release_features(self):
        import hashlib
        import io
        import zipfile
        import dk_update
        import ds4_assets
        import ds4_i18n
        import ds4_native_vk
        import ds4_opti

        # 1. Dedicated GitHub asset release only (zero db1261/GitLab/R2 dependency) + clean User-Agent
        self.assertEqual(len(ds4_assets.MIRRORS), 1)
        self.assertIn("github.com/x7c46/deckscale4-assets/releases/download/fsr4-4.1.2/", ds4_assets.MIRRORS[0][0])
        self.assertEqual(ds4_assets.MIRRORS[0][1], ds4_assets.HOSTS)
        self.assertEqual(ds4_assets.MIRRORS[0][2], ds4_assets.REDIRECTS)
        self.assertNotIn("db1261", str(ds4_assets.MIRRORS))
        self.assertNotIn("gitlab.com", str(ds4_assets.MIRRORS))
        self.assertNotIn("r2.dev", str(ds4_assets.MIRRORS))
        self.assertEqual(ds4_assets.API_HEADERS["User-Agent"], "DeckScale4")

        # 2. Automatic historical cache cleanup for OptiScaler & OptiPatcher
        with tempfile.TemporaryDirectory() as tmp:
            opti_root = os.path.join(tmp, "optiscaler")
            cur_dir = os.path.join(opti_root, "OptiScaler_v10.0.1-pre1_20261227_7e008081")
            old_dir = os.path.join(opti_root, "OptiScaler_v10.0.0-pre1_20261215_old")
            stale_tmp = os.path.join(opti_root, "tmp_aborted_dl")
            legacy_dir = os.path.join(tmp, "optiscaler-20261024")
            write_bytes(os.path.join(cur_dir, "OptiScaler.dll"), b"MZ_NEW")
            write_bytes(os.path.join(opti_root, "latest.txt"), b"OptiScaler_v10.0.1-pre1_20261227_7e008081")
            write_bytes(os.path.join(old_dir, "OptiScaler.dll"), b"X" * 4096)
            write_bytes(os.path.join(stale_tmp, "optiscaler.7z"), b"Y" * 2048)
            write_bytes(os.path.join(legacy_dir, "OptiScaler.dll"), b"Z" * 1024)

            freed, removed = ds4_assets.cleanup_opti_cache(tmp)
            self.assertEqual(removed, 3)
            self.assertEqual(freed, 4096 + 2048 + 1024)
            self.assertTrue(os.path.isfile(os.path.join(cur_dir, "OptiScaler.dll")))
            self.assertFalse(os.path.exists(old_dir))
            self.assertFalse(os.path.exists(stale_tmp))
            self.assertFalse(os.path.exists(legacy_dir))

            op_root = os.path.join(tmp, "optipatcher")
            write_bytes(os.path.join(op_root, "OptiPatcher.asi"), b"MZ_OP")
            write_bytes(os.path.join(op_root, "latest.txt"), b"v0.45")
            write_bytes(os.path.join(op_root, "tmp_broken", "OptiPatcher.asi"), b"W" * 512)
            write_bytes(os.path.join(op_root, "OptiPatcher_v0.42.asi"), b"V" * 256)
            op_freed, op_rem = ds4_assets.cleanup_optipatcher_cache(tmp)
            self.assertEqual(op_rem, 2)
            self.assertEqual(op_freed, 768)
            self.assertTrue(os.path.isfile(os.path.join(op_root, "OptiPatcher.asi")))

        # 3. sync_game_components updates OptiScaler/OptiPatcher, preserves OptiScaler.ini, removes orphaned old files
        with tempfile.TemporaryDirectory() as tmp:
            pkg1 = os.path.join(tmp, "pkg1")
            pkg2 = os.path.join(tmp, "pkg2")
            game = os.path.join(tmp, "game")
            fsr4_dir = os.path.join(tmp, "fsr4")
            write_bytes(os.path.join(pkg1, "OptiScaler.dll"), b"MZ_OPTI_V1")
            write_bytes(os.path.join(pkg1, "OptiScaler.ini"), b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            write_bytes(os.path.join(pkg1, "OptiScaler", "legacy_helper.dll"), b"OLD_ORPHAN" * 100)
            write_bytes(os.path.join(pkg2, "OptiScaler.dll"), b"MZ_OPTI_V2_NEW")
            write_bytes(os.path.join(pkg2, "OptiScaler.ini"), b"[Upscalers]\r\nDx12Upscaler=auto\r\n")
            write_bytes(os.path.join(pkg2, "OptiScaler", "new_helper.dll"), b"NEW_HELPER")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12_FSR4")
            op1 = os.path.join(tmp, "op1.asi")
            op2 = os.path.join(tmp, "op2.asi")
            write_bytes(op1, b"MZ_OP_44")
            write_bytes(op2, b"MZ_OP_45")
            os.makedirs(game)

            settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": 0.45}
            ds4_opti.install(game, "Game.exe", pkg1, [f1], settings, proxy="dxgi.dll", upscalers=["DLSS"], build="b1")
            ds4_opti.add_optipatcher(game, op1, "v0.44")
            self.assertTrue(os.path.isfile(os.path.join(game, "OptiScaler", "legacy_helper.dll")))

            changed, freed_g = ds4_opti.sync_game_components(
                game, pkg2, [f1], settings, optipatcher_asi=op2, optipatcher_tag="v0.45",
                upscalers=["DLSS"], build="b2")
            self.assertTrue(changed)
            self.assertGreaterEqual(freed_g, 1000)
            self.assertEqual(read_bytes(os.path.join(game, "dxgi.dll")), b"MZ_OPTI_V2_NEW")
            self.assertEqual(read_bytes(os.path.join(game, ds4_opti.OPTIPATCHER_REL)), b"MZ_OP_45")
            self.assertTrue(os.path.isfile(os.path.join(game, "OptiScaler", "new_helper.dll")))
            self.assertFalse(os.path.exists(os.path.join(game, "OptiScaler", "legacy_helper.dll")))
            self.assertIn("Sharpness=0.45", read_text(os.path.join(game, "OptiScaler.ini")))
            self.assertIn("LoadAsiPlugins=true", read_text(os.path.join(game, "OptiScaler.ini")))

        # 4. Variant-locked plugin self-update (Full only updates to Full; Lite only updates to Lite)
        def make_release_zip(version, variant):
            buf = io.BytesIO()
            pmeta = {"name": "FSR4Lite On SteamOS", "version": version, "variant": variant,
                     "main": "main.py", "bin": "dist/index.js", "flags": []}
            pkg = {"name": "fsr4-lite", "version": version}
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("FSR4Lite/main.py", b"# main")
                zf.writestr("FSR4Lite/dist/index.js", b"export default {};")
                zf.writestr("FSR4Lite/bin/7zz", b"\x7fELF")
                zf.writestr("FSR4Lite/plugin.json", json.dumps(pmeta).encode())
                zf.writestr("FSR4Lite/package.json", json.dumps(pkg).encode())
                if variant == "full":
                    zf.writestr("FSR4Lite/assets/amd_fidelityfx_upscaler_vk.so", b"\x7fELF_SO")
            return buf.getvalue()

        full_bytes = make_release_zip("2.3.0", "full")
        lite_bytes = make_release_zip("2.3.0", "lite")
        rel_payload = {
            "draft": False, "prerelease": False, "tag_name": "v2.3.0",
            "html_url": "https://github.com/x7c46/FSR4Lite-On-SteamOS/releases/tag/v2.3.0",
            "body": "Test release notes",
            "assets": [
                {
                    "name": "FSR4Lite-On-SteamOS-2.3.0-full.zip",
                    "browser_download_url": "https://github.com/x7c46/FSR4Lite-On-SteamOS/releases/download/v2.3.0/FSR4Lite-On-SteamOS-2.3.0-full.zip",
                    "state": "uploaded", "size": len(full_bytes),
                    "digest": "sha256:" + hashlib.sha256(full_bytes).hexdigest(),
                },
                {
                    "name": "FSR4Lite-On-SteamOS-2.3.0-lite.zip",
                    "browser_download_url": "https://github.com/x7c46/FSR4Lite-On-SteamOS/releases/download/v2.3.0/FSR4Lite-On-SteamOS-2.3.0-lite.zip",
                    "state": "uploaded", "size": len(lite_bytes),
                    "digest": "sha256:" + hashlib.sha256(lite_bytes).hexdigest(),
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            up_full = dk_update.Updates(
                repo="x7c46/FSR4Lite-On-SteamOS", folder="FSR4Lite", asset_prefix="FSR4Lite-On-SteamOS",
                variant="full", plugin_name="FSR4Lite On SteamOS", package_name="fsr4-lite",
                current="2.2.63", home=tmp,
                required=(*dk_update.REQUIRED, "bin/7zz", "assets/amd_fidelityfx_upscaler_vk.so"),
                forbidden_paths=(), flags=[],
            )
            up_lite = dk_update.Updates(
                repo="x7c46/FSR4Lite-On-SteamOS", folder="FSR4Lite", asset_prefix="FSR4Lite-On-SteamOS",
                variant="lite", plugin_name="FSR4Lite On SteamOS", package_name="fsr4-lite",
                current="2.2.63", home=tmp,
                required=(*dk_update.REQUIRED, "bin/7zz"),
                forbidden_paths=("assets/amd_fidelityfx_upscaler_vk.so",), flags=[],
            )
            vf, rf = up_full._parse(rel_payload, "2.2.63")
            vl, rl = up_lite._parse(rel_payload, "2.2.63")
            self.assertTrue(vf["download_available"])
            self.assertEqual(rf["name"], "FSR4Lite-On-SteamOS-2.3.0-full.zip")
            self.assertTrue(vl["download_available"])
            self.assertEqual(rl["name"], "FSR4Lite-On-SteamOS-2.3.0-lite.zip")
            up_full.validate(full_bytes, "2.3.0")
            up_lite.validate(lite_bytes, "2.3.0")
            with self.assertRaises(dk_update.UpdateError):
                up_full.validate(lite_bytes, "2.3.0")
            with self.assertRaises(dk_update.UpdateError):
                up_lite.validate(full_bytes, "2.3.0")

        # 5. Live bilingual switching (zh <-> en) + startup _sync_native_so regression test
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            old_so = os.path.join(tmp, "deployed_native.so")
            write_bytes(old_so, b"\x7fELF_OLD_SO")
            old_sha = hashlib.sha256(b"\x7fELF_OLD_SO").hexdigest()
            with open(os.path.join(fake_decky.DECKY_PLUGIN_SETTINGS_DIR, "games.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "777001": {
                        "mode": "native_vk", "native_profile": "savagewind", "native_deploy": "env",
                        "native_env_var": "SAVAGEWIND_FSR4_LIB", "exe_dir": tmp, "exe_name": "Savage_Wind.AppImage",
                        "proxy": "SAVAGEWIND_FSR4_LIB", "target_so": old_so, "so_sha256": old_sha,
                        "env_keys": ["SAVAGEWIND_FSR4_LIB", "FSR4UP_LOG"], "log_path": os.path.join(tmp, "n.log"),
                        "log_offset": 0, "launch_original": "", "launch_applied": "", "installed_at": 1.0,
                    }
                }, f)

            async def run_lang_and_sync():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                # If bundled .so exists locally, _sync_native_so() refreshed old_so on startup!
                if os.path.isfile(main.NATIVE_VK_SO):
                    self.assertNotEqual(p.registry["777001"]["so_sha256"], old_sha)
                    self.assertEqual(os.path.getsize(old_so), os.path.getsize(main.NATIVE_VK_SO))

                p.games = [
                    {"appid": 1, "name": "RE4", "install_dir": tmp, "exe_dir": tmp, "exe_name": "re4.exe",
                     "upscalers": ["FSR 2"], "anticheat": "", "nonsteam": False, "manual_optiscaler": False,
                     "ubisoft": False, "bits32": False, "hdr": ""},
                ]
                r_en = await p.set_setting("language", "en")
                self.assertEqual(r_en["state"]["lang"], "en")
                self.assertIn("Resident Evil", r_en["state"]["games"][0]["broken"])
                r_zh = await p.set_setting("language", "zh")
                self.assertEqual(r_zh["state"]["lang"], "zh")
                self.assertIn("生化危机", r_zh["state"]["games"][0]["broken"])
                # Restore default auto
                await p.set_setting("language", "auto")
                ds4_i18n.set_lang("zh")
                await p._unload()

            asyncio.run(run_lang_and_sync())

    def test_21_v300_compat_rules_and_manual_sync(self):
        from unittest import mock
        import dk_update
        import ds4_assets
        import ds4_compat
        import ds4_i18n
        import ds4_opti

        # 0. Version baseline 3.1.0 & semver ordering over 3.0.4..3.0.0 and 2.2.63
        pmeta = json.loads(read_text(os.path.join(BUILD_DIR, "plugin.json")))
        pkg = json.loads(read_text(os.path.join(BUILD_DIR, "package.json")))
        self.assertEqual(pmeta["name"], "DeckScale 4")
        self.assertEqual(pmeta["version"], "3.1.0")
        self.assertEqual(pkg["version"], "3.1.0")
        self.assertGreater(dk_update.version_tuple("3.1.0"), dk_update.version_tuple("3.0.4"))
        self.assertGreater(dk_update.version_tuple("3.0.4"), dk_update.version_tuple("3.0.3"))
        self.assertGreater(dk_update.version_tuple("3.0.3"), dk_update.version_tuple("3.0.2"))
        self.assertGreater(dk_update.version_tuple("3.0.2"), dk_update.version_tuple("3.0.1"))
        self.assertGreater(dk_update.version_tuple("3.0.1"), dk_update.version_tuple("3.0.0"))
        self.assertGreater(dk_update.version_tuple("3.0.0"), dk_update.version_tuple("2.2.63"))
        # Frontend bundle uses structured ReleaseNotesBox (sml-relnotes) instead of raw .slice(0, 260)
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        self.assertIn("ds4-relnotes", bundle)
        self.assertNotIn("release_notes.slice(0, 260)", bundle)
        self.assertNotIn("release_notes.slice(0,260)", bundle)

        # 1. Bundled schema v2 compat.json structured rules accuracy
        self.assertEqual(ds4_opti.compat_proxy("Dragon Age: The Veilguard"), "winmm.dll")
        self.assertEqual(ds4_opti.compat_proxy("Need For Speed Unbound"), "d3d12.dll")
        self.assertEqual(ds4_opti.compat_proxy("The Casting of Frank Stone"), "winmm.dll")
        self.assertEqual(ds4_opti.compat_proxy("Wild Hearts"), "winmm.dll")
        self.assertEqual(ds4_opti.compat_proxy("Forspoken"), "d3d12.dll")
        self.assertEqual(ds4_opti.compat_proxy("METRO 2033 Redux"), "d3d12.dll")
        # Xbox/GamePass-only notes must NOT set a SteamOS proxy
        self.assertIsNone(ds4_opti.compat_proxy("Aphelion"))
        self.assertIsNone(ds4_opti.compat_proxy("Corsair Cove"))
        self.assertIsNone(ds4_opti.compat_proxy("Forza Horizon 6"))

        # High-confidence INI fixes
        self.assertIn(("Spoofing", "Dxgi", "false"), ds4_opti.compat_ini("Monster Hunter Wilds"))
        self.assertIn(("Spoofing", "Dxgi", "false"), ds4_opti.compat_ini("Guardians of the Galaxy"))
        self.assertIn(("InitFlags", "AutoExposure", "true"), ds4_opti.compat_ini("Avowed"))
        self.assertIn(("InitFlags", "AutoExposure", "true"), ds4_opti.compat_ini("Assetto Corsa EVO"))
        self.assertIn(("Inputs", "Fsr2Pattern", "true"), ds4_opti.compat_ini("Atomic Heart"))
        self.assertIn(("Inputs", "EnableFsr3Inputs", "false"), ds4_opti.compat_ini("Rune Factory Guardians of Azuma"))
        self.assertIn(("Hooks", "UseNtdllHooks", "false"), ds4_opti.compat_ini("Outcast: A New Beginning"))
        self.assertIn(("Hotfix", "ColorResourceBarrier", "4"), ds4_opti.compat_ini("Soulstice"))
        # Conditional dxgi=true / dxgi=false notes must NOT force Dxgi=false
        self.assertEqual(ds4_opti.compat_ini("Ascend to ZERO"), [])

        # DX12, FSR 4 Non-Linear, UE DX11, online warnings, Linux Proton tips
        self.assertEqual(ds4_opti.compat_meta("Palworld").get("dx12"), "linux_required")
        self.assertEqual(ds4_opti.compat_meta("Ghostrunner 2").get("dx12"), "-dx12")
        self.assertEqual(ds4_opti.compat_meta("Cities: Skylines II").get("dx12"), "-force-d3d12")
        # Games where forcing DX12 crashes must NOT recommend DX12
        self.assertNotIn("dx12", ds4_opti.compat_meta("Tormented Souls 2"))
        self.assertNotIn("dx12", ds4_opti.compat_meta("System Shock (2023)"))

        self.assertEqual(ds4_opti.compat_meta("Clair Obscur: Expedition 33").get("fsr4_nl"), "srgb")
        self.assertEqual(ds4_opti.compat_meta("FINAL FANTASY XVI").get("fsr4_nl"), "pq")
        self.assertEqual(ds4_opti.compat_meta("1666: Amsterdam").get("fsr4_nl"), "auto")
        self.assertEqual(ds4_opti.compat_meta("F1 24").get("online"), "offline")
        self.assertEqual(ds4_opti.compat_meta("Warhammer 40,000: Space Marine 2").get("online"), "disable_ac")
        self.assertEqual(ds4_opti.compat_meta("Wuthering Waves").get("online"), "risk")
        self.assertTrue(ds4_opti.compat_meta("Indiana Jones and the Great Circle").get("linux_proton"))

        # Bilingual tips rendering (zh & en)
        ds4_i18n.set_lang("zh")
        pw_zh = ds4_opti.tips("Palworld-Win64-Shipping.exe", ["DLSS"], "Palworld")
        self.assertIn("-dx12", pw_zh)
        self.assertIn("闪退", pw_zh)
        e33_zh = ds4_opti.tips("Sandfall-Win64-Shipping.exe", ["DLSS", "XeSS"], "Clair Obscur: Expedition 33")
        self.assertIn("FsrNonLinearSRGB=true", e33_zh)
        ds4_i18n.set_lang("en")
        pw_en = ds4_opti.tips("Palworld-Win64-Shipping.exe", ["DLSS"], "Palworld")
        self.assertIn("-dx12", pw_en)
        self.assertIn("SteamOS requires", pw_en)
        e33_en = ds4_opti.tips("Sandfall-Win64-Shipping.exe", ["DLSS", "XeSS"], "Clair Obscur: Expedition 33")
        self.assertIn("FsrNonLinearSRGB=true", e33_en)
        ds4_i18n.set_lang("zh")

        # 2. pick_proxy & install apply compat proxy + compat INI and persist game_name for apply_settings
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            write_bytes(os.path.join(pkg_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(
                os.path.join(pkg_dir, "OptiScaler.ini"),
                b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                b"[Spoofing]\r\nDxgi=auto\r\n[InitFlags]\r\nAutoExposure=auto\r\n",
            )
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")

            da_dir = os.path.join(tmp, "da")
            os.makedirs(da_dir)
            self.assertEqual(
                ds4_opti.pick_proxy(da_dir, "Dragon Age The Veilguard.exe", game_name="Dragon Age: The Veilguard"),
                "winmm.dll",
            )
            self.assertEqual(
                ds4_opti.pick_proxy(da_dir, "NeedForSpeedUnbound.exe", game_name="Need For Speed Unbound"),
                "d3d12.dll",
            )
            # If winmm.dll already tried, cleanly falls back to dxgi.dll
            self.assertEqual(
                ds4_opti.pick_proxy(da_dir, "Dragon Age The Veilguard.exe", tried=["winmm.dll"],
                                    game_name="Dragon Age: The Veilguard"),
                "dxgi.dll",
            )

            settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": None}
            av_dir = os.path.join(tmp, "avowed")
            os.makedirs(av_dir)
            m = ds4_opti.install(av_dir, "Alabama-Win64-Shipping.exe", pkg_dir, [f1], settings,
                                 upscalers=["DLSS"], build="b1", game_name="Avowed")
            self.assertEqual(m.get("game_name"), "Avowed")
            self.assertIn("AutoExposure=true", read_text(os.path.join(av_dir, "OptiScaler.ini")))
            # Re-applying settings without passing game_name still preserves AutoExposure=true via manifest["game_name"]
            ds4_opti.set_ini(os.path.join(av_dir, "OptiScaler.ini"), [("InitFlags", "AutoExposure", "auto")])
            ds4_opti.apply_settings(av_dir, settings)
            self.assertIn("AutoExposure=true", read_text(os.path.join(av_dir, "OptiScaler.ini")))

        # 3. Parser rejects truncated markdown; pick_best_compat_path prefers newer bundled date after plugin upgrade
        with self.assertRaises(ValueError):
            ds4_compat.parse_wiki_markdown("| Game | Compatibility | Upscaler Inputs | OptiPatcher | Notes |\n| Foo | ✅ | DLSS | | |\n")

        def build_synthetic_wiki(extra_rows):
            lines = [
                "# Compatibility List",
                "| Game | Compatibility | Upscaler <br>Inputs | OptiPatcher <br>Support | Notes | Images |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
            for i in range(420):
                lines.append(f"| Synthetic Game {i} | ✅ | DLSS |  |  |  |")
            lines.extend(extra_rows)
            return "\n".join(lines) + "\n"

        with tempfile.TemporaryDirectory() as tmp:
            bundled = os.path.join(tmp, "bundled_compat.json")
            data_dir = os.path.join(tmp, "data")
            os.makedirs(data_dir)
            base_md = build_synthetic_wiki([
                "| Custom Test RPG | ✅ | DLSS |  |  |  |",
            ])
            base_obj = ds4_compat.parse_wiki_markdown(base_md, date_str="2026-12-29")
            write_bytes(bundled, json.dumps(base_obj).encode("utf-8"))

            # First manual update with identical Wiki content -> updated=False, no file written to data_dir
            with mock.patch("dk_net.get", return_value=base_md.encode("utf-8")):
                r_same = ds4_assets.manual_update_compat(data_dir, bundled)
            self.assertFalse(r_same["updated"])
            self.assertFalse(os.path.exists(os.path.join(data_dir, "compat.json")))

            # Manual update when Wiki adds new game, new OptiPatcher, new REFramework, and new Dxgi=false rule
            newer_md = build_synthetic_wiki([
                "| Custom Test RPG | ✅ | DLSS, FSR3.1 | ✨ | set Dxgi=false in OptiScaler.ini |  |",
                "| Brand New Capcom Title | ✅ | DLSS |  | Requires REFramework |  |",
            ])
            with mock.patch("dk_net.get", return_value=newer_md.encode("utf-8")):
                r_new = ds4_assets.manual_update_compat(data_dir, bundled)
            self.assertTrue(r_new["updated"])
            self.assertEqual(r_new["added"], 1)
            self.assertEqual(r_new["count"], 422)
            user_compat = os.path.join(data_dir, "compat.json")
            self.assertTrue(os.path.isfile(user_compat))
            self.assertEqual(ds4_compat.pick_best_compat_path(bundled, data_dir), user_compat)

            # Verify ds4_opti switches live to user_compat and picks up new rules
            try:
                ds4_opti.set_compat_path(user_compat)
                self.assertTrue(ds4_opti.needs_optipatcher("Custom Test RPG", "custom.exe"))
                self.assertIn(("Spoofing", "Dxgi", "false"), ds4_opti.compat_ini("Custom Test RPG"))
                self.assertTrue(ds4_opti.needs_reframework("Brand New Capcom Title", "capcom.exe"))
            finally:
                ds4_opti.set_compat_path(None)

            # Simulate plugin upgrade shipping a newer bundled compat.json (2027-01-15) -> bundled wins over older user file
            upgraded_obj = ds4_compat.parse_wiki_markdown(newer_md, date_str="2027-01-15")
            write_bytes(bundled, json.dumps(upgraded_obj).encode("utf-8"))
            self.assertEqual(ds4_compat.pick_best_compat_path(bundled, data_dir), bundled)

            # Fallback to api.github.com Contents API when raw.githubusercontent.com fails
            import base64 as _b64
            import dk_net as _dk_net
            fallback_md = build_synthetic_wiki([
                "| Custom Test RPG | ✅ | DLSS, FSR3.1 | ✨ | set Dxgi=false in OptiScaler.ini |  |",
                "| Brand New Capcom Title | ✅ | DLSS |  | Requires REFramework |  |",
                "| Fallback Mirror Game | ✅ | DLSS |  |  |  |",
            ])
            fallback_obj = ds4_compat.parse_wiki_markdown(fallback_md, date_str="2027-01-20")
            contents_payload = json.dumps({
                "encoding": "base64",
                "content": _b64.b64encode(json.dumps(fallback_obj).encode("utf-8")).decode("ascii"),
            }).encode("utf-8")

            def fake_get(url, *a, **kw):
                if "raw.githubusercontent.com" in url:
                    raise _dk_net.NetError("connection reset")
                if "api.github.com" in url:
                    return contents_payload
                raise AssertionError(f"unexpected url: {url}")

            with mock.patch("dk_net.get", side_effect=fake_get):
                r_fb = ds4_assets.manual_update_compat(data_dir, bundled)
            self.assertTrue(r_fb["updated"])
            self.assertEqual(r_fb["source"], "api_fallback")
            self.assertEqual(r_fb["count"], 423)

        # 4. End-to-end Plugin.update_components updates compat.json and syncs new INI + OptiPatcher to idle game
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            pkg_dir = os.path.join(fake_decky.DECKY_PLUGIN_RUNTIME_DIR, "optiscaler", "OptiScaler_v10_test")
            fsr4_dir = os.path.join(fake_decky.DECKY_PLUGIN_RUNTIME_DIR, "fsr4")
            op_dir = os.path.join(fake_decky.DECKY_PLUGIN_RUNTIME_DIR, "optipatcher")
            game_dir = os.path.join(tmp, "game_rpg")
            write_bytes(os.path.join(pkg_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(
                os.path.join(pkg_dir, "OptiScaler.ini"),
                b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                b"[Spoofing]\r\nDxgi=auto\r\n[Plugins]\r\nLoadAsiPlugins=auto\r\n",
            )
            write_bytes(os.path.join(fake_decky.DECKY_PLUGIN_RUNTIME_DIR, "optiscaler", "latest.txt"), b"OptiScaler_v10_test")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            f2 = os.path.join(fsr4_dir, "amdvkffx64.dll")
            write_bytes(f1, b"DX12_FSR4")
            write_bytes(f2, b"VK_FSR4")
            op_asi = os.path.join(op_dir, "OptiPatcher.asi")
            write_bytes(op_asi, b"MZ_OP_45")
            write_bytes(os.path.join(op_dir, "latest.txt"), b"v0.45")
            os.makedirs(game_dir)

            settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": None}
            ds4_opti.install(game_dir, "rpg.exe", pkg_dir, [f1, f2], settings, proxy="dxgi.dll",
                             upscalers=["DLSS"], build="OptiScaler_v10_test", game_name="Custom Test RPG")
            self.assertNotIn("Dxgi=false", read_text(os.path.join(game_dir, "OptiScaler.ini")))
            self.assertFalse(os.path.exists(os.path.join(game_dir, ds4_opti.OPTIPATCHER_REL)))

            updated_wiki = build_synthetic_wiki([
                "| Custom Test RPG | ✅ | DLSS | ✨ | set Dxgi=false in OptiScaler.ini |  |",
            ]).encode("utf-8")

            async def run_comp_update():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                await p.set_setting("language", "zh")
                p.games = [{
                    "appid": 88001, "name": "Custom Test RPG", "install_dir": game_dir,
                    "exe_dir": game_dir, "exe_name": "rpg.exe", "upscalers": ["DLSS"],
                    "anticheat": "", "nonsteam": False, "manual_optiscaler": False,
                    "ubisoft": False, "bits32": False, "hdr": "",
                }]
                p.registry["88001"] = {
                    "exe_dir": game_dir, "proxy": "dxgi.dll", "tried": ["dxgi.dll"],
                    "launch_original": "", "launch_applied": "WINEDLLOVERRIDES=dxgi=n,b %command%",
                    "installed_at": 1.0, "verdict": "unplayed", "detail": "",
                }
                with mock.patch("ds4_assets.manual_update_optiscaler", return_value={
                    "updated": False, "previous": "OptiScaler_v10_test", "current": "OptiScaler_v10_test",
                    "label": "OptiScaler v10_test", "freed_bytes": 0, "cleaned": 0,
                }), mock.patch("ds4_assets.manual_update_optipatcher", return_value={
                    "updated": False, "previous": "v0.45", "current": "v0.45", "freed_bytes": 0, "cleaned": 0,
                }), mock.patch("dk_net.get", return_value=updated_wiki):
                    res = await p.update_components()
                self.assertTrue(res["ok"], res)
                self.assertTrue(res["compat"]["updated"])
                self.assertEqual(res["synced"], 1)
                self.assertIn("兼容库", res["summary"])
                self.assertNotIn("OptiScaler：OptiScaler", res["summary"])
                self.assertNotIn("OptiScaler: OptiScaler", res["summary"])
                self.assertEqual(res["state"]["compat_count"], 421)
                # Newly discovered Dxgi=false + OptiPatcher synced to the idle game!
                ini_after = read_text(os.path.join(game_dir, "OptiScaler.ini"))
                self.assertIn("Dxgi=false", ini_after)
                self.assertIn("LoadAsiPlugins=true", ini_after)
                self.assertTrue(os.path.isfile(os.path.join(game_dir, ds4_opti.OPTIPATCHER_REL)))
                # When both compat sources fail, summary includes the concise failure reason
                import dk_net as _dk_net
                with mock.patch("ds4_assets.manual_update_optiscaler", return_value={
                    "updated": False, "previous": "OptiScaler_v10_test", "current": "OptiScaler_v10_test",
                    "label": "OptiScaler v10_test", "freed_bytes": 0, "cleaned": 0,
                }), mock.patch("ds4_assets.manual_update_optipatcher", return_value={
                    "updated": False, "previous": "v0.45", "current": "v0.45", "freed_bytes": 0, "cleaned": 0,
                }), mock.patch("dk_net.get", side_effect=_dk_net.NetError("timed out")):
                    res_err = await p.update_components()
                self.assertTrue(res_err["ok"])
                self.assertIn("跳过：timed out", res_err["summary"])
                await p._unload()

            try:
                asyncio.run(run_comp_update())
            finally:
                ds4_opti.set_compat_path(None)

    def test_22_v303_i18n_nonlinear_startup_and_cleanup(self):
        import re
        import dk_update
        import ds4_i18n
        import ds4_native_vk
        import ds4_opti

        # 1. Complete backend bilingual error messages (zh vs en)
        with tempfile.TemporaryDirectory() as tmp:
            ds4_i18n.set_lang("zh")
            with self.assertRaises(ds4_opti.InstallError) as cm_zh:
                ds4_opti.remove_manual(tmp, os.path.join(tmp, "bk"))
            self.assertRegex(str(cm_zh.exception), r"[\u4e00-\u9fff]")

            with self.assertRaises(ds4_native_vk.NativeInstallError) as ncm_zh:
                ds4_native_vk.install({"appid": 1, "exe_dir": tmp, "exe_name": "x", "native_profile": "savagewind"},
                                      os.path.join(tmp, "missing.so"), tmp, "")
            self.assertRegex(str(ncm_zh.exception), r"[\u4e00-\u9fff]")

            ds4_i18n.set_lang("en")
            with self.assertRaises(ds4_opti.InstallError) as cm_en:
                ds4_opti.remove_manual(tmp, os.path.join(tmp, "bk"))
            self.assertNotRegex(str(cm_en.exception), r"[\u4e00-\u9fff]")

            with self.assertRaises(ds4_native_vk.NativeInstallError) as ncm_en:
                ds4_native_vk.install({"appid": 1, "exe_dir": tmp, "exe_name": "x", "native_profile": "savagewind"},
                                      os.path.join(tmp, "missing.so"), tmp, "")
            self.assertNotRegex(str(ncm_en.exception), r"[\u4e00-\u9fff]")
            ds4_i18n.set_lang("zh")

        # 2. non_linear_ini writes exact official OptiScaler.ini keys & resets others to auto
        self.assertIn(("FSR", "FsrNonLinearSRGB", "true"), ds4_opti.non_linear_ini("srgb", True))
        self.assertIn(("FSR", "FsrNonLinearPQ", "auto"), ds4_opti.non_linear_ini("srgb", True))
        self.assertIn(("FSR", "FsrNonLinearPQ", "true"), ds4_opti.non_linear_ini("pq", True))
        self.assertIn(("FSR", "FsrNonLinearColorSpace", "true"), ds4_opti.non_linear_ini("auto", True))
        off_vals = ds4_opti.non_linear_ini("srgb", False)
        self.assertTrue(all(v == "auto" for _, _, v in off_vals))

        # 3. Auto-clean older plugin ZIPs in ~/Downloads without touching unrelated files
        with tempfile.TemporaryDirectory() as tmp:
            dl = os.path.join(tmp, "Downloads")
            os.makedirs(dl)
            old1 = os.path.join(dl, "FSR4Lite-On-SteamOS-3.0.1-full.zip")
            old2 = os.path.join(dl, "FSR4Lite-On-SteamOS-3.0.2-lite.zip")
            keep = os.path.join(dl, "FSR4Lite-On-SteamOS-3.0.3-full.zip")
            other = os.path.join(dl, "unrelated-archive.zip")
            for p in (old1, old2, keep, other):
                write_bytes(p, b"ZIP")
            up = dk_update.Updates(
                repo="x7c46/FSR4Lite-On-SteamOS", folder="FSR4Lite", asset_prefix="FSR4Lite-On-SteamOS",
                variant="full", plugin_name="FSR4Lite On SteamOS", package_name="fsr4-lite",
                current="3.0.2", home=tmp, required=dk_update.REQUIRED, flags=[],
            )
            removed = up._cleanup_old_zips("FSR4Lite-On-SteamOS-3.0.3-full.zip")
            self.assertEqual(set(removed), {"FSR4Lite-On-SteamOS-3.0.1-full.zip", "FSR4Lite-On-SteamOS-3.0.2-lite.zip"})
            self.assertFalse(os.path.exists(old1))
            self.assertFalse(os.path.exists(old2))
            self.assertTrue(os.path.isfile(keep))
            self.assertTrue(os.path.isfile(other))

        # 4. End-to-end startup _initial_scan() refresh + set_non_linear RPC + CheckPage compat_dx12 diagnostics
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            # Build a fake Steam library containing Avowed (pre-v3.0.0 install lacking game_name in manifest)
            # + Clair Obscur: Expedition 33 (fsr4_nl=srgb) + Palworld (dx12=linux_required)
            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            av_dir = os.path.join(steam_apps, "common", "Avowed")
            e33_dir = os.path.join(steam_apps, "common", "Expedition33")
            pw_dir = os.path.join(steam_apps, "common", "Palworld")
            for d, exe in ((av_dir, "Alabama-Win64-Shipping.exe"), (e33_dir, "Sandfall-Win64-Shipping.exe"),
                           (pw_dir, "Palworld-Win64-Shipping.exe")):
                write_bytes(os.path.join(d, exe), b"MZ")
                write_bytes(os.path.join(d, "nvngx_dlss.dll"), b"MZ")
            write_bytes(os.path.join(steam_apps, "appmanifest_2457220.acf"),
                        b'"AppState" { "appid" "2457220" "name" "Avowed" "installdir" "Avowed" }')
            write_bytes(os.path.join(steam_apps, "appmanifest_1903340.acf"),
                        b'"AppState" { "appid" "1903340" "name" "Clair Obscur: Expedition 33" "installdir" "Expedition33" }')
            write_bytes(os.path.join(steam_apps, "appmanifest_1623730.acf"),
                        b'"AppState" { "appid" "1623730" "name" "Palworld" "installdir" "Palworld" }')

            # Pre-v3.0.0 manifest for Avowed (no game_name field, AutoExposure=auto)
            write_bytes(os.path.join(av_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[InitFlags]\r\nAutoExposure=auto\r\n")
            write_bytes(os.path.join(av_dir, ds4_opti.META, "manifest.json"),
                        json.dumps({"proxy": "dxgi.dll", "created": ["dxgi.dll", "OptiScaler.ini"],
                                    "backups": [], "exe_name": "Alabama-Win64-Shipping.exe"}).encode("utf-8"))
            write_bytes(os.path.join(e33_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"FsrNonLinearColorSpace=auto\r\nFsrNonLinearSRGB=auto\r\nFsrNonLinearPQ=auto\r\n")
            write_bytes(os.path.join(e33_dir, ds4_opti.META, "manifest.json"),
                        json.dumps({"proxy": "dxgi.dll", "created": ["dxgi.dll", "OptiScaler.ini"],
                                    "backups": [], "exe_name": "Sandfall-Win64-Shipping.exe",
                                    "game_name": "Clair Obscur: Expedition 33"}).encode("utf-8"))
            write_bytes(os.path.join(fake_decky.DECKY_PLUGIN_SETTINGS_DIR, "games.json"),
                        json.dumps({
                            "2457220": {"exe_dir": av_dir, "proxy": "dxgi.dll", "tried": ["dxgi.dll"]},
                            "1903340": {"exe_dir": e33_dir, "proxy": "dxgi.dll", "tried": ["dxgi.dll"]},
                            "1623730": {"exe_dir": pw_dir, "proxy": "dxgi.dll", "tried": ["dxgi.dll"]},
                        }).encode("utf-8"))

            async def run_v303():
                p = main.Plugin()
                await p._main()
                await p._scan_task  # _initial_scan runs scan_games THEN _refresh_settings

                # Startup refresh resolved Avowed's game_name & applied AutoExposure=true!
                self.assertIn("AutoExposure=true", read_text(os.path.join(av_dir, "OptiScaler.ini")))
                av_man = ds4_opti.load_manifest(av_dir)
                self.assertEqual(av_man.get("game_name"), "Avowed")

                # _view exposes fsr4_nl="srgb" for Expedition 33 and "" for Avowed
                st = (await p.get_state())["state"]
                by_id = {g["appid"]: g for g in st["games"]}
                self.assertEqual(by_id[1903340]["fsr4_nl"], "srgb")
                self.assertFalse(by_id[1903340]["non_linear"])
                self.assertEqual(by_id[2457220]["fsr4_nl"], "")

                # set_non_linear toggles FsrNonLinearSRGB=true then resets back to auto
                r_on = await p.set_non_linear(1903340, True)
                self.assertTrue(r_on["ok"])
                self.assertIn("FsrNonLinearSRGB=true", read_text(os.path.join(e33_dir, "OptiScaler.ini")))
                r_off = await p.set_non_linear(1903340, False)
                self.assertTrue(r_off["ok"])
                self.assertIn("FsrNonLinearSRGB=auto", read_text(os.path.join(e33_dir, "OptiScaler.ini")))

                # _diagnose exposes compat_dx12 for Palworld and compat_fsr4_nl for Expedition 33
                d_pw = (await p.diagnose(1623730))["report"]
                self.assertEqual(d_pw["compat_dx12"], "linux_required")
                d_e33 = (await p.diagnose(1903340))["report"]
                self.assertEqual(d_e33["compat_fsr4_nl"], "srgb")

                # English backend RPC error check (zero Chinese chars in en mode)
                await p.set_setting("language", "en")
                r_miss = await p.enable_game(9999999, "")
                self.assertFalse(r_miss["ok"])
                self.assertFalse(re.search(r"[\u4e00-\u9fff]", r_miss["error"]))
                await p.set_setting("language", "auto")
                await p._unload()

            asyncio.run(run_v303())

        # 5. Subdirectory README links & Issue templates present
        repo_root = os.path.abspath(os.path.join(BUILD_DIR, ".."))
        self.assertIn("[LICENSE](LICENSE)", read_text(os.path.join(BUILD_DIR, "README.md")))
        self.assertIn("[LICENSE](LICENSE)", read_text(os.path.join(repo_root, "README.md")))
        self.assertNotIn("FSR4Lite/", read_text(os.path.join(repo_root, "README.md")))
        for tpl in ("bug_report.yml", "native_game_request.yml", "config.yml"):
            self.assertTrue(os.path.isfile(os.path.join(repo_root, ".github", "ISSUE_TEMPLATE", tpl)))

    def test_23_v310_deckscale4_bridges_luma_and_ui(self):
        import hashlib
        import io
        import struct
        import zipfile
        from unittest import mock
        import dk_update
        import ds4_assets
        import ds4_compat
        import ds4_i18n
        import ds4_native_vk
        import ds4_opti

        def make_pe64(major=None, minor=None, bits32=False):
            buf = bytearray(512)
            buf[0:2] = b"MZ"
            pe_off = 0x80
            buf[0x3C:0x40] = struct.pack("<I", pe_off)
            buf[pe_off:pe_off + 4] = b"PE\0\0"
            buf[pe_off + 4:pe_off + 6] = struct.pack("<H", 0x14C if bits32 else 0x8664)
            buf[pe_off + 6:pe_off + 8] = struct.pack("<H", 0)
            if major is not None and minor is not None:
                ms = ((major & 0xFFFF) << 16) | (minor & 0xFFFF)
                vfi = struct.pack("<IIII", 0xFEEF04BD, 0x00010000, ms, 0)
                buf[300:300 + len(vfi)] = vfi
            return bytes(buf)

        # 1. Schema v3 compat.json: 681 main games + 135 bridge entries cleanly separated
        cinfo = ds4_opti.compat_info()
        self.assertEqual(cinfo["schema"], 3)
        self.assertGreaterEqual(cinfo["count"], 680)
        self.assertGreaterEqual(cinfo["bridges_count"], 130)
        self.assertEqual(cinfo["total_count"], cinfo["count"] + cinfo["bridges_count"])

        # Bridge lookups do not pollute main games list
        silksong = ds4_opti.compat_bridge("Hollow Knight: Silksong")
        self.assertEqual(silksong.get("kind"), "unity")
        self.assertEqual(silksong["info"].get("upscaling"), "dlaa")
        belmont = ds4_opti.compat_bridge("Castlevania: Belmont's Curse")
        self.assertEqual(belmont.get("kind"), "unity")
        self.assertEqual(belmont["info"].get("upscaling"), "yes")
        self.assertTrue(belmont["info"].get("force_taa"))
        ln2 = ds4_opti.compat_bridge("Little Nightmares II")
        self.assertEqual(ln2.get("kind"), "luma_ue")
        sekiro = ds4_opti.compat_bridge("Sekiro: Shadows Die Twice")
        self.assertEqual(sekiro.get("kind"), "mod")
        self.assertEqual(sekiro["info"].get("mod"), "SekiroTSR")
        er = ds4_opti.compat_bridge("Elden Ring")
        self.assertEqual(er.get("kind"), "mod")
        self.assertEqual(er["info"].get("mod"), "ERSS-FG")

        ds4_i18n.set_lang("zh")
        self.assertIn("原生抗锯齿", ds4_compat.format_bridge_tip("unity", silksong["info"]))
        self.assertIn("Luma Unreal Engine", ds4_compat.format_bridge_tip("luma_ue", ln2["info"]))
        self.assertIn("SekiroTSR", ds4_compat.format_bridge_tip("mod", sekiro["info"]))
        ds4_i18n.set_lang("en")
        self.assertIn("Native AA", ds4_compat.format_bridge_tip("unity", silksong["info"]))
        self.assertIn("Force TAA", ds4_compat.format_bridge_tip("unity", belmont["info"]))
        ds4_i18n.set_lang("zh")

        # 2. 64-bit Unity 2019.4+ detection vs Unity <2019.4 & 32-bit rejection
        with tempfile.TemporaryDirectory() as tmp:
            u22 = os.path.join(tmp, "u22")
            u6 = os.path.join(tmp, "u6")
            u18 = os.path.join(tmp, "u18")
            u32 = os.path.join(tmp, "u32")
            write_bytes(os.path.join(u22, "UnityPlayer.dll"), make_pe64(2022, 3))
            write_bytes(os.path.join(u6, "UnityPlayer.dll"), make_pe64(6000, 0))
            write_bytes(os.path.join(u18, "UnityPlayer.dll"), make_pe64(2018, 4))
            write_bytes(os.path.join(u32, "UnityPlayer.dll"), make_pe64(2022, 3, bits32=True))
            self.assertEqual(ds4_opti.detect_unity(u22), "2022.3")
            self.assertEqual(ds4_opti.detect_unity(u6), "6000.0")
            self.assertEqual(ds4_opti.detect_unity(u18), "")
            self.assertEqual(ds4_opti.detect_unity(u32), "")

        # 3. Luma coexistence detection (*.addon64 + ReShade) + v10-safe INI + clean restore
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            game = os.path.join(tmp, "luma_game")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(
                os.path.join(pkg, "OptiScaler.ini"),
                b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                b"[Plugins]\r\nLoadReShade=false\r\n[Hotfix]\r\nCreateD3D12DeviceForLuma=auto\r\n"
                b"[Dx11withDx12]\r\nDontUseNTShared=auto\r\n",
            )
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(os.path.join(game, "Game.exe"), make_pe64())
            write_bytes(os.path.join(game, "dxgi.dll"), b"MZ" + b"\x00" * 32 + b"crosire's ReShade" + b"\x00" * 32)
            write_bytes(os.path.join(game, "Luma-Unreal_Engine.addon64"), b"MZ_LUMA")

            info = ds4_opti.analyze(game)
            self.assertEqual(info["hdr"], "luma")
            self.assertEqual(ds4_opti.hdr_tool(game), ("luma", "dxgi.dll"))

            settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": None}
            man = ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[], game_name="Little Nightmares II")
            self.assertTrue(man["luma"])
            self.assertTrue(man["reshade"])
            self.assertEqual(man["reshade_from"], "dxgi.dll")
            self.assertTrue(os.path.isfile(os.path.join(game, "ReShade64.dll")))
            ini_text = read_text(os.path.join(game, "OptiScaler.ini"))
            self.assertIn("LoadReShade=true", ini_text)
            self.assertIn("CreateD3D12DeviceForLuma=false", ini_text)
            self.assertIn("DontUseNTShared=true", ini_text)

            # apply_settings preserves Luma INI overrides
            ds4_opti.apply_settings(game, settings, game_name="Little Nightmares II")
            ini_after = read_text(os.path.join(game, "OptiScaler.ini"))
            self.assertIn("CreateD3D12DeviceForLuma=false", ini_after)
            self.assertIn("LoadReShade=true", ini_after)

            # uninstall restores original Luma dxgi.dll cleanly
            ds4_opti.uninstall(game)
            self.assertFalse(os.path.exists(os.path.join(game, "ReShade64.dll")))
            self.assertIn(b"crosire's ReShade", read_bytes(os.path.join(game, "dxgi.dll")))

        # 4. UnityUpscalerBridge archive extraction, install, ForceTaa toggle, repair, remove & uninstall
        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "data")
            zbuf = io.BytesIO()
            with zipfile.ZipFile(zbuf, "w") as zf:
                zf.writestr("UnityUpscalerBridge/UnityUpscalerBridge.asi", b"MZ_UNITY_BRIDGE_V052")
                zf.writestr("UnityUpscalerBridge/UnityUpscalerBridge.ini",
                            b"[Plugin.UnityUpscalerBridge]\r\nBridgeTaa=true\r\nForceTaa=false\r\n")
            zbytes = zbuf.getvalue()
            zsha = hashlib.sha256(zbytes).hexdigest()
            rel = [{
                "draft": False, "prerelease": False, "tag_name": "v0.5.3", "published_at": "2026-12-31T00:00:00Z",
                "assets": [{
                    "name": "UnityUpscalerBridge-0.5.3-test.zip",
                    "browser_download_url": "https://github.com/cdozdil/UnityUpscalerBridge/releases/download/v0.5.3/UnityUpscalerBridge-0.5.3-test.zip",
                    "state": "uploaded", "size": len(zbytes), "digest": f"sha256:{zsha}",
                }],
            }]
            spec = ds4_assets.newest_unity_bridge(rel)
            self.assertIsNotNone(spec)
            self.assertEqual(spec["tag"], "v0.5.3")

            def fake_dl(url, dest, *a, **kw):
                write_bytes(dest, zbytes)

            with mock.patch("dk_net.download", side_effect=fake_dl):
                tag = ds4_assets._unpack_unity_bridge(data, spec)
            self.assertEqual(tag, "v0.5.3")
            self.assertEqual(ds4_assets.unity_bridge_build(data), "v0.5.3")
            asi_src = ds4_assets.unity_bridge_path(data)
            ini_src = ds4_assets.unity_bridge_ini_path(data)
            self.assertTrue(os.path.isfile(asi_src))
            self.assertTrue(os.path.isfile(ini_src))

            # Install OptiScaler + UnityUpscalerBridge into a Unity game folder
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            ugame = os.path.join(tmp, "silksong")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(os.path.join(ugame, "Silksong.exe"), make_pe64())
            write_bytes(os.path.join(ugame, "UnityPlayer.dll"), make_pe64(2022, 3))

            settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": None}
            ds4_opti.install(ugame, "Silksong.exe", pkg, [f1], settings, upscalers=[], game_name="Hollow Knight: Silksong")
            self.assertTrue(ds4_opti.add_unity_bridge(ugame, asi_src, ini_src, "v0.5.3", force_taa=True))
            self.assertTrue(os.path.isfile(os.path.join(ugame, ds4_opti.UNITY_BRIDGE_REL)))
            self.assertIn("ForceTaa=true", read_text(os.path.join(ugame, ds4_opti.UNITY_BRIDGE_INI_REL)))
            self.assertIn("LoadAsiPlugins=true", read_text(os.path.join(ugame, "OptiScaler.ini")))

            # Toggle ForceTaa off
            self.assertTrue(ds4_opti.set_unity_bridge_ini(ugame, False))
            self.assertIn("ForceTaa=false", read_text(os.path.join(ugame, ds4_opti.UNITY_BRIDGE_INI_REL)))

            # Repair puts back deleted UnityUpscalerBridge.asi
            os.remove(os.path.join(ugame, ds4_opti.UNITY_BRIDGE_REL))
            fixed = ds4_opti.repair(ugame, pkg, [f1], settings, unity_bridge_asi=asi_src, unity_bridge_ini=ini_src)
            self.assertIn(ds4_opti.UNITY_BRIDGE_REL, fixed)
            self.assertTrue(os.path.isfile(os.path.join(ugame, ds4_opti.UNITY_BRIDGE_REL)))

            # Remove Unity Bridge cleanly
            self.assertTrue(ds4_opti.remove_unity_bridge(ugame))
            self.assertFalse(os.path.exists(os.path.join(ugame, ds4_opti.UNITY_BRIDGE_REL)))
            self.assertIn("LoadAsiPlugins=auto", read_text(os.path.join(ugame, "OptiScaler.ini")))

            # Re-add and verify full uninstall leaves game folder completely clean
            ds4_opti.add_unity_bridge(ugame, asi_src, ini_src, "v0.5.3", force_taa=True)
            ds4_opti.uninstall(ugame)
            self.assertFalse(os.path.exists(os.path.join(ugame, ds4_opti.SUBFOLDER)))
            self.assertFalse(os.path.exists(os.path.join(ugame, ds4_opti.META)))

        # 5. Compact non-truncating toast summary (Proton + Native Vulkan)
        ds4_i18n.set_lang("zh")
        self.assertEqual(
            ds4_opti.format_live_summary("DLSS", (640, 360, 1280, 720)),
            "DLSS → FSR4 · 640×360 → 1280×720 (性能)",
        )
        self.assertEqual(
            ds4_opti.format_live_summary("DLSS", (427, 240, 1280, 720)),
            "DLSS → FSR4 · 427×240 → 1280×720 (极速)",
        )
        nlog = (
            "context: 1280x800 from up to 1280x800, flags 0x1, the FSR4L-i8 network (id 0x1)\n"
            "network (re)started: the standard preset (854x534 -> 1280x800, id 0x1)\n"
        )
        nv, _nd, ns = ds4_native_vk.parse_fsr4up_log(nlog, live=True)
        self.assertEqual(nv, "lite")
        self.assertEqual(ns, "Vulkan → FSR4 · 854×534 → 1280×800 (质量)")

        # 6. Auto-cleanup removes older DeckScale4 ZIPs in ~/Downloads while leaving unrelated files untouched
        with tempfile.TemporaryDirectory() as tmp:
            dl = os.path.join(tmp, "Downloads")
            os.makedirs(dl)
            old1 = os.path.join(dl, "DeckScale4-3.0.9-full.zip")
            old2 = os.path.join(dl, "DeckScale4-3.1.0-full.zip")
            keep = os.path.join(dl, "DeckScale4-3.1.1-full.zip")
            unrelated = os.path.join(dl, "other-plugin-1.0.0-full.zip")
            for p in (old1, old2, keep, unrelated):
                write_bytes(p, b"ZIP")
            up = dk_update.Updates(
                repo="x7c46/DeckScale4", folder="DeckScale4", asset_prefix="DeckScale4",
                variant="full", plugin_name="DeckScale 4", package_name="deckscale4",
                current="3.1.0", home=tmp, required=dk_update.REQUIRED, flags=[],
            )
            removed = up._cleanup_old_zips("DeckScale4-3.1.1-full.zip")
            self.assertEqual(set(removed), {"DeckScale4-3.0.9-full.zip", "DeckScale4-3.1.0-full.zip"})
            self.assertTrue(os.path.isfile(keep))
            self.assertTrue(os.path.isfile(unrelated))

        # 7. End-to-end Plugin: legacy overlay_size migration, Unity RPCs, telemetry in live_status, diagnose flags
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            # Seed legacy overlay_size="huge" -> should normalize cleanly to "max"
            write_bytes(os.path.join(fake_decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json"),
                        json.dumps({"overlay_size": "huge", "language": "zh"}).encode("utf-8"))
            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            ss_dir = os.path.join(steam_apps, "common", "Silksong")
            write_bytes(os.path.join(ss_dir, "Silksong.exe"), make_pe64())
            write_bytes(os.path.join(ss_dir, "UnityPlayer.dll"), make_pe64(2022, 3))
            write_bytes(os.path.join(steam_apps, "appmanifest_1030300.acf"),
                        b'"AppState" { "appid" "1030300" "name" "Hollow Knight: Silksong" "installdir" "Silksong" }')

            # Prepare OptiScaler + AMD + Unity Bridge local caches
            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_t")
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_t")
            for fn, spec in ds4_assets.FSR4_FILES.items():
                p_f = os.path.join(rt, "fsr4", fn)
                os.makedirs(os.path.dirname(p_f), exist_ok=True)
                with open(p_f, "wb") as f:
                    f.truncate(spec["size"])
            ub_dir = os.path.join(rt, "unity_bridge")
            write_bytes(os.path.join(ub_dir, "UnityUpscalerBridge.asi"), b"MZ_UB")
            write_bytes(os.path.join(ub_dir, "UnityUpscalerBridge.ini"), b"[Plugin.UnityUpscalerBridge]\r\nForceTaa=false\r\n")
            write_bytes(os.path.join(ub_dir, "latest.txt"), b"v0.5.2")

            async def run_v310():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                self.assertEqual(p.settings["overlay_size"], "max")
                self.assertEqual(main.PLUGIN_NAME, "DeckScale 4")
                self.assertEqual(main.ASSET_PREFIX, "DeckScale4")

                st = (await p.get_state())["state"]
                self.assertGreaterEqual(st["compat_bridges"], 130)
                ss = next(g for g in st["games"] if g["appid"] == 1030300)
                self.assertEqual(ss["unity"], "2022.3")
                self.assertEqual(ss["bridge_kind"], "unity")
                self.assertTrue(ss["unity_bridge"])  # Wiki-verified Unity game without upscalers defaults on

                # Enable game installs OptiScaler + UnityUpscalerBridge.asi together
                en = await p.enable_game(1030300, "")
                self.assertTrue(en["ok"], en)
                self.assertTrue(os.path.isfile(os.path.join(ss_dir, ds4_opti.UNITY_BRIDGE_REL)))
                # Toggle ForceTaa live
                ft = await p.set_unity_force_taa(1030300, True)
                self.assertTrue(ft["ok"])
                self.assertIn("ForceTaa=true", read_text(os.path.join(ss_dir, ds4_opti.UNITY_BRIDGE_INI_REL)))

                # Diagnose reports unity_bridge & unity_force_taa
                diag = (await p.diagnose(1030300))["report"]
                self.assertEqual(diag["unity_bridge"], "v0.5.2")
                self.assertTrue(diag["unity_force_taa"])

                # live_status returns structured telemetry for 2-line vertical-arrow card
                await p.session_started(1030300)
                write_bytes(
                    os.path.join(ss_dir, "OptiScaler.log"),
                    (
                        "[00:00:01] Hooked ffxProvider_FSR4Lite_Int8\n"
                        "[00:00:01] Loaded amdxcffx64.dll\n"
                        "[00:00:02] NVSDK_NGX_D3D11_Init\n"
                        "[00:00:02] IFeature::SetHandle Handle: 1000000\n"
                        "[00:00:03] Render Resolution: 640x360, Display Resolution 1280x720\n"
                    ).encode("utf-8"),
                )
                ls = await p.live_status(1030300)
                self.assertEqual(ls["status"], "active")
                self.assertEqual(ls["telemetry"], {
                    "source": "DLSS", "render": "640×360", "display": "1280×720", "mode": "性能",
                })
                await p._unload()

            asyncio.run(run_v310())

        # 8. Frontend bundle verification (DeckScale 4 SteamOS tactile emerald 3-tab UI, unified header, CheckPage helpers)
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        for marker in (
            "DeckScale 4", "ds4-titlebar", "ds4-seg", "ds4-metric", "#2f855c", "#39996d", "#6ec098",
            "0 0 12 15", "<GameDir>", "mako-run|lsfg-vk|lsfg", "set_unity_bridge", "set_unity_force_taa",
            "FSR 4.1.2 Lite 已生效",
        ):
            self.assertIn(marker, bundle, f"Missing v3.1.0 frontend marker: {marker}")
        # Ensure crimson red accents & legacy subpage '‹ 主页' prefix are completely removed
        self.assertNotIn("#c94448", bundle)
        self.assertNotIn("‹ 主页", bundle)
        self.assertNotIn("FSR4Lite-On-SteamOS", bundle)
        self.assertNotIn("drew1522", bundle)
        self.assertEqual(ds4_opti.META, ".deckscale4")
        pkg_meta = json.loads(read_text(os.path.join(BUILD_DIR, "package.json")))
        self.assertEqual(pkg_meta["name"], "deckscale4")
        self.assertEqual(pkg_meta["decky"]["folder"], "DeckScale4")
        # Streamlined 4-option overlay size (no xlarge/huge entries in overlaySizes options)
        self.assertNotIn('["xlarge"', bundle)
        self.assertNotIn('["huge"', bundle)

    def test_24_v310_security_hardening(self):
        from unittest import mock
        import ds4_assets
        import ds4_opti

        # 1. REFramework uninstall must NEVER delete third-party user mods added inside reframework/ later
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            ref_dll = os.path.join(tmp, "ref_dinput8.dll")
            game = os.path.join(tmp, "mhw")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(ref_dll, b"MZ_REF")
            write_bytes(os.path.join(game, "MonsterHunterWilds.exe"), b"MZ")

            settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": None}
            ds4_opti.install(game, "MonsterHunterWilds.exe", pkg, [f1], settings,
                             upscalers=["FSR 3.1"], reframework=ref_dll, game_name="Monster Hunter Wilds")
            # Simulate REFramework creating folders + root log, AND user adding a 3rd-party Lua mod afterwards
            os.makedirs(os.path.join(game, "reframework", "plugins"), exist_ok=True)
            os.makedirs(os.path.join(game, "reframework", "data"), exist_ok=True)
            user_mod = os.path.join(game, "reframework", "autorun", "my_custom_mod.lua")
            write_bytes(user_mod, b"-- user third-party mod")
            write_bytes(os.path.join(game, "re2_framework_log.txt"), b"log")

            ds4_opti.uninstall(game)
            # Plugin files & root REFramework logs/config are removed, empty folders pruned, USER MOD PRESERVED!
            self.assertFalse(os.path.exists(os.path.join(game, "dinput8.dll")))
            self.assertFalse(os.path.exists(os.path.join(game, "dxgi.dll")))
            self.assertFalse(os.path.exists(os.path.join(game, "re2_fw_config.txt")))
            self.assertFalse(os.path.exists(os.path.join(game, "re2_framework_log.txt")))
            self.assertFalse(os.path.exists(os.path.join(game, "reframework", "plugins")))
            self.assertFalse(os.path.exists(os.path.join(game, "reframework", "data")))
            self.assertTrue(os.path.isfile(user_mod))
            self.assertEqual(read_bytes(user_mod), b"-- user third-party mod")

            # Clean case: when reframework/ has ONLY empty scaffolding folders (no user mods), prune removes it completely
            game2 = os.path.join(tmp, "mhw2")
            write_bytes(os.path.join(game2, "MonsterHunterWilds.exe"), b"MZ")
            ds4_opti.install(game2, "MonsterHunterWilds.exe", pkg, [f1], settings,
                             upscalers=["FSR 3.1"], reframework=ref_dll, game_name="Monster Hunter Wilds")
            os.makedirs(os.path.join(game2, "reframework", "autorun"), exist_ok=True)
            os.makedirs(os.path.join(game2, "reframework", "plugins"), exist_ok=True)
            ds4_opti.uninstall(game2)
            self.assertFalse(os.path.exists(os.path.join(game2, "reframework")))

        # 2. Mandatory SHA-256 enforcement across OptiScaler, OptiPatcher, REFramework & UnityUpscalerBridge
        no_digest_opti = [{
            "draft": False,
            "assets": [{
                "name": "OptiScaler_v10.0.1-pre1_20261231_abcd.7z",
                "browser_download_url": "https://github.com/optiscaler/OptiScaler-nightly/releases/download/n/OptiScaler_v10.0.1-pre1_20261231_abcd.7z",
                "size": 70000000, "state": "uploaded", "created_at": "2026-12-31T00:00:00Z",
            }],
        }]
        self.assertIsNone(ds4_assets.newest_nightly(no_digest_opti))

        no_digest_op = [{
            "draft": False, "prerelease": False, "tag_name": "v0.46", "published_at": "2026-12-31T00:00:00Z",
            "assets": [{
                "name": "OptiPatcher_v0.46.asi",
                "browser_download_url": "https://github.com/optiscaler/OptiPatcher/releases/download/v0.46/OptiPatcher_v0.46.asi",
                "size": 124928, "state": "uploaded", "updated_at": "2026-12-31T00:00:00Z",
            }],
        }]
        self.assertIsNone(ds4_assets.newest_optipatcher(no_digest_op))

        no_digest_ub = [{
            "draft": False, "prerelease": False, "tag_name": "v0.5.3", "published_at": "2026-12-31T00:00:00Z",
            "assets": [{
                "name": "UnityUpscalerBridge-0.5.3.zip",
                "browser_download_url": "https://github.com/cdozdil/UnityUpscalerBridge/releases/download/v0.5.3/UnityUpscalerBridge-0.5.3.zip",
                "size": 320600, "state": "uploaded", "updated_at": "2026-12-31T00:00:00Z",
            }],
        }]
        self.assertIsNone(ds4_assets.newest_unity_bridge(no_digest_ub))

        # Direct _unpack_* calls MUST refuse missing/invalid SHA-256 before ever touching dk_net.download
        with tempfile.TemporaryDirectory() as tmp:
            bad_spec = {"name": "OptiScaler_x", "tag": "v1", "url": "https://github.com/x", "size": 100, "sha256": None}
            with mock.patch("dk_net.download", side_effect=AssertionError("must not download without sha256")):
                with self.assertRaises(RuntimeError):
                    ds4_assets._unpack_optiscaler(tmp, "7zz", bad_spec)
                with self.assertRaises(RuntimeError):
                    ds4_assets._unpack_optipatcher(tmp, bad_spec)
                with self.assertRaises(RuntimeError):
                    ds4_assets._unpack_reframework(tmp, bad_spec)
                with self.assertRaises(RuntimeError):
                    ds4_assets._unpack_unity_bridge(tmp, bad_spec)

        # 3. Pre-existing user UnityUpscalerBridge.ini must be backed up before editing and restored losslessly
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            ub_asi = os.path.join(tmp, "UnityUpscalerBridge.asi")
            ub_ini = os.path.join(tmp, "UnityUpscalerBridge.ini")
            game = os.path.join(tmp, "unity_custom")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(ub_asi, b"MZ_UB_ASI")
            write_bytes(ub_ini, b"[Plugin.UnityUpscalerBridge]\r\nForceTaa=false\r\n")
            write_bytes(os.path.join(game, "Game.exe"), b"MZ")

            settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": None}
            ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[])
            user_ini_path = os.path.join(game, ds4_opti.UNITY_BRIDGE_INI_REL)
            orig_user_ini = b"[Plugin.UnityUpscalerBridge]\r\nCustomUserKey=42\r\nForceTaa=false\r\n"
            write_bytes(user_ini_path, orig_user_ini)

            # Enabling Unity Bridge backs up original INI first, keeps CustomUserKey, updates ForceTaa
            self.assertTrue(ds4_opti.add_unity_bridge(game, ub_asi, ub_ini, "v0.5.2", force_taa=True))
            edited = read_text(user_ini_path)
            self.assertIn("CustomUserKey=42", edited)
            self.assertIn("ForceTaa=true", edited)
            mf = ds4_opti.load_manifest(game)
            self.assertIn(ds4_opti.UNITY_BRIDGE_INI_REL, mf["backups"])
            self.assertIn(ds4_opti.UNITY_BRIDGE_INI_REL, mf["created"])

            # Disabling Unity Bridge restores the exact byte-for-byte original user INI
            self.assertTrue(ds4_opti.remove_unity_bridge(game))
            self.assertFalse(os.path.exists(os.path.join(game, ds4_opti.UNITY_BRIDGE_REL)))
            self.assertTrue(os.path.isfile(user_ini_path))
            self.assertEqual(read_bytes(user_ini_path), orig_user_ini)

            # Full uninstall after re-enabling ALSO restores the exact original user INI
            self.assertTrue(ds4_opti.add_unity_bridge(game, ub_asi, ub_ini, "v0.5.2", force_taa=True))
            ds4_opti.uninstall(game)
            self.assertTrue(os.path.isfile(user_ini_path))
            self.assertEqual(read_bytes(user_ini_path), orig_user_ini)

            # Untracked user INI (not in manifest['created'] or ['backups']) must NEVER be deleted by remove_unity_bridge()
            game_untracked = os.path.join(tmp, "unity_untracked")
            write_bytes(os.path.join(game_untracked, "Game.exe"), b"MZ")
            ds4_opti.install(game_untracked, "Game.exe", pkg, [f1], settings, upscalers=[])
            ds4_opti.add_unity_bridge(game_untracked, ub_asi, None, "v0.5.2", force_taa=False)
            # Simulate an untracked INI by removing UNITY_BRIDGE_INI_REL from created/backups
            mf2 = ds4_opti.load_manifest(game_untracked)
            mf2["created"] = [r for r in mf2["created"] if r != ds4_opti.UNITY_BRIDGE_INI_REL]
            mf2["backups"] = [r for r in mf2["backups"] if r != ds4_opti.UNITY_BRIDGE_INI_REL]
            ds4_opti._save(os.path.join(game_untracked, ds4_opti.META), mf2)
            untracked_ini = os.path.join(game_untracked, ds4_opti.UNITY_BRIDGE_INI_REL)
            write_bytes(untracked_ini, b"KEEP_UNTRACKED=1\n")
            ds4_opti.remove_unity_bridge(game_untracked)
            self.assertTrue(os.path.isfile(untracked_ini))
            self.assertEqual(read_bytes(untracked_ini), b"KEEP_UNTRACKED=1\n")

        # 4. Legacy v1.x ds4_legacy.disable() must NEVER delete .sml-backup when current file conflicts
        import dk_fs
        import ds4_legacy
        with tempfile.TemporaryDirectory() as tmp:
            gdir = os.path.join(tmp, "legacy_conflict")
            shim = os.path.join(gdir, "amdxc64.dll")
            bak = shim + ds4_legacy.BACKUP
            write_bytes(shim, b"NEW_GAME_UPDATE_DLL")
            write_bytes(bak, b"ORIGINAL_USER_BACKUP_DLL")
            mpath = os.path.join(tmp, "manifest.json")
            dk_fs.write_json(mpath, {
                "55555": {
                    "target_dir": gdir,
                    "files": {"amdxc64.dll": "0" * 64},  # Digest mismatch -> conflict!
                    "backups": ["amdxc64.dll"],
                    "launch_original": "",
                    "launch_applied": "WINEDLLOVERRIDES=amdxc64=n,b %command%",
                }
            })
            mf_leg = ds4_legacy.Manifest(mpath)
            res = ds4_legacy.disable(mf_leg, 55555, "WINEDLLOVERRIDES=amdxc64=n,b %command%")
            self.assertEqual(res["launch_options"], "")
            self.assertTrue(os.path.isfile(shim))
            self.assertTrue(os.path.isfile(bak))
            self.assertEqual(read_bytes(shim), b"NEW_GAME_UPDATE_DLL")
            self.assertEqual(read_bytes(bak), b"ORIGINAL_USER_BACKUP_DLL")
            self.assertIn("amdxc64.dll", res["kept"])
            self.assertIn("amdxc64.dll" + ds4_legacy.BACKUP, res["kept"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
