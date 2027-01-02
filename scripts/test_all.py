import asyncio
import contextlib
import hashlib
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
import unittest.mock as _mock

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


@contextlib.contextmanager
def fake_fsr4_cache(runtime_dir):
    """Populate small SHA-256-verified dummy AMD FSR 4 DLLs in runtime_dir/fsr4 and patch ds4_assets.FSR4_FILES."""
    import ds4_assets
    patched = {}
    for fn in ds4_assets.FSR4_FILES:
        payload = b"MZ_FAKE_FSR4_" + fn.encode("ascii")
        write_bytes(os.path.join(runtime_dir, "fsr4", fn), payload)
        patched[fn] = {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
    with _mock.patch.dict(ds4_assets.FSR4_FILES, patched):
        yield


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
            "OptiScaler v10.0.1-pre1 (Jan 1, 2027)",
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
                d_rdr = await p.disable_game(1174180, r_rdr["launch_options"])
                self.assertTrue(d_rdr["ok"] and d_rdr["pending_confirm"])
                self.assertTrue((await p.confirm_disable_game(1174180, d_rdr["launch_options"]))["ok"])

                # Enable Monster Hunter Wilds -> offline REFramework nightly-01482 + QUOTED WINEDLLOVERRIDES!
                r_mhw = await p.enable_game(2246340, "")
                self.assertTrue(r_mhw["ok"], r_mhw)
                self.assertEqual(r_mhw["launch_options"], 'WINEDLLOVERRIDES="dxgi=n,b;dinput8=n,b" %command%')
                self.assertTrue(os.path.isfile(os.path.join(mhw_dir, "dinput8.dll")))
                self.assertTrue(os.path.isfile(os.path.join(mhw_dir, "dxgi.dll")))

                # Disable Monster Hunter Wilds -> staged 2-phase cleanly restores empty launch options & removes files
                d_mhw = await p.disable_game(2246340, r_mhw["launch_options"])
                self.assertTrue(d_mhw["ok"] and d_mhw["pending_confirm"], d_mhw)
                self.assertEqual(d_mhw["launch_options"], "")
                self.assertIn("2246340", p.registry)
                self.assertTrue((await p.confirm_disable_game(2246340, d_mhw["launch_options"]))["ok"])
                self.assertNotIn("2246340", p.registry)
                self.assertFalse(os.path.exists(os.path.join(mhw_dir, "dinput8.dll")))
                self.assertFalse(os.path.exists(os.path.join(mhw_dir, "dxgi.dll")))

                # Enable GTA V Enhanced -> adds -nobattleye
                r_gta = await p.enable_game(3240220, "")
                self.assertTrue(r_gta["ok"], r_gta)
                self.assertEqual(r_gta["launch_options"], "WINEDLLOVERRIDES=dxgi=n,b %command% -nobattleye")
                d_gta = await p.disable_game(3240220, r_gta["launch_options"])
                self.assertTrue(d_gta["ok"] and d_gta["pending_confirm"], d_gta)
                self.assertEqual(d_gta["launch_options"], "")
                self.assertTrue((await p.confirm_disable_game(3240220, d_gta["launch_options"]))["ok"])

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
        self.assertIn("nightly-01482", js)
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

                # Staged uninstall keeps registry record until confirm_disable_game verifies restored launch options
                d_sw = await p.disable_game(400001, r_sw["launch_options"])
                self.assertTrue(d_sw["ok"] and d_sw["pending_confirm"], d_sw)
                self.assertEqual(d_sw["launch_options"], orig_opts)
                self.assertIn("400001", p.registry)
                c_sw = await p.confirm_disable_game(400001, d_sw["launch_options"])
                self.assertTrue(c_sw["ok"], c_sw)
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

        # 0. Version baseline 3.1.1 & semver ordering over 3.1.0..3.0.0 and 2.2.63
        pmeta = json.loads(read_text(os.path.join(BUILD_DIR, "plugin.json")))
        pkg = json.loads(read_text(os.path.join(BUILD_DIR, "package.json")))
        self.assertEqual(pmeta["name"], "DeckScale 4")
        self.assertEqual(pmeta["version"], "3.1.1")
        self.assertEqual(pkg["version"], "3.1.1")
        self.assertGreater(dk_update.version_tuple("3.1.1"), dk_update.version_tuple("3.1.0"))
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

        # 3. Auto-clean older same-variant plugin ZIPs in ~/Downloads without touching opposite variant or unrelated files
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
            self.assertEqual(set(removed), {"FSR4Lite-On-SteamOS-3.0.1-full.zip"})
            self.assertFalse(os.path.exists(old1))
            self.assertTrue(os.path.isfile(old2))  # opposite-variant Lite ZIP preserved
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

            with fake_fsr4_cache(rt):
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

    def test_25_v311_launch_args_and_coexistence(self):
        import ds4_assets
        import ds4_native_vk
        import ds4_opti

        # 1. Byte-for-byte preservation of Mako + CheatDeck (double spaces inside quotes) + LSFG prefixes
        combo_prefix = (
            'PROTON_REMOTE_DEBUG_CMD="/home/deck/My  Trainers/pal.exe" '
            'PRESSURE_VESSEL_FILESYSTEMS_RW="/home/deck/My  Cheats" '
            'ENABLE_LSFG=1 LSFG_MULTIPLIER=2 ~/lsfg mako-run'
        )
        base = f'{combo_prefix} %command% --note "-dx12" --skip-intro'

        # Quoted "-dx12" must NOT count as active -dx12 flag
        self.assertFalse(ds4_opti.has_argument(base, "-dx12"))
        # Adding -dx12 appends strictly after %command% without mangling prefix or quoted spaces
        with_dx12 = ds4_opti.with_argument(base, "-dx12")
        self.assertEqual(with_dx12, f'{combo_prefix} %command% --note "-dx12" --skip-intro -dx12')
        self.assertTrue(ds4_opti.has_argument(with_dx12, "-dx12"))
        # Idempotent repeat add
        self.assertEqual(ds4_opti.with_argument(with_dx12, "-dx12"), with_dx12)
        # Mutual exclusion: switching to -dx11 replaces unquoted -dx12 while preserving quoted "-dx12" and prefix
        with_dx11 = ds4_opti.with_argument(with_dx12, "-dx11")
        self.assertEqual(with_dx11, f'{combo_prefix} %command% --note "-dx12" --skip-intro -dx11')
        self.assertFalse(ds4_opti.has_argument(with_dx11, "-dx12"))
        self.assertTrue(ds4_opti.has_argument(with_dx11, "-dx11"))
        # Removing -dx11 restores original byte-for-byte
        self.assertEqual(ds4_opti.without_argument(with_dx11, "-dx11"), base)
        # Pre-existing user -dx12 in original is NEVER stripped on uninstall
        user_had_dx12 = f'{combo_prefix} %command% -dx12'
        self.assertEqual(ds4_opti.without_argument(user_had_dx12, "-dx12", original=user_had_dx12), user_had_dx12)
        # Raw options without %command% work cleanly too
        self.assertEqual(ds4_opti.with_argument("", "-dx12"), "-dx12")
        self.assertEqual(ds4_opti.with_argument("-fullscreen", "-dx12"), "-fullscreen -dx12")
        self.assertEqual(ds4_opti.without_argument("-fullscreen -dx12", "-dx12"), "-fullscreen")

        # 2. Native Vulkan env vars MUST be inserted BEFORE wrapper commands (~/lsfg, mako-run, cheatdeck)
        nat_in = 'ENABLE_LSFG=1 ~/lsfg mako-run %command% --fullscreen'
        nat_out = ds4_native_vk.with_env_vars(nat_in, {"SAVAGEWIND_FSR4_LIB": "/a/b.so", "FSR4UP_LOG": "/c.log"})
        self.assertEqual(
            nat_out,
            'ENABLE_LSFG=1 SAVAGEWIND_FSR4_LIB="/a/b.so" FSR4UP_LOG="/c.log" ~/lsfg mako-run %command% --fullscreen',
        )
        nat_restored = ds4_native_vk.without_env_vars(
            nat_out, ["SAVAGEWIND_FSR4_LIB", "FSR4UP_LOG"], original=nat_in, applied=nat_out,
        )
        self.assertEqual(nat_restored, nat_in)

        # 3. End-to-end Plugin: Palworld auto-adds required -dx12 alongside Mako+CheatDeck+LSFG,
        #    set_launch_arg rejects arbitrary flags, toggles safely, and disable_game restores byte-for-byte
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            pw_dir = os.path.join(steam_apps, "common", "Palworld")
            os.makedirs(pw_dir, exist_ok=True)
            write_bytes(os.path.join(pw_dir, "Palworld-Win64-Shipping.exe"), b"MZ" + b"\x00" * 64)
            write_bytes(os.path.join(pw_dir, "nvngx_dlss.dll"), b"MZ")
            write_bytes(os.path.join(steam_apps, "appmanifest_1623730.acf"),
                        b'"AppState" { "appid" "1623730" "name" "Palworld" "installdir" "Palworld" }')

            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_t")
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_t")

            async def run_v311():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                st = (await p.get_state())["state"]
                pw = next(g for g in st["games"] if g["appid"] == 1623730)
                self.assertEqual(pw["recommended_arg"], "-dx12")
                self.assertTrue(pw["recommended_arg_required"])

                # Enable with Mako + CheatDeck + LSFG already present -> preserves prefix & auto-appends -dx12
                orig_opts = f'{combo_prefix} %command%'
                en = await p.enable_game(1623730, orig_opts)
                self.assertTrue(en["ok"] and en.get("pending_confirm"), en)
                self.assertEqual(en["launch_options"], f'WINEDLLOVERRIDES=dxgi=n,b {combo_prefix} %command% -dx12')
                self.assertTrue((await p.confirm_launch_options(1623730, en["launch_options"]))["ok"])

                # set_launch_arg rejects non-whitelisted / injection attempts
                bad = await p.set_launch_arg(1623730, "; rm -rf /", True, en["launch_options"])
                self.assertFalse(bad["ok"])
                bad2 = await p.set_launch_arg(1623730, "mako-run", False, en["launch_options"])
                self.assertFalse(bad2["ok"])

                # Toggle -dx12 -> -force-d3d12 stages until confirm_launch_options (keeps Mako+CheatDeck+LSFG byte-for-byte)
                sw = await p.set_launch_arg(1623730, "-force-d3d12", True, en["launch_options"])
                self.assertTrue(sw["ok"] and sw.get("pending_confirm"))
                self.assertEqual(sw["launch_options"], f'WINEDLLOVERRIDES=dxgi=n,b {combo_prefix} %command% -force-d3d12')
                # Before confirm_launch_options, added_args is NOT prematurely committed!
                self.assertEqual((await p.diagnose(1623730))["report"]["added_args"], ["-dx12"])
                self.assertTrue((await p.confirm_launch_options(1623730, sw["launch_options"]))["ok"])
                diag = (await p.diagnose(1623730))["report"]
                self.assertEqual(diag["recommended_arg"], "-dx12")
                self.assertEqual(diag["added_args"], ["-force-d3d12"])

                # Disable game cleanly removes WINEDLLOVERRIDES + tracked -force-d3d12, leaving Mako+CheatDeck+LSFG intact
                dis = await p.disable_game(1623730, sw["launch_options"])
                self.assertTrue(dis["ok"] and dis["pending_confirm"], dis)
                self.assertEqual(dis["launch_options"], orig_opts)
                self.assertTrue((await p.confirm_disable_game(1623730, dis["launch_options"]))["ok"])
                await p._unload()

            with fake_fsr4_cache(rt):
                asyncio.run(run_v311())

        # 4. Frontend bundle includes one-click launch arg controls
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        for marker in ("set_launch_arg", "ds4-arg-grid", "ds4-arg-btn", "ds4-arg-hint", "一键添加", "-force-d3d12"):
            self.assertIn(marker, bundle, f"Missing v3.1.1 frontend marker: {marker}")

    def test_26_v311_five_enhancements(self):
        import hashlib
        import ds4_assets
        import ds4_opti

        # 1. UE DX11 Engine.ini bounded discovery, backup-before-edit & atomic restore
        with tempfile.TemporaryDirectory() as tmp:
            pfx = os.path.join(tmp, "pfx")
            ue_ini = os.path.join(pfx, "drive_c", "users", "steamuser", "AppData", "Local",
                                  "MyUEGame", "Saved", "Config", "WindowsNoEditor", "Engine.ini")
            orig_ini = b"[Core.System]\r\nPaths=../../../Engine/Content\r\n"
            write_bytes(ue_ini, orig_ini)
            found = ds4_opti.find_ue_engine_inis(pfx)
            self.assertEqual(found, [ue_ini])
            recs = ds4_opti.apply_ue_dx11_fix(found, os.path.join(tmp, "ue_bk"))
            self.assertEqual(len(recs), 1)
            self.assertIn("r.NGX.DLSS.DilateMotionVectors=0", read_text(ue_ini))
            self.assertEqual(read_bytes(recs[0]["backup"]), orig_ini)
            res_ue = ds4_opti.restore_ue_dx11_fix(recs)
            self.assertEqual(len(res_ue["restored"]), 1)
            self.assertEqual(res_ue["remaining"], [])
            self.assertEqual(read_bytes(ue_ini), orig_ini)

        # 2. Offline ~/Downloads AMD DLL import (strict size + SHA-256 verification)
        with tempfile.TemporaryDirectory() as tmp:
            dl = os.path.join(tmp, "Downloads")
            dst = os.path.join(tmp, "cache", "test.dll")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            good_bytes = b"MZ_VERIFIED_AMD_DLL_PAYLOAD"
            good_spec = {"size": len(good_bytes), "sha256": hashlib.sha256(good_bytes).hexdigest()}
            # Tampered copy rejected
            write_bytes(os.path.join(dl, "test.dll"), b"MZ_TAMPERED_AMD_DLL_PAYLOAD")
            self.assertFalse(ds4_assets._import_local_fsr4("test.dll", good_spec, dst, [dl]))
            self.assertFalse(os.path.exists(dst))
            # Exact SHA-256 copy imported atomically without touching source in ~/Downloads
            write_bytes(os.path.join(dl, "test.dll"), good_bytes)
            self.assertTrue(ds4_assets._import_local_fsr4("test.dll", good_spec, dst, [dl]))
            self.assertEqual(read_bytes(dst), good_bytes)
            self.assertTrue(os.path.isfile(os.path.join(dl, "test.dll")))

        # 3. End-to-end Plugin: experimental toggle, set_overlay_menu, set_ue_dx11_fix (+ uninstall restore),
        #    and set_target_exe migration + path-traversal rejection
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            gdir = os.path.join(steam_apps, "common", "MultiExeGame")
            sub_dir = os.path.join(gdir, "Binaries", "Win64")
            write_bytes(os.path.join(gdir, "Launcher.exe"), b"MZ" + b"\x00" * 64)
            write_bytes(os.path.join(sub_dir, "Game-Win64-Shipping.exe"), b"MZ" + b"\x00" * 1024)
            write_bytes(os.path.join(sub_dir, "nvngx_dlss.dll"), b"MZ")
            write_bytes(os.path.join(steam_apps, "appmanifest_888001.acf"),
                        b'"AppState" { "appid" "888001" "name" "MultiExeGame" "installdir" "MultiExeGame" }')
            ue_ini = os.path.join(steam_apps, "compatdata", "888001", "pfx", "drive_c", "users", "steamuser",
                                  "AppData", "Local", "MultiExeGame", "Saved", "Config", "Windows", "Engine.ini")
            orig_ue = b"[/Script/Engine.RendererSettings]\r\nr.BloomQuality=3\r\n"
            write_bytes(ue_ini, orig_ue)

            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_t")
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[Menu]\r\nOverlayMenu=auto\r\n"
                        b"[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_t")

            async def run_5():
                p = main.Plugin()
                await p._main()
                await p._scan_task
                self.assertFalse(p.settings["experimental"])
                r_exp = await p.set_setting("experimental", True)
                self.assertTrue(r_exp["ok"] and r_exp["state"]["settings"]["experimental"])

                # Install on detected shipping exe, toggle OverlayMenu=false, enable UE DX11 fix
                en = await p.enable_game(888001, "")
                self.assertTrue(en["ok"], en)
                om = await p.set_overlay_menu(888001, False)
                self.assertTrue(om["ok"])
                self.assertIn("OverlayMenu=false", read_text(os.path.join(sub_dir, "OptiScaler.ini")))
                ue = await p.set_ue_dx11_fix(888001, True)
                self.assertTrue(ue["ok"])
                self.assertIn("r.NGX.DLSS.DilateMotionVectors=0", read_text(ue_ini))

                # Path traversal strictly blocked in set_target_exe
                bad_exe = await p.set_target_exe(888001, "../escape.exe", en["launch_options"])
                self.assertFalse(bad_exe["ok"])
                # Switch target exe to Launcher.exe -> migrates files from sub_dir to gdir cleanly
                sw = await p.set_target_exe(888001, "Launcher.exe", en["launch_options"])
                self.assertTrue(sw["ok"], sw)
                self.assertFalse(os.path.exists(os.path.join(sub_dir, "dxgi.dll")))
                self.assertTrue(os.path.isfile(os.path.join(gdir, "dxgi.dll")))
                diag = (await p.diagnose(888001))["report"]
                self.assertEqual(diag["exe_rel"], "Launcher.exe")
                self.assertGreaterEqual(len(diag["exe_candidates"]), 2)

                # Disable game automatically restores Engine.ini byte-for-byte
                dis = await p.disable_game(888001, sw["launch_options"])
                self.assertTrue(dis["ok"] and dis["pending_confirm"])
                self.assertTrue((await p.confirm_disable_game(888001, dis["launch_options"]))["ok"])
                self.assertEqual(read_bytes(ue_ini), orig_ue)
                await p._unload()

            with fake_fsr4_cache(rt):
                asyncio.run(run_5())

        # 4. Frontend bundle contains all 5 enhancement markers
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        for marker in ("experimental", "set_ue_dx11_fix", "set_target_exe", "set_overlay_menu", "OptiScaler 调试菜单"):
            self.assertIn(marker, bundle, f"Missing enhancement marker: {marker}")

    def test_27_v311_audit_fixes(self):
        """Regression suite covering all 7 Codex audit items:
        1) _cleanup_old_zips scoped strictly to current variant (never deletes opposite Full/Lite ZIP).
        2) Unity Bridge missing backup raises InstallError & keeps unity_bridge=True in manifest/state.
        3) UE DX11 surgical Engine.ini revert preserves subsequent user edits & original key values.
        4) Deterministic path-hash Engine.ini backup IDs prevent multi-config mismatch when list order changes.
        5) Engine.ini restore failure keeps ue_dx11_fixes & game registry records intact for retry.
        6) Replaced mutex launch args (e.g. Palworld -dx11 -> -dx12) are restored verbatim on uninstall.
        7) Full -> Lite switch exposes state.native_residual and allows one-click cleanup via disable_game."""
        import dk_update
        import ds4_assets
        import ds4_opti

        # 1. Variant-scoped _cleanup_old_zips never deletes opposite-edition ZIPs
        with tempfile.TemporaryDirectory() as tmp:
            dl = os.path.join(tmp, "Downloads")
            os.makedirs(dl)
            old_full = os.path.join(dl, "DeckScale4-3.1.0-full.zip")
            new_full = os.path.join(dl, "DeckScale4-3.1.1-full.zip")
            kept_lite = os.path.join(dl, "DeckScale4-3.1.0-lite.zip")
            other_zip = os.path.join(dl, "OtherPlugin-1.0.0-full.zip")
            for p in (old_full, new_full, kept_lite, other_zip):
                write_bytes(p, b"PK\x03\x04")
            up_full = dk_update.Updates(
                repo="x7c46/DeckScale4", folder="DeckScale4", asset_prefix="DeckScale4",
                variant="full", plugin_name="DeckScale 4", package_name="deckscale4",
                current="3.1.0", home=tmp, flags=[],
            )
            removed = up_full._cleanup_old_zips("DeckScale4-3.1.1-full.zip")
            self.assertEqual(removed, ["DeckScale4-3.1.0-full.zip"])
            self.assertFalse(os.path.exists(old_full))
            self.assertTrue(os.path.isfile(new_full))
            self.assertTrue(os.path.isfile(kept_lite))  # Lite ZIP untouched by Full cleanup!
            self.assertTrue(os.path.isfile(other_zip))

            # Reverse check: Lite cleanup keeps Full ZIP untouched
            old_lite = os.path.join(dl, "DeckScale4-3.0.9-lite.zip")
            new_lite = os.path.join(dl, "DeckScale4-3.1.1-lite.zip")
            write_bytes(old_lite, b"PK\x03\x04")
            write_bytes(new_lite, b"PK\x03\x04")
            up_lite = dk_update.Updates(
                repo="x7c46/DeckScale4", folder="DeckScale4", asset_prefix="DeckScale4",
                variant="lite", plugin_name="DeckScale 4", package_name="deckscale4",
                current="3.1.0", home=tmp, flags=[],
            )
            rem_l = up_lite._cleanup_old_zips("DeckScale4-3.1.1-lite.zip")
            self.assertEqual(sorted(rem_l), ["DeckScale4-3.0.9-lite.zip", "DeckScale4-3.1.0-lite.zip"])
            self.assertTrue(os.path.isfile(new_full))   # Full ZIP untouched by Lite cleanup!
            self.assertTrue(os.path.isfile(new_lite))

        # 2 & 3 & 4. Surgical UE Engine.ini revert + stable path-hash IDs (multi-config safe)
        with tempfile.TemporaryDirectory() as tmp:
            bk_dir = os.path.join(tmp, "ue_bk")
            ini_a = os.path.join(tmp, "ProjA", "Engine.ini")
            ini_b = os.path.join(tmp, "ProjB", "Engine.ini")
            orig_a = b"[Core.System]\r\nPaths=A\r\n"
            orig_b = b"[/Script/Engine.RendererSettings]\r\nr.NGX.DLSS.DilateMotionVectors=1\r\nr.ShadowQuality=3\r\n"
            write_bytes(ini_a, orig_a)
            write_bytes(ini_b, orig_b)

            # First apply on [ini_b] alone, then re-apply on [ini_a, ini_b] (index of ini_b shifts from 0 -> 1!)
            recs1 = ds4_opti.apply_ue_dx11_fix([ini_b], bk_dir)
            recs2 = ds4_opti.apply_ue_dx11_fix([ini_a, ini_b], bk_dir, existing_records=recs1)
            self.assertEqual(len(recs2), 2)
            # Backup filenames are deterministic path hashes, NOT 0_Engine.ini / 1_Engine.ini
            by_path = {r["path"]: r for r in recs2}
            self.assertNotEqual(os.path.basename(by_path[ini_a]["backup"]), "0_Engine.ini")
            self.assertEqual(recs1[0]["id"], by_path[ini_b]["id"])
            self.assertEqual(recs1[0]["backup"], by_path[ini_b]["backup"])
            self.assertTrue(by_path[ini_b]["had_key"])
            self.assertEqual(by_path[ini_b]["original_line"], "r.NGX.DLSS.DilateMotionVectors=1")

            # Simulate user modifying BOTH Engine.ini files AFTER enabling anti-shimmer!
            with open(ini_a, "a", encoding="utf-8", newline="") as f:
                f.write("r.CustomUserTweak=99\r\n[SystemSettings]\r\nr.MaxFPS=60\r\n")
            with open(ini_b, "a", encoding="utf-8", newline="") as f:
                f.write("r.PostProcessAAQuality=4\r\n")

            # Surgical restore MUST keep every user edit made later while reverting ONLY DilateMotionVectors
            res = ds4_opti.restore_ue_dx11_fix(recs2)
            self.assertEqual(len(res["restored"]), 2)
            self.assertEqual(res["remaining"], [])
            txt_a = read_text(ini_a)
            txt_b = read_text(ini_b)
            self.assertNotIn("r.NGX.DLSS.DilateMotionVectors", txt_a)
            self.assertIn("r.CustomUserTweak=99", txt_a)
            self.assertIn("r.MaxFPS=60", txt_a)
            self.assertIn("r.NGX.DLSS.DilateMotionVectors=1", txt_b)
            self.assertNotIn("r.NGX.DLSS.DilateMotionVectors=0", txt_b)
            self.assertIn("r.ShadowQuality=3", txt_b)
            self.assertIn("r.PostProcessAAQuality=4", txt_b)

            # Legacy record with missing backup MUST fail loudly (never silently skip)
            legacy_ini = os.path.join(tmp, "Legacy", "Engine.ini")
            write_bytes(legacy_ini, b"[/Script/Engine.RendererSettings]\r\nr.NGX.DLSS.DilateMotionVectors=0\r\n")
            leg_res = ds4_opti.restore_ue_dx11_fix([{"path": legacy_ini, "backup": os.path.join(bk_dir, "missing.ini")}])
            self.assertEqual(len(leg_res["restored"]), 0)
            self.assertEqual(len(leg_res["remaining"]), 1)
            self.assertTrue(leg_res["errors"])

        # 5, 6, 7, + Unity Bridge missing-backup state consistency (End-to-end Plugin)
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            pw_dir = os.path.join(steam_apps, "common", "Palworld")
            write_bytes(os.path.join(pw_dir, "Palworld-Win64-Shipping.exe"), b"MZ" + b"\x00" * 64)
            write_bytes(os.path.join(pw_dir, "nvngx_dlss.dll"), b"MZ")
            write_bytes(os.path.join(steam_apps, "appmanifest_1623730.acf"),
                        b'"AppState" { "appid" "1623730" "name" "Palworld" "installdir" "Palworld" }')

            # 64-bit Unity game for missing-backup Unity Bridge test
            import struct
            pe64 = bytearray(512)
            pe64[0:2] = b"MZ"
            pe64[0x3C:0x40] = struct.pack("<I", 0x80)
            pe64[0x80:0x84] = b"PE\0\0"
            pe64[0x84:0x86] = struct.pack("<H", 0x8664)
            vfi = struct.pack("<IIII", 0xFEEF04BD, 0x00010000, (2022 << 16) | 3, 0)
            pe64[300:300 + len(vfi)] = vfi
            u_dir = os.path.join(steam_apps, "common", "UnityTest")
            write_bytes(os.path.join(u_dir, "UnityTest.exe"), bytes(pe64))
            write_bytes(os.path.join(u_dir, "UnityPlayer.dll"), bytes(pe64))
            write_bytes(os.path.join(steam_apps, "appmanifest_999111.acf"),
                        b'"AppState" { "appid" "999111" "name" "UnityTest" "installdir" "UnityTest" }')

            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_t")
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_t")
            ub_root = os.path.join(rt, "unity_bridge")
            write_bytes(os.path.join(ub_root, "UnityUpscalerBridge.asi"), b"MZ_UB")
            write_bytes(os.path.join(ub_root, "UnityUpscalerBridge.ini"), b"[Plugin.UnityUpscalerBridge]\r\nForceTaa=false\r\n")
            write_bytes(os.path.join(ub_root, "latest.txt"), b"v0.5.2")

            pw_ini = os.path.join(steam_apps, "compatdata", "1623730", "pfx", "drive_c", "users", "steamuser",
                                  "AppData", "Local", "Pal", "Saved", "Config", "Windows", "Engine.ini")
            write_bytes(pw_ini, b"[/Script/Engine.RendererSettings]\r\nr.BloomQuality=2\r\n")

            async def run_audit():
                p = main.Plugin()
                await p._main()
                await p._scan_task

                # 6. Palworld: user originally had Mako + -dx11 -> enable switches to -dx12 -> disable restores -dx11!
                orig_pw = 'mako-run %command% -dx11'
                en = await p.enable_game(1623730, orig_pw)
                self.assertTrue(en["ok"], en)
                self.assertEqual(en["launch_options"], 'WINEDLLOVERRIDES=dxgi=n,b mako-run %command% -dx12')
                self.assertEqual(p.registry["1623730"]["replaced_args"], ["-dx11"])

                # 5. Engine.ini restore failure (missing legacy backup) blocks BOTH set_ue_dx11_fix(False) AND disable_game()
                p.ue_dx11_fixes["1623730"] = [{"path": pw_ini, "backup": os.path.join(tmp, "gone_bk.ini")}]
                bad_off = await p.set_ue_dx11_fix(1623730, False)
                self.assertFalse(bad_off["ok"])
                self.assertIn("1623730", p.ue_dx11_fixes)  # record preserved!
                bad_dis = await p.disable_game(1623730, en["launch_options"])
                self.assertFalse(bad_dis["ok"])
                self.assertIn("1623730", p.registry)       # game NOT falsely removed!
                self.assertIn("1623730", p.ue_dx11_fixes)  # fix record still preserved!

                # Once valid surgical record is restored, staged uninstall succeeds AND restores user's original -dx11!
                p.ue_dx11_fixes["1623730"] = ds4_opti.apply_ue_dx11_fix([pw_ini], os.path.join(rt, "ue_backups", "1623730"))
                dis = await p.disable_game(1623730, en["launch_options"])
                self.assertTrue(dis["ok"] and dis["pending_confirm"], dis)
                self.assertEqual(dis["launch_options"], orig_pw)
                self.assertIn("1623730", p.registry)
                self.assertTrue((await p.confirm_disable_game(1623730, dis["launch_options"]))["ok"])
                self.assertNotIn("1623730", p.registry)
                self.assertNotIn("1623730", p.ue_dx11_fixes)

                # 2. Unity Bridge missing backup -> set_unity_bridge(False) MUST fail & keep unity_bridge=True in state!
                user_ub_ini = os.path.join(u_dir, ds4_opti.UNITY_BRIDGE_INI_REL)
                write_bytes(user_ub_ini, b"[Plugin.UnityUpscalerBridge]\r\nUserCustom=1\r\nForceTaa=false\r\n")
                en_u = await p.enable_game(999111, "")
                self.assertTrue(en_u["ok"], en_u)
                on_ub = await p.set_unity_bridge(999111, True)
                self.assertTrue(on_ub["ok"], on_ub)
                # Delete the backup of UnityUpscalerBridge.ini to simulate backup loss
                os.remove(os.path.join(u_dir, ds4_opti.META, "backup", ds4_opti.UNITY_BRIDGE_INI_REL))
                off_ub = await p.set_unity_bridge(999111, False)
                self.assertFalse(off_ub["ok"])
                self.assertTrue(os.path.isfile(user_ub_ini))  # live user file NOT deleted!
                self.assertTrue(p.registry["999111"]["unity_bridge"])  # stays True!
                u_view = next(g for g in off_ub["state"]["games"] if g["appid"] == 999111)
                self.assertTrue(u_view["unity_bridge"])

                # 7. Full -> Lite native Vulkan leftover detection & cleanup
                fake_so = os.path.join(tmp, "leftover_vk.so")
                write_bytes(fake_so, b"\x7fELF_LEFTOVER")
                p.registry["555999"] = {
                    "mode": "native_vk", "native_profile": "savagewind", "native_deploy": "env",
                    "native_env_var": "SAVAGEWIND_FSR4_LIB", "exe_dir": tmp, "exe_name": "Savage_Wind.AppImage",
                    "proxy": "SAVAGEWIND_FSR4_LIB", "target_so": fake_so,
                    "env_keys": ["SAVAGEWIND_FSR4_LIB", "FSR4UP_LOG"], "log_path": os.path.join(tmp, "fsr4.log"),
                    "launch_original": "", "launch_applied": f"SAVAGEWIND_FSR4_LIB={fake_so} %command%",
                }
                orig_so_path = main.NATIVE_VK_SO
                try:
                    main.NATIVE_VK_SO = os.path.join(tmp, "nonexistent_lite.so")
                    st_lite = (await p.get_state())["state"]
                    self.assertFalse(st_lite["native_vk_ready"])
                    self.assertEqual([x["appid"] for x in st_lite["native_residual"]], [555999])
                    clean_nat = await p.disable_game(555999, f"SAVAGEWIND_FSR4_LIB={fake_so} %command%")
                    self.assertTrue(clean_nat["ok"] and clean_nat["pending_confirm"], clean_nat)
                    # Record remains visible in native_residual until confirm_disable_game verifies Steam readback
                    self.assertEqual([x["appid"] for x in clean_nat["state"]["native_residual"]], [555999])
                    fin_nat = await p.confirm_disable_game(555999, clean_nat["launch_options"])
                    self.assertTrue(fin_nat["ok"], fin_nat)
                    self.assertEqual(fin_nat["state"]["native_residual"], [])
                finally:
                    main.NATIVE_VK_SO = orig_so_path

                await p._unload()

            with fake_fsr4_cache(rt):
                asyncio.run(run_audit())

        # Frontend bundle includes Full -> Lite native residual cleanup banner & switching guidance
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        for marker in ("native_residual", "清理原生组件残留", "Full / Lite 版本切换提醒"):
            self.assertIn(marker, bundle, f"Missing audit-fix frontend marker: {marker}")

    def test_28_v311_hardening_regression(self):
        """Comprehensive regression suite for the 5 v3.1.1 pre-release hardening fixes:
        1) Semantic integer-tuple version comparison in _cleanup_old_zips (never deletes equal/higher/multi-digit/other-variant).
        2) Transactional Engine.ini pre-write persistence, mid-way rollback, rollback-failure preservation, crash journal recovery,
           legacy numeric-index backup compatibility, and rescan preservation.
        3) Two-phase staged uninstall across single-game, uninstall-all & Full->Lite cleanup with Steam save/readback failure,
           plugin restart persistence, idempotent retry, drop_in user .so preservation, and missing .so backup refusal.
        4) Transactional Unity Bridge pre-flight validation, mid-way rollback, rollback-failure persistence, and OptiPatcher
           LoadAsiPlugins=true coexistence.
        5) Third-party NOTICE & bundled REFramework nightly-01482 SHA-256/size consistency."""
        import hashlib
        import struct
        from unittest import mock
        import dk_update
        import ds4_assets
        import ds4_native_vk
        import ds4_opti

        # ---- 1. Semantic version-aware _cleanup_old_zips ----
        with tempfile.TemporaryDirectory() as tmp:
            dl = os.path.join(tmp, "Downloads")
            os.makedirs(dl)
            files = [
                "DeckScale4-3.1.0-full.zip",            # lower -> DELETE
                "DeckScale4-3.0.9-full.zip",            # lower -> DELETE
                "FSR4Lite-On-SteamOS-3.0.4-full.zip",   # legacy lower same variant -> DELETE
                "DeckScale4-3.1.1-full.zip",            # equal -> KEEP
                "DeckScale4-3.1.2-full.zip",            # higher -> KEEP
                "DeckScale4-3.10.0-full.zip",           # multi-digit higher (10 > 1!) -> KEEP
                "FSR4Lite-On-SteamOS-3.1.2-full.zip",   # legacy higher -> KEEP
                "DeckScale4-3.0.0-lite.zip",            # opposite variant -> KEEP
                "DeckScale4-3.01.0-full.zip",           # unparseable leading zero -> KEEP
                "DeckScale4-3.1.0-beta-full.zip",       # unparseable prerelease -> KEEP
                "notes-3.0.0.zip",                      # unrelated -> KEEP
            ]
            for fn in files:
                write_bytes(os.path.join(dl, fn), b"PK\x03\x04")
            # Directory masquerading as a zip file must be skipped safely
            os.makedirs(os.path.join(dl, "DeckScale4-2.0.0-full.zip"))

            up = dk_update.Updates(
                repo="x7c46/DeckScale4", folder="DeckScale4", asset_prefix="DeckScale4",
                variant="full", plugin_name="DeckScale 4", package_name="deckscale4",
                current="3.1.0", home=tmp, flags=[],
            )
            removed = set(up._cleanup_old_zips("DeckScale4-3.1.1-full.zip", "3.1.1"))
            self.assertEqual(removed, {
                "DeckScale4-3.1.0-full.zip",
                "DeckScale4-3.0.9-full.zip",
                "FSR4Lite-On-SteamOS-3.0.4-full.zip",
            })
            for must_keep in (
                "DeckScale4-3.1.1-full.zip",
                "DeckScale4-3.1.2-full.zip",
                "DeckScale4-3.10.0-full.zip",
                "FSR4Lite-On-SteamOS-3.1.2-full.zip",
                "DeckScale4-3.0.0-lite.zip",
                "DeckScale4-3.01.0-full.zip",
                "DeckScale4-3.1.0-beta-full.zip",
                "notes-3.0.0.zip",
                "DeckScale4-2.0.0-full.zip",
            ):
                self.assertTrue(os.path.exists(os.path.join(dl, must_keep)), f"Must keep {must_keep}")

        # ---- 2. Transactional Engine.ini: pre-write persistence, mid-way rollback, rollback-failure & crash recovery ----
        with tempfile.TemporaryDirectory() as tmp:
            bk_dir = os.path.join(tmp, "ue_bk")
            ini1 = os.path.join(tmp, "P1", "Engine.ini")
            ini2 = os.path.join(tmp, "P2", "Engine.ini")
            orig1 = b"[Core.System]\r\nPaths=1\r\n"
            orig2 = b"[/Script/Engine.RendererSettings]\r\nr.NGX.DLSS.DilateMotionVectors=1\r\n"
            write_bytes(ini1, orig1)
            write_bytes(ini2, orig2)

            # 2a. Failure on file #2 triggers automatic rollback of file #1; persisted snapshots captured BEFORE file #1 edit
            persisted_calls = []
            real_set_ini = ds4_opti.set_ini

            def fail_on_second(path, vals):
                if path == ini2:
                    raise OSError(28, "No space left on device")
                return real_set_ini(path, vals)

            with mock.patch("ds4_opti.set_ini", side_effect=fail_on_second):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.apply_ue_dx11_fix([ini1, ini2], bk_dir, persist_cb=lambda r: persisted_calls.append(list(r)))
            self.assertGreaterEqual(len(persisted_calls), 2)
            self.assertEqual(len(persisted_calls[0]), 2)   # ALL 2 records persisted BEFORE modifying file #1!
            self.assertEqual(persisted_calls[-1], [])       # Clean rollback emptied records!
            self.assertEqual(read_bytes(ini1), orig1)       # File #1 rolled back byte-for-byte!
            self.assertEqual(read_bytes(ini2), orig2)

            # 2b. Failure on file #2 AND rollback failure on file #1 -> preserves file #1 record & backup for retry!
            persisted_calls2 = []
            with mock.patch("ds4_opti.set_ini", side_effect=fail_on_second), \
                 mock.patch("ds4_opti._revert_ini_key", side_effect=OSError(13, "Permission denied")):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.apply_ue_dx11_fix([ini1, ini2], bk_dir, persist_cb=lambda r: persisted_calls2.append(list(r)))
            self.assertEqual(len(persisted_calls2[-1]), 1)
            self.assertEqual(persisted_calls2[-1][0]["path"], ini1)
            self.assertTrue(os.path.isfile(persisted_calls2[-1][0]["backup"]))
            self.assertTrue(os.path.isfile(os.path.join(bk_dir, "records.json")))
            # Retry restore after permissions recover -> restores file #1 cleanly!
            rb_retry = ds4_opti.restore_ue_dx11_fix(persisted_calls2[-1])
            self.assertEqual(len(rb_retry["restored"]), 1)
            self.assertEqual(rb_retry["remaining"], [])
            self.assertEqual(read_bytes(ini1), orig1)

            # 2c. Legacy numeric-index backup (0_Engine.ini) without had_key still restores surgically & preserves later edits
            leg_ini = os.path.join(tmp, "Leg", "Engine.ini")
            leg_bk = os.path.join(bk_dir, "0_Engine.ini")
            write_bytes(leg_bk, b"[/Script/Engine.RendererSettings]\r\nr.BloomQuality=5\r\n")
            write_bytes(leg_ini, b"[/Script/Engine.RendererSettings]\r\nr.BloomQuality=5\r\nr.NGX.DLSS.DilateMotionVectors=0\r\nr.UserLaterEdit=7\r\n")
            leg_out = ds4_opti.restore_ue_dx11_fix([{"path": leg_ini, "backup": leg_bk}])
            self.assertEqual(len(leg_out["restored"]), 1)
            self.assertEqual(leg_out["remaining"], [])
            leg_txt = read_text(leg_ini)
            self.assertNotIn("DilateMotionVectors", leg_txt)
            self.assertIn("r.BloomQuality=5", leg_txt)
            self.assertIn("r.UserLaterEdit=7", leg_txt)

        # ---- 3. Native Vulkan drop_in backup loss, user-replaced .so protection, and 2-phase restart-safe uninstall ----
        with tempfile.TemporaryDirectory() as tmp:
            # 3a. drop_in: missing original .so backup refuses uninstall & keeps live file
            gdir = os.path.join(tmp, "longshot")
            data = os.path.join(tmp, "data")
            src_so = os.path.join(tmp, "our_fsr4.so")
            write_bytes(src_so, b"\x7fELF_OUR_FSR4")
            write_bytes(os.path.join(gdir, "longshot"), b"\x7fELF_BIN")
            write_bytes(os.path.join(gdir, "longshot_vk.so"), b"\x7fELF_VK")
            write_bytes(os.path.join(gdir, ds4_native_vk.SO_NAME), b"\x7fELF_ORIG_USER_SO")
            game_ls = {"appid": 600001, "name": "Longshot", "exe_dir": gdir, "exe_name": "longshot",
                       "native_profile": "longshot", "native_deploy": "drop_in", "native_env_var": ""}
            entry_ls, opts_ls = ds4_native_vk.install(game_ls, src_so, data, "")
            self.assertTrue(os.path.isfile(entry_ls["backup_so"]))
            # Delete backup -> uninstall MUST refuse and keep target_so intact
            saved_bk_bytes = read_bytes(entry_ls["backup_so"])
            os.remove(entry_ls["backup_so"])
            with self.assertRaises(ds4_native_vk.NativeInstallError):
                ds4_native_vk.uninstall(entry_ls, opts_ls)
            self.assertEqual(read_bytes(entry_ls["target_so"]), b"\x7fELF_OUR_FSR4")
            # Put backup back -> uninstall atomically restores original user .so
            write_bytes(entry_ls["backup_so"], saved_bk_bytes)
            restored_ls = ds4_native_vk.uninstall(entry_ls, opts_ls)
            self.assertEqual(restored_ls, "")
            self.assertEqual(read_bytes(entry_ls["target_so"]), b"\x7fELF_ORIG_USER_SO")

            # 3b. User manually replaces drop_in .so -> uninstall MUST NOT delete user's custom .so
            entry_ls2, opts_ls2 = ds4_native_vk.install(game_ls, src_so, data, "")
            write_bytes(entry_ls2["target_so"], b"\x7fELF_USER_CUSTOM_REPLACEMENT")
            ds4_native_vk.uninstall(entry_ls2, opts_ls2)
            self.assertEqual(read_bytes(entry_ls2["target_so"]), b"\x7fELF_USER_CUSTOM_REPLACEMENT")

        # 3c. End-to-end 2-phase staged uninstall across plugin reload (Steam save failure / readback mismatch + UE crash journal)
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            gdir = os.path.join(steam_apps, "common", "CrashGame")
            write_bytes(os.path.join(gdir, "CrashGame.exe"), b"MZ" + b"\x00" * 64)
            write_bytes(os.path.join(gdir, "nvngx_dlss.dll"), b"MZ")
            write_bytes(os.path.join(steam_apps, "appmanifest_777222.acf"),
                        b'"AppState" { "appid" "777222" "name" "CrashGame" "installdir" "CrashGame" }')
            ue_ini = os.path.join(steam_apps, "compatdata", "777222", "pfx", "drive_c", "users", "steamuser",
                                  "AppData", "Local", "CrashGame", "Saved", "Config", "Windows", "Engine.ini")
            write_bytes(ue_ini, b"[Core.System]\r\nPaths=X\r\n")

            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_t")
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_t")

            # Seed an orphaned UE journal (simulating crash before ue_dx11.json was saved)
            j_recs = ds4_opti.apply_ue_dx11_fix([ue_ini], os.path.join(rt, "ue_backups", "777222"))
            self.assertEqual(len(j_recs), 1)
            self.assertTrue(os.path.isfile(os.path.join(rt, "ue_backups", "777222", "records.json")))

            async def run_2pc():
                p1 = main.Plugin()
                await p1._main()
                await p1._scan_task
                # Crash-recovery journal automatically restored into p1.ue_dx11_fixes!
                self.assertIn("777222", p1.ue_dx11_fixes)
                # Rescan must NOT discard un-restored ue_dx11_fixes
                await p1.scan_games()
                self.assertIn("777222", p1.ue_dx11_fixes)

                # Seed a Lite-mode native Vulkan residual entry
                nat_so = os.path.join(tmp, "nat_shared.so")
                write_bytes(nat_so, b"\x7fELF_SHARED")
                p1.registry["888999"] = {
                    "mode": "native_vk", "native_profile": "savagewind", "native_deploy": "env",
                    "native_env_var": "SAVAGEWIND_FSR4_LIB", "exe_dir": tmp, "exe_name": "Savage_Wind.AppImage",
                    "proxy": "SAVAGEWIND_FSR4_LIB", "target_so": nat_so, "so_sha256": "abc",
                    "env_keys": ["SAVAGEWIND_FSR4_LIB", "FSR4UP_LOG"], "log_path": os.path.join(tmp, "n.log"),
                    "launch_original": "ENABLE_LSFG=1 ~/lsfg %command%",
                    "launch_applied": f"ENABLE_LSFG=1 SAVAGEWIND_FSR4_LIB={nat_so} ~/lsfg %command%",
                }
                p1._save_registry()

                # Phase 1 prepare: Steam save fails -> confirm_disable_game with mismatched readback MUST refuse!
                d1 = await p1.disable_game(888999, f"ENABLE_LSFG=1 SAVAGEWIND_FSR4_LIB={nat_so} ~/lsfg %command%")
                self.assertTrue(d1["ok"] and d1["pending_confirm"])
                self.assertEqual(d1["launch_options"], "ENABLE_LSFG=1 ~/lsfg %command%")
                bad_fin = await p1.confirm_disable_game(888999, f"ENABLE_LSFG=1 SAVAGEWIND_FSR4_LIB={nat_so} ~/lsfg %command%")
                self.assertFalse(bad_fin["ok"])
                self.assertIn("888999", p1.registry)
                self.assertTrue(p1.registry["888999"]["pending_uninstall"])
                await p1._unload()

                # Simulate plugin / Steam restart -> brand-new Plugin instance STILL sees pending cleanup & retries idempotently!
                orig_so_path = main.NATIVE_VK_SO
                try:
                    main.NATIVE_VK_SO = os.path.join(tmp, "absent_in_lite.so")
                    p2 = main.Plugin()
                    await p2._main()
                    await p2._scan_task
                    st2 = (await p2.get_state())["state"]
                    self.assertEqual([x["appid"] for x in st2["native_residual"]], [888999])
                    self.assertTrue(st2["native_residual"][0]["pending_uninstall"])
                    # Retry Phase 1 (idempotent!) then confirm exact readback -> finally removes record!
                    d2 = await p2.disable_game(888999, f"ENABLE_LSFG=1 SAVAGEWIND_FSR4_LIB={nat_so} ~/lsfg %command%")
                    self.assertTrue(d2["ok"] and d2["pending_confirm"])
                    ok_fin = await p2.confirm_disable_game(888999, d2["launch_options"])
                    self.assertTrue(ok_fin["ok"])
                    self.assertNotIn("888999", p2.registry)
                    self.assertEqual(ok_fin["state"]["native_residual"], [])
                    # Also verify idempotent retry when Steam ALREADY saved options before restart:
                    # re-seed a pending entry whose current options already match target -> finalizes immediately!
                    p2.registry["888998"] = {
                        "mode": "native_vk", "native_profile": "savagewind", "native_deploy": "env",
                        "native_env_var": "SAVAGEWIND_FSR4_LIB", "exe_dir": tmp, "exe_name": "Savage_Wind.AppImage",
                        "proxy": "SAVAGEWIND_FSR4_LIB", "target_so": nat_so, "so_sha256": "abc",
                        "env_keys": ["SAVAGEWIND_FSR4_LIB"], "log_path": "",
                        "launch_original": "", "launch_applied": f"SAVAGEWIND_FSR4_LIB={nat_so} %command%",
                        "files_cleaned": True, "pending_uninstall": True, "pending_launch_options": "",
                    }
                    d3 = await p2.disable_game(888998, "")
                    self.assertTrue(d3["ok"] and not d3["pending_confirm"])
                    self.assertNotIn("888998", p2.registry)
                    await p2._unload()
                finally:
                    main.NATIVE_VK_SO = orig_so_path

            with fake_fsr4_cache(rt):
                asyncio.run(run_2pc())

        # ---- 4. Transactional Unity Bridge: pre-flight all-or-nothing, mid-way rollback & OptiPatcher coexistence ----
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            ub_asi = os.path.join(tmp, "UnityUpscalerBridge.asi")
            ub_ini = os.path.join(tmp, "UnityUpscalerBridge.ini")
            op_asi = os.path.join(tmp, "OptiPatcher.asi")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(ub_asi, b"MZ_UB_NEW")
            write_bytes(ub_ini, b"[Plugin.UnityUpscalerBridge]\r\nForceTaa=false\r\n")
            write_bytes(op_asi, b"MZ_OP_V45")

            settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                        "height": 800, "sharpness": None}
            g_ub = os.path.join(tmp, "ub_tx")
            write_bytes(os.path.join(g_ub, "Game.exe"), b"MZ")
            ds4_opti.install(g_ub, "Game.exe", pkg, [f1], settings, upscalers=[])
            ds4_opti.add_optipatcher(g_ub, op_asi, "v0.45")
            user_ini_path = os.path.join(g_ub, ds4_opti.UNITY_BRIDGE_INI_REL)
            orig_user_ini = b"[Plugin.UnityUpscalerBridge]\r\nKeepMe=123\r\nForceTaa=false\r\n"
            write_bytes(user_ini_path, orig_user_ini)
            ds4_opti.add_unity_bridge(g_ub, ub_asi, ub_ini, "v0.5.2", force_taa=True)

            # 4a. Missing .ini backup -> pre-flight MUST abort BEFORE deleting UnityUpscalerBridge.asi!
            bk_ini = os.path.join(g_ub, ds4_opti.META, "backup", ds4_opti.UNITY_BRIDGE_INI_REL)
            saved_bk = read_bytes(bk_ini)
            os.remove(bk_ini)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.remove_unity_bridge(g_ub)
            # BOTH .asi AND .ini MUST remain completely untouched!
            self.assertTrue(os.path.isfile(os.path.join(g_ub, ds4_opti.UNITY_BRIDGE_REL)))
            self.assertTrue(os.path.isfile(user_ini_path))
            self.assertTrue(ds4_opti.load_manifest(g_ub).get("unity_bridge"))

            # 4b. Mid-way failure on second file (.ini restore) -> rolls back deleted .asi!
            write_bytes(bk_ini, saved_bk)
            real_copy = ds4_opti._copy_atomic

            def fail_ini_restore(src, dst):
                if os.path.normpath(dst) == os.path.normpath(user_ini_path):
                    raise OSError(13, "Simulated mid-way write failure")
                return real_copy(src, dst)

            with mock.patch("ds4_opti._copy_atomic", side_effect=fail_ini_restore):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.remove_unity_bridge(g_ub)
            # .asi was rolled back and still exists, original backup still exists, unity_bridge still active!
            self.assertTrue(os.path.isfile(os.path.join(g_ub, ds4_opti.UNITY_BRIDGE_REL)))
            self.assertTrue(os.path.isfile(bk_ini))
            self.assertTrue(ds4_opti.load_manifest(g_ub).get("unity_bridge"))

            # 4c. Clean remove while coexisting with OptiPatcher -> restores user INI, removes .asi, KEEPS LoadAsiPlugins=true!
            self.assertTrue(ds4_opti.remove_unity_bridge(g_ub))
            self.assertFalse(os.path.exists(os.path.join(g_ub, ds4_opti.UNITY_BRIDGE_REL)))
            self.assertEqual(read_bytes(user_ini_path), orig_user_ini)
            self.assertIsNone(ds4_opti.load_manifest(g_ub).get("unity_bridge"))
            self.assertIn("LoadAsiPlugins=true", read_text(os.path.join(g_ub, "OptiScaler.ini")))

        # ---- 5. Third-party NOTICE & bundled REFramework nightly-01482 exact digest & size consistency ----
        repo_root = os.path.abspath(os.path.join(BUILD_DIR, ".."))
        rf_zip = os.path.join(BUILD_DIR, "assets", "REFramework.zip")
        self.assertTrue(os.path.isfile(rf_zip))
        self.assertEqual(os.path.getsize(rf_zip), 13190968)
        self.assertEqual(hashlib.sha256(read_bytes(rf_zip)).hexdigest(),
                         "bfdfc92e675bad0f8abae0e3d5491e86b08aa0a05368a95353d852c67b8fb757")
        for npath in (os.path.join(repo_root, "NOTICE"), os.path.join(BUILD_DIR, "NOTICE")):
            ntxt = read_text(npath)
            self.assertIn("nightly-01482-f9bd6498fe44658329ed1486b26f7941a872520a", ntxt)
            self.assertIn("bfdfc92e675bad0f8abae0e3d5491e86b08aa0a05368a95353d852c67b8fb757", ntxt)
            self.assertNotIn("nightly-01481", ntxt)
            self.assertNotIn("1749cc2d172c4a8eb596b15c9f8d45f591eb6a1ae0c4c5feb4a521b2a40aa312", ntxt)
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        for marker in ("confirm_disable_game", "pending_cleanups", "重试完成启动项清理", "mismatch"):
            self.assertIn(marker, bundle, f"Missing hardening frontend marker: {marker}")

    def test_29_v311_fault_injection_fixes(self):
        """Fault-injection regression suite directly reproducing all 4 Codex chaos-test findings:
        1) Mid-way uninstall failure on backup #2 followed by retry MUST NOT delete already-restored backup #1.
        2) Mid-way disk write failure during install() MUST preserve & atomically restore pre-existing OptiScaler.ini
           (no truncated file left behind, no premature backup deletion).
        3) Unity Bridge final commit failure (manifest.json save OSError) MUST keep original backups intact and roll back
           file mutations so subsequent remove_unity_bridge() and full uninstall() still succeed cleanly.
        4) Legacy v1.x cleanup, crash auto-disable (_quick_exit), and proxy auto-retry all enforce checked launch-option
           readback confirmation & persist retryable pending state on save failure."""
        import time
        from unittest import mock
        import dk_fs
        import ds4_assets
        import ds4_legacy
        import ds4_opti

        settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                    "height": 800, "sharpness": None}

        # ---- 1. Uninstall failure on backup #2 -> retry MUST keep backup #1 intact & restore backup #2 ----
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            ub_asi = os.path.join(tmp, "UnityUpscalerBridge.asi")
            ub_ini = os.path.join(tmp, "UnityUpscalerBridge.ini")
            game = os.path.join(tmp, "uninstall_retry_game")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(ub_asi, b"MZ_UB_PLUGIN")
            write_bytes(ub_ini, b"[Plugin.UnityUpscalerBridge]\r\nForceTaa=false\r\n")
            write_bytes(os.path.join(game, "Game.exe"), b"MZ")

            # Pre-existing user UnityUpscalerBridge.asi & UnityUpscalerBridge.ini
            orig_asi_path = os.path.join(game, ds4_opti.UNITY_BRIDGE_REL)
            orig_ini_path = os.path.join(game, ds4_opti.UNITY_BRIDGE_INI_REL)
            orig_asi_bytes = b"USER_ORIGINAL_ASI_CONTENT"
            orig_ini_bytes = b"[Plugin.UnityUpscalerBridge]\r\nUserOrig=true\r\n"
            write_bytes(orig_asi_path, orig_asi_bytes)
            write_bytes(orig_ini_path, orig_ini_bytes)

            ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[])
            ds4_opti.add_unity_bridge(game, ub_asi, ub_ini, "v0.5.2", force_taa=True)

            # Fail restoring backup #2 (UnityUpscalerBridge.ini) on first uninstall attempt
            real_copy_atomic = ds4_opti._copy_atomic

            def fail_on_second_backup(src, dst):
                if os.path.normpath(dst) == os.path.normpath(orig_ini_path):
                    raise OSError(13, "Simulated failure restoring 2nd backup")
                return real_copy_atomic(src, dst)

            with mock.patch("ds4_opti._copy_atomic", side_effect=fail_on_second_backup):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.uninstall(game)

            # After 1st failed attempt: #1 (.asi) is restored AND removed from BOTH backups & created!
            self.assertEqual(read_bytes(orig_asi_path), orig_asi_bytes)
            mf_mid = ds4_opti.load_manifest(game)
            self.assertNotIn(ds4_opti.UNITY_BRIDGE_REL, mf_mid["backups"])
            self.assertNotIn(ds4_opti.UNITY_BRIDGE_REL, mf_mid["created"])
            self.assertIn(ds4_opti.UNITY_BRIDGE_INI_REL, mf_mid["backups"])

            # 2nd retry uninstall MUST preserve already-restored #1 (.asi) AND cleanly restore #2 (.ini)!
            ds4_opti.uninstall(game)
            self.assertTrue(os.path.isfile(orig_asi_path))
            self.assertEqual(read_bytes(orig_asi_path), orig_asi_bytes)
            self.assertTrue(os.path.isfile(orig_ini_path))
            self.assertEqual(read_bytes(orig_ini_path), orig_ini_bytes)
            self.assertFalse(os.path.exists(os.path.join(game, "dxgi.dll")))
            self.assertFalse(os.path.exists(os.path.join(game, ds4_opti.META)))

        # ---- 2. Mid-way disk write failure during install() MUST preserve & restore original OptiScaler.ini ----
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            game = os.path.join(tmp, "install_diskfull_game")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"), b"[Upscalers]\r\nDx12Upscaler=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(os.path.join(game, "Game.exe"), b"MZ")

            orig_ini_path = os.path.join(game, "OptiScaler.ini")
            orig_ini_bytes = b"[Custom]\r\nOriginalUserSetting=keep_me\r\n"
            write_bytes(orig_ini_path, orig_ini_bytes)

            real_copy_atomic = ds4_opti._copy_atomic

            def fail_writing_opti_ini(src, dst):
                # Allow backup copy into .deckscale4/backup/, fail when replacing live OptiScaler.ini!
                if os.path.normpath(dst) == os.path.normpath(orig_ini_path):
                    raise OSError(28, "No space left on device")
                return real_copy_atomic(src, dst)

            with mock.patch("ds4_opti._copy_atomic", side_effect=fail_writing_opti_ini):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[])

            # Original OptiScaler.ini MUST be byte-for-byte intact, no partial/tmp/dxgi leftover!
            self.assertTrue(os.path.isfile(orig_ini_path))
            self.assertEqual(read_bytes(orig_ini_path), orig_ini_bytes)
            self.assertFalse(os.path.exists(orig_ini_path + ".ds4-tmp"))
            self.assertFalse(os.path.exists(os.path.join(game, "dxgi.dll")))
            self.assertFalse(os.path.exists(os.path.join(game, ds4_opti.META)))

        # ---- 3. Unity Bridge final manifest.json save failure MUST keep backups intact for retry & full uninstall ----
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            ub_asi = os.path.join(tmp, "UnityUpscalerBridge.asi")
            ub_ini = os.path.join(tmp, "UnityUpscalerBridge.ini")
            game = os.path.join(tmp, "ub_commit_fail")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(ub_asi, b"MZ_UB_ASI")
            write_bytes(ub_ini, b"[Plugin.UnityUpscalerBridge]\r\nForceTaa=false\r\n")
            write_bytes(os.path.join(game, "Game.exe"), b"MZ")

            user_ini_path = os.path.join(game, ds4_opti.UNITY_BRIDGE_INI_REL)
            orig_user_ini = b"[Plugin.UnityUpscalerBridge]\r\nKeepOriginal=999\r\nForceTaa=false\r\n"
            write_bytes(user_ini_path, orig_user_ini)
            ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[])
            ds4_opti.add_unity_bridge(game, ub_asi, ub_ini, "v0.5.2", force_taa=True)

            # Simulate disk full specifically when Phase 3 calls _save(meta, new_manifest)
            with mock.patch("ds4_opti._save", side_effect=OSError(28, "No space left on device")):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.remove_unity_bridge(game)

            # Backup MUST still exist, live files rolled back cleanly, and LoadAsiPlugins restored to true!
            bk_ini = os.path.join(game, ds4_opti.META, "backup", ds4_opti.UNITY_BRIDGE_INI_REL)
            self.assertTrue(os.path.isfile(bk_ini))
            self.assertTrue(os.path.isfile(os.path.join(game, ds4_opti.UNITY_BRIDGE_REL)))
            self.assertIn("LoadAsiPlugins=true", read_text(os.path.join(game, "OptiScaler.ini")))
            self.assertTrue(ds4_opti.load_manifest(game).get("unity_bridge"))

            # Subsequent retry of remove_unity_bridge() AND full uninstall() BOTH succeed cleanly!
            self.assertTrue(ds4_opti.remove_unity_bridge(game))
            self.assertEqual(read_bytes(user_ini_path), orig_user_ini)
            ds4_opti.uninstall(game)
            self.assertEqual(read_bytes(user_ini_path), orig_user_ini)
            self.assertFalse(os.path.exists(os.path.join(game, ds4_opti.META)))

        # ---- 4. Checked launch-option save/readback across Legacy cleanup, Crash Auto-Disable, & Proxy Auto-Retry ----
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            gdir = os.path.join(steam_apps, "common", "RetryGame")
            write_bytes(os.path.join(gdir, "RetryGame.exe"), b"MZ" + b"\x00" * 64)
            write_bytes(os.path.join(gdir, "nvngx_dlss.dll"), b"MZ")
            write_bytes(os.path.join(steam_apps, "appmanifest_666111.acf"),
                        b'"AppState" { "appid" "666111" "name" "RetryGame" "installdir" "RetryGame" }')

            # Seed legacy v1.x manifest
            leg_dir = os.path.join(tmp, "legacy_g")
            leg_file = os.path.join(leg_dir, "amdxc64.dll")
            write_bytes(leg_file, b"LEGACY_SHIM")
            leg_sha = dk_fs.sha256_file(leg_file)
            dk_fs.write_json(os.path.join(fake_decky.DECKY_PLUGIN_SETTINGS_DIR, "manifest.json"), {
                "555111": {
                    "target_dir": leg_dir,
                    "files": {"amdxc64.dll": leg_sha},
                    "backups": [],
                    "launch_original": "",
                    "launch_applied": "WINEDLLOVERRIDES=amdxc64=n,b %command%",
                }
            })

            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_t")
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_t")

            async def run_checked_opts():
                p = main.Plugin()
                await p._main()
                await p._scan_task

                # 4a. Legacy 1.x staged cleanup: stays in state.legacy until confirm_cleanup_legacy verifies readback!
                self.assertIn(555111, p.legacy)
                cl1 = await p.cleanup_legacy(555111, "WINEDLLOVERRIDES=amdxc64=n,b %command%")
                self.assertTrue(cl1["ok"] and cl1["pending_confirm"])
                self.assertEqual(cl1["launch_options"], "")
                self.assertIn(555111, cl1["state"]["legacy"])  # still present until confirmed!
                # Mismatched readback refused
                bad_cl = await p.confirm_cleanup_legacy(555111, "WINEDLLOVERRIDES=amdxc64=n,b %command%")
                self.assertFalse(bad_cl["ok"])
                self.assertIn(555111, p.legacy)
                # Exact readback finalizes cleanup
                ok_cl = await p.confirm_cleanup_legacy(555111, "")
                self.assertTrue(ok_cl["ok"])
                self.assertNotIn(555111, ok_cl["state"]["legacy"])

                # 4b. Proxy auto-retry sets pending_launch_sync & surfaces in pending_cleanups until confirm_launch_options!
                en = await p.enable_game(666111, "")
                self.assertTrue(en["ok"])
                p.registry["666111"]["installed_at"] = 1.0
                await p.session_started(666111)
                end_retry = await p.session_ended(666111, en["launch_options"])
                self.assertTrue(end_retry["ok"] and end_retry.get("retry") and end_retry.get("pending_confirm"))
                st_pend = (await p.get_state())["state"]
                self.assertTrue(any(c["appid"] == 666111 and c["kind"] == "sync" for c in st_pend["pending_cleanups"]))
                # Mismatch refused
                self.assertFalse((await p.confirm_launch_options(666111, "wrong"))["ok"])
                # Verified readback clears pending_cleanups
                ok_sync = await p.confirm_launch_options(666111, end_retry["launch_options"])
                self.assertTrue(ok_sync["ok"])
                self.assertEqual(ok_sync["state"]["pending_cleanups"], [])

                # 4c. Crash auto-disable (_quick_exit) sets pending_launch_sync & clears on confirm_launch_options!
                entry = p.registry["666111"]
                entry["quick_exits"] = main.QUICK_EXITS_OFF - 1
                now_t = time.time()
                off = await p._quick_exit(666111, entry, "waiting", True, now_t - 5, end_retry["launch_options"], p._game(666111))
                self.assertTrue(off and off["turned_off"] and off["pending_confirm"])
                self.assertEqual(off["launch_options"], "")
                st_off = (await p.get_state())["state"]
                self.assertTrue(any(c["appid"] == 666111 and c["kind"] == "sync" and c["reason"] == "turned_off"
                                    for c in st_off["pending_cleanups"]))
                ok_off = await p.confirm_launch_options(666111, "")
                self.assertTrue(ok_off["ok"])
                self.assertEqual(ok_off["state"]["pending_cleanups"], [])

                await p._unload()

            with fake_fsr4_cache(rt):
                asyncio.run(run_checked_opts())

        # Frontend bundle includes checked confirmation hooks for legacy cleanup, turned_off & proxy auto-retry
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        for marker in ("confirm_cleanup_legacy", "confirm_launch_options", "retry_launch_sync", "启动项保存失败"):
            self.assertIn(marker, bundle, f"Missing checked-save frontend marker: {marker}")

    def test_30_v311_double_fault_and_merge_fixes(self):
        """Regression suite reproducing all 4 continuous-fault / merge-retry findings from Codex audit (3):
        1) Double-fault install (install fails + rollback fails) -> retry install recovers prior backups first
           and NEVER overwrites original user OptiScaler.ini backup; corrupt manifest with leftover backups aborts safely.
        2) Unity Bridge quadruple fault (.asi restore ok -> .ini restore fail -> .asi rollback fail -> _save fail)
           MUST keep .asi backup intact so subsequent remove_unity_bridge() & uninstall() both succeed.
        3) pending_launch_sync retry via retry_launch_sync() re-reads live Steam launch options and merges ONLY
           plugin delta, preserving user additions (-windowed, mangohud, gamescope, lsfg, user -dx11).
        4) ds4_legacy.disable() distinguishes real I/O errors & missing .sml-backup (raises InstallError & keeps
           manifest entry for retry) from genuine user file conflicts."""
        import time
        from unittest import mock
        import dk_fs
        import ds4_assets
        import ds4_legacy
        import ds4_opti

        settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft",
                    "height": 800, "sharpness": None}

        # ---- 1. Double-fault install (install fail + rollback fail) -> second install NEVER overwrites original backup ----
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            game = os.path.join(tmp, "double_fault_install")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12_FSR4_PAYLOAD")
            write_bytes(os.path.join(game, "Game.exe"), b"MZ")

            orig_ini_path = os.path.join(game, "OptiScaler.ini")
            orig_ini_bytes = b"[UserCustom]\r\nPreExistingOriginal=VERY_IMPORTANT\r\n"
            write_bytes(orig_ini_path, orig_ini_bytes)

            # Fail on copying amdxcffx64.dll (AFTER OptiScaler.ini was backed up and replaced by plugin template)
            # AND fail rollback uninstall() so .deckscale4/manifest.json + backup/OptiScaler.ini stay on disk!
            real_copy = ds4_opti._copy_atomic

            def fail_on_fsr4(src, dst):
                if os.path.basename(dst) == "amdxcffx64.dll":
                    raise OSError(28, "No space left on device")
                return real_copy(src, dst)

            with mock.patch("ds4_opti._copy_atomic", side_effect=fail_on_fsr4), \
                 mock.patch("ds4_opti.uninstall", side_effect=ds4_opti.InstallError("Simulated rollback failure")):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[])

            # Confirm live OptiScaler.ini is now plugin template while .deckscale4/backup/OptiScaler.ini holds user original
            bk_ini = os.path.join(game, ds4_opti.META, "backup", "OptiScaler.ini")
            self.assertEqual(read_bytes(bk_ini), orig_ini_bytes)
            self.assertNotEqual(read_bytes(orig_ini_path), orig_ini_bytes)

            # Now disk space is freed and user retries install(): MUST recover original backup first, NOT overwrite it!
            ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[])
            self.assertEqual(read_bytes(bk_ini), orig_ini_bytes)

            # Final uninstall MUST restore the player's EXACT original OptiScaler.ini!
            ds4_opti.uninstall(game)
            self.assertEqual(read_bytes(orig_ini_path), orig_ini_bytes)
            self.assertFalse(os.path.exists(os.path.join(game, ds4_opti.META)))

            # Corrupt manifest.json while leftover backup exists -> install() MUST refuse instead of overwriting backup!
            write_bytes(os.path.join(game, ds4_opti.META, "manifest.json"), b"{corrupt")
            write_bytes(bk_ini, orig_ini_bytes)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[])
            self.assertEqual(read_bytes(bk_ini), orig_ini_bytes)

        # ---- 2. Unity Bridge quadruple fault: restore #1 ok -> #2 fail -> rollback #1 fail -> _save fail ----
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4_dir = os.path.join(tmp, "fsr4")
            ub_asi = os.path.join(tmp, "UnityUpscalerBridge.asi")
            ub_ini = os.path.join(tmp, "UnityUpscalerBridge.ini")
            game = os.path.join(tmp, "ub_quad_fault")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            f1 = os.path.join(fsr4_dir, "amdxcffx64.dll")
            write_bytes(f1, b"DX12")
            write_bytes(ub_asi, b"MZ_UB_PLUGIN")
            write_bytes(ub_ini, b"[Plugin.UnityUpscalerBridge]\r\nForceTaa=false\r\n")
            write_bytes(os.path.join(game, "Game.exe"), b"MZ")

            orig_asi = os.path.join(game, ds4_opti.UNITY_BRIDGE_REL)
            orig_ini = os.path.join(game, ds4_opti.UNITY_BRIDGE_INI_REL)
            orig_asi_b = b"USER_ORIG_ASI_QUAD"
            orig_ini_b = b"[Plugin.UnityUpscalerBridge]\r\nQuadOrig=true\r\nForceTaa=false\r\n"
            write_bytes(orig_asi, orig_asi_b)
            write_bytes(orig_ini, orig_ini_b)
            ds4_opti.install(game, "Game.exe", pkg, [f1], settings, upscalers=[])
            ds4_opti.add_unity_bridge(game, ub_asi, ub_ini, "v0.5.2", force_taa=True)

            # Quadruple fault:
            # 1) Copy #1 (.asi backup -> orig_asi) SUCCEEDS
            # 2) Copy #2 (.ini backup -> orig_ini) FAILS
            # 3) Rollback copy (ub-rollback/.asi -> orig_asi) FAILS
            # 4) _save(meta, new_manifest) FAILS
            real_copy = ds4_opti._copy_atomic
            asi_restored_once = {"done": False}

            def quad_copy(src, dst):
                if os.path.normpath(dst) == os.path.normpath(orig_ini):
                    raise OSError(13, "Simulated #2 .ini restore fail")
                if os.path.normpath(dst) == os.path.normpath(orig_asi):
                    if asi_restored_once["done"]:
                        raise OSError(13, "Simulated #3 .asi rollback fail")
                    res = real_copy(src, dst)
                    asi_restored_once["done"] = True
                    return res
                return real_copy(src, dst)

            with mock.patch("ds4_opti._copy_atomic", side_effect=quad_copy), \
                 mock.patch("ds4_opti._save", side_effect=OSError(28, "Simulated #4 _save fail")):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.remove_unity_bridge(game)

            # CRITICAL: BOTH backups MUST still exist because _save() failed!
            bk_asi = os.path.join(game, ds4_opti.META, "backup", ds4_opti.UNITY_BRIDGE_REL)
            bk_ini = os.path.join(game, ds4_opti.META, "backup", ds4_opti.UNITY_BRIDGE_INI_REL)
            self.assertTrue(os.path.isfile(bk_asi))
            self.assertTrue(os.path.isfile(bk_ini))

            # Retry remove_unity_bridge() AND full uninstall() MUST both succeed cleanly!
            self.assertTrue(ds4_opti.remove_unity_bridge(game))
            self.assertEqual(read_bytes(orig_asi), orig_asi_b)
            self.assertEqual(read_bytes(orig_ini), orig_ini_b)
            ds4_opti.uninstall(game)
            self.assertEqual(read_bytes(orig_asi), orig_asi_b)
            self.assertEqual(read_bytes(orig_ini), orig_ini_b)

        # ---- 3. retry_launch_sync preserves later user additions (-windowed, mangohud, user -dx11) ----
        with tempfile.TemporaryDirectory() as tmp:
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            gdir = os.path.join(steam_apps, "common", "MergeGame")
            write_bytes(os.path.join(gdir, "MergeGame.exe"), b"MZ" + b"\x00" * 64)
            write_bytes(os.path.join(gdir, "nvngx_dlss.dll"), b"MZ")
            write_bytes(os.path.join(steam_apps, "appmanifest_666222.acf"),
                        b'"AppState" { "appid" "666222" "name" "MergeGame" "installdir" "MergeGame" }')
            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_t")
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_t")

            async def run_merge():
                p = main.Plugin()
                await p._main()
                await p._scan_task

                en = await p.enable_game(666222, "%command% -dx12")
                self.assertTrue(en["ok"])
                p.registry["666222"]["installed_at"] = 1.0
                await p.session_started(666222)
                end_r = await p.session_ended(666222, en["launch_options"])
                self.assertTrue(end_r.get("retry") and end_r.get("pending_confirm"))
                new_proxy_stem = end_r["retry"].replace(".dll", "")

                # Simulate Steam save failed earlier AND user manually added `mangohud` & `-windowed` in Steam Properties!
                user_edited = "WINEDLLOVERRIDES=dxgi=n,b mangohud %command% -dx12 -windowed"
                ret = await p.retry_launch_sync(666222, user_edited)
                self.assertTrue(ret["ok"] and ret["pending_confirm"])
                # Must switch dxgi -> new proxy while PRESERVING mangohud, -dx12, AND user's new -windowed!
                self.assertIn(f"{new_proxy_stem}=n,b", ret["launch_options"])
                self.assertNotIn("dxgi=n,b", ret["launch_options"])
                self.assertIn("mangohud", ret["launch_options"])
                self.assertIn("-dx12", ret["launch_options"])
                self.assertIn("-windowed", ret["launch_options"])
                self.assertTrue((await p.confirm_launch_options(666222, ret["launch_options"]))["ok"])

                # Same for crash auto-disable (_quick_exit): user added `-windowed` & `ENABLE_LSFG=1 ~/lsfg` afterwards!
                entry = p.registry["666222"]
                entry["quick_exits"] = main.QUICK_EXITS_OFF - 1
                off = await p._quick_exit(666222, entry, "waiting", True, time.time() - 5, ret["launch_options"], p._game(666222))
                self.assertTrue(off and off["turned_off"] and off["pending_confirm"])
                user_edited_off = f"WINEDLLOVERRIDES={new_proxy_stem}=n,b ENABLE_LSFG=1 ~/lsfg %command% -dx12 -windowed"
                ret2 = await p.retry_launch_sync(666222, user_edited_off)
                self.assertTrue(ret2["ok"] and ret2["pending_confirm"])
                self.assertEqual(ret2["launch_options"], "ENABLE_LSFG=1 ~/lsfg %command% -dx12 -windowed")
                self.assertTrue((await p.confirm_launch_options(666222, ret2["launch_options"]))["ok"])
                await p._unload()

            with fake_fsr4_cache(rt):
                asyncio.run(run_merge())

        # ---- 4. ds4_legacy.disable() keeps entry on missing backup OR OSError, succeeds on retry ----
        with tempfile.TemporaryDirectory() as tmp:
            gdir = os.path.join(tmp, "leg_err")
            shim = os.path.join(gdir, "amdxc64.dll")
            bk = shim + ds4_legacy.BACKUP
            write_bytes(shim, b"OLD_SHIM_BYTES")
            shim_sha = dk_fs.sha256_file(shim)
            mpath = os.path.join(tmp, "manifest.json")
            dk_fs.write_json(mpath, {
                "444001": {
                    "target_dir": gdir,
                    "files": {"amdxc64.dll": shim_sha},
                    "backups": ["amdxc64.dll"],
                    "launch_original": "",
                    "launch_applied": "WINEDLLOVERRIDES=amdxc64=n,b %command%",
                }
            })
            mf = ds4_legacy.Manifest(mpath)
            # 4a. Missing .sml-backup -> MUST raise InstallError & keep 444001 in manifest.json!
            with self.assertRaises(ds4_legacy.InstallError):
                ds4_legacy.disable(mf, 444001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            mf_re = ds4_legacy.Manifest(mpath)
            self.assertIn(444001, mf_re.entries)
            self.assertIn("amdxc64.dll", mf_re.entries[444001]["backups"])

            # 4b. Restore backup file, simulate permission denied on restoring shim -> MUST raise InstallError & keep entry!
            write_bytes(bk, b"REAL_ORIGINAL_AMDXC64")
            real_replace = os.replace

            def fail_restore_shim(src, dst, *args, **kwargs):
                if os.path.normpath(dst) == os.path.normpath(shim):
                    raise OSError(13, "Permission denied")
                return real_replace(src, dst, *args, **kwargs)

            with mock.patch("os.replace", side_effect=fail_restore_shim):
                with self.assertRaises(ds4_legacy.InstallError):
                    ds4_legacy.disable(mf_re, 444001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            mf_re2 = ds4_legacy.Manifest(mpath)
            self.assertIn(444001, mf_re2.entries)

            # 4c. Permissions fixed -> retry restores REAL_ORIGINAL_AMDXC64 and confirms cleanly!
            res_ok = ds4_legacy.disable(mf_re2, 444001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            self.assertEqual(read_bytes(shim), b"REAL_ORIGINAL_AMDXC64")
            self.assertTrue(res_ok["pending_confirm"])
            self.assertTrue(ds4_legacy.confirm_disable(mf_re2, 444001, res_ok["launch_options"]))
            self.assertNotIn(444001, ds4_legacy.Manifest(mpath).entries)

    def test_31_v311_pr2_integrity_override_extra_legacy(self):
        """Comprehensive fault-injection & regression suite for all 4 Pr2 audit items:
        Group A (A01-A13): Manifest structure, bidirectional backup tree verification, unreadable backup dir,
                           unrecorded Unity/OptiScaler backups, double-fault ENOSPC recovery, restored_backups crash.
        Group B (B01-B10): REFramework dinput8 & multi-DLL override protection across uninstall, auto-disable,
                           proxy retry, target-exe migration, wrappers, missing launch_original, and restart.
        Group C (C01-C09): Extra AMD DLL per-file cleanup, PermissionError retry, partial failure, user deletion,
                           user replacement ownership conflict, non-empty folder, save failure, legacy string extra.
        Group D (D01-D08): Legacy 1.x missing backup, PermissionError retry, same-name identical/different conflict,
                           user conflict resolution (both paths), Steam save failure & restart recovery."""
        import asyncio
        import time
        from unittest import mock
        import dk_fs
        import ds4_assets
        import ds4_legacy
        import ds4_opti

        settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft"}

        def make_pkg(root):
            pkg = os.path.join(root, "pkg")
            fsr4 = os.path.join(root, "fsr4")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI_PR2")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            f1 = os.path.join(fsr4, "amdxcffx64.dll")
            f2 = os.path.join(fsr4, "amdvkffx64.dll")
            write_bytes(f1, b"AMD_DX12_BYTES_V412")
            write_bytes(f2, b"AMD_VK_BYTES_V412")
            return pkg, f1, f2

        # ==================== GROUP A: A01 - A13 ====================
        with tempfile.TemporaryDirectory() as tmp:
            pkg, f1, _f2 = make_pkg(tmp)
            orig_bytes = b"[UserOrig]\r\nKeepMe=1\r\n"

            def setup_case(name, manifest_payload, extra_backups=None):
                g = os.path.join(tmp, name)
                meta = os.path.join(g, ds4_opti.META)
                write_bytes(os.path.join(g, "Game.exe"), b"MZ")
                write_bytes(os.path.join(g, "OptiScaler.ini"), b"[Plugin]\r\nModified=1\r\n")
                write_bytes(os.path.join(meta, "backup", "OptiScaler.ini"), orig_bytes)
                for rel, data in (extra_backups or {}).items():
                    write_bytes(os.path.join(meta, "backup", rel), data)
                if manifest_payload is not None:
                    raw = manifest_payload if isinstance(manifest_payload, bytes) else json.dumps(manifest_payload).encode("utf-8")
                    write_bytes(os.path.join(meta, "manifest.json"), raw)
                return g, meta

            # A01: manifest.json completely missing while backup exists
            g, meta = setup_case("A01", None)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.install(g, "Game.exe", pkg, [f1], settings)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g)
            self.assertEqual(read_bytes(os.path.join(meta, "backup", "OptiScaler.ini")), orig_bytes)

            # A02: manifest.json unparseable JSON
            g, meta = setup_case("A02", b"{not valid json")
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.install(g, "Game.exe", pkg, [f1], settings)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g)
            self.assertEqual(read_bytes(os.path.join(meta, "backup", "OptiScaler.ini")), orig_bytes)

            # A03: created exists but backups field missing while disk has backup
            g, meta = setup_case("A03", {"proxy": "dxgi.dll", "created": ["OptiScaler.ini"]})
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.install(g, "Game.exe", pkg, [f1], settings)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g)
            self.assertEqual(read_bytes(os.path.join(meta, "backup", "OptiScaler.ini")), orig_bytes)

            # Historical compatibility: manifest without 'backups' key SUCCEEDS when backup/ does NOT exist
            g_hist = os.path.join(tmp, "A03_hist")
            write_bytes(os.path.join(g_hist, "Game.exe"), b"MZ")
            write_bytes(os.path.join(g_hist, "dxgi.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(g_hist, ds4_opti.META, "manifest.json"),
                        json.dumps({"proxy": "dxgi.dll", "created": ["dxgi.dll"]}).encode("utf-8"))
            ds4_opti.uninstall(g_hist)
            self.assertFalse(os.path.exists(os.path.join(g_hist, "dxgi.dll")))
            self.assertFalse(os.path.exists(os.path.join(g_hist, ds4_opti.META)))

            # A04: backups empty [] while backup exists on disk
            g, meta = setup_case("A04", {"proxy": "dxgi.dll", "created": ["OptiScaler.ini"], "backups": []})
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.install(g, "Game.exe", pkg, [f1], settings)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g)
            self.assertEqual(read_bytes(os.path.join(meta, "backup", "OptiScaler.ini")), orig_bytes)

            # A05: backups lists only part of actual disk backups
            g, meta = setup_case(
                "A05",
                {"proxy": "dxgi.dll", "created": ["OptiScaler.ini", "extra.ini"], "backups": ["OptiScaler.ini"]},
                extra_backups={"extra.ini": b"USER_EXTRA_ORIG"},
            )
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.install(g, "Game.exe", pkg, [f1], settings)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g)
            self.assertEqual(read_bytes(os.path.join(meta, "backup", "OptiScaler.ini")), orig_bytes)
            self.assertEqual(read_bytes(os.path.join(meta, "backup", "extra.ini")), b"USER_EXTRA_ORIG")

            # A06: backups wrong types (str, None, dict, list with non-str, traversal)
            for idx, bad_val in enumerate(["OptiScaler.ini", None, {"a": 1}, [123], ["../escape.ini"]]):
                g, meta = setup_case(f"A06_{idx}", {"proxy": "dxgi.dll", "created": ["OptiScaler.ini"], "backups": bad_val})
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.install(g, "Game.exe", pkg, [f1], settings)
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.uninstall(g)
                self.assertEqual(read_bytes(os.path.join(meta, "backup", "OptiScaler.ini")), orig_bytes)

            # A07: recorded backup missing on disk
            g7 = os.path.join(tmp, "A07")
            meta7 = os.path.join(g7, ds4_opti.META)
            write_bytes(os.path.join(g7, "Game.exe"), b"MZ")
            write_bytes(os.path.join(g7, "OptiScaler.ini"), b"LIVE")
            write_bytes(os.path.join(meta7, "manifest.json"),
                        json.dumps({"proxy": "dxgi.dll", "created": ["OptiScaler.ini"], "backups": ["OptiScaler.ini"]}).encode("utf-8"))
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g7)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.install(g7, "Game.exe", pkg, [f1], settings)
            self.assertEqual(read_bytes(os.path.join(g7, "OptiScaler.ini")), b"LIVE")
            self.assertTrue(os.path.isfile(os.path.join(meta7, "manifest.json")))

            # A08: unrecorded nested Unity Bridge backup on disk
            g8 = os.path.join(tmp, "A08")
            meta8 = os.path.join(g8, ds4_opti.META)
            write_bytes(os.path.join(g8, "Game.exe"), b"MZ")
            ub_orig = b"[Plugin.UnityUpscalerBridge]\r\nOrig=true\r\n"
            write_bytes(os.path.join(meta8, "backup", ds4_opti.UNITY_BRIDGE_INI_REL), ub_orig)
            write_bytes(os.path.join(meta8, "manifest.json"),
                        json.dumps({"proxy": "dxgi.dll", "created": [ds4_opti.UNITY_BRIDGE_INI_REL],
                                    "backups": [], "unity_bridge": "v0.5.2"}).encode("utf-8"))
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.install(g8, "Game.exe", pkg, [f1], settings)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g8)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.remove_unity_bridge(g8)
            self.assertEqual(read_bytes(os.path.join(meta8, "backup", ds4_opti.UNITY_BRIDGE_INI_REL)), ub_orig)

            # A09: backup directory unreadable (PermissionError during os.listdir)
            g9, meta9 = setup_case("A09", {"proxy": "dxgi.dll", "created": ["OptiScaler.ini"], "backups": ["OptiScaler.ini"]})
            bk9 = os.path.join(meta9, "backup")
            real_listdir = os.listdir

            def deny_bk_dir(path="."):
                if os.path.normpath(str(path)) == os.path.normpath(bk9):
                    raise PermissionError(13, "Permission denied", path)
                return real_listdir(path)

            with mock.patch("os.listdir", side_effect=deny_bk_dir):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.install(g9, "Game.exe", pkg, [f1], settings)
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.uninstall(g9)
            self.assertEqual(read_bytes(os.path.join(bk9, "OptiScaler.ini")), orig_bytes)

            # A10 + A11 + A12: ENOSPC install + rollback failure -> free space -> reinstall -> normal & repeat uninstall
            g10 = os.path.join(tmp, "A10")
            write_bytes(os.path.join(g10, "Game.exe"), b"MZ")
            write_bytes(os.path.join(g10, "OptiScaler.ini"), orig_bytes)
            real_copy = ds4_opti._copy_atomic

            def fail_after_ini_copy(src, dst):
                if os.path.basename(dst) == "amdxcffx64.dll":
                    raise OSError(28, "No space left on device")
                return real_copy(src, dst)

            with mock.patch("ds4_opti._copy_atomic", side_effect=fail_after_ini_copy), \
                 mock.patch("ds4_opti.uninstall", side_effect=OSError(28, "Rollback ENOSPC")):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.install(g10, "Game.exe", pkg, [f1], settings)
            # Backup survived double fault
            self.assertEqual(read_bytes(os.path.join(g10, ds4_opti.META, "backup", "OptiScaler.ini")), orig_bytes)
            # A11: Space freed -> second install recovers original first, then installs cleanly
            ds4_opti.install(g10, "Game.exe", pkg, [f1], settings)
            self.assertEqual(read_bytes(os.path.join(g10, ds4_opti.META, "backup", "OptiScaler.ini")), orig_bytes)
            # A12: Normal uninstall restores user original; repeat uninstall refuses cleanly without touching original
            ds4_opti.uninstall(g10)
            self.assertEqual(read_bytes(os.path.join(g10, "OptiScaler.ini")), orig_bytes)
            self.assertFalse(os.path.exists(os.path.join(g10, ds4_opti.META)))
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g10)
            self.assertEqual(read_bytes(os.path.join(g10, "OptiScaler.ini")), orig_bytes)

            # A13: Original restored & persisted in restored_backups, crash before deleting redundant backup
            g13 = os.path.join(tmp, "A13")
            write_bytes(os.path.join(g13, "Game.exe"), b"MZ")
            write_bytes(os.path.join(g13, "OptiScaler.ini"), orig_bytes)
            ds4_opti.install(g13, "Game.exe", pkg, [f1], settings)
            bk13 = os.path.join(g13, ds4_opti.META, "backup", "OptiScaler.ini")
            real_remove = os.remove

            def crash_after_restore_before_bk_del(path, *a, **kw):
                if os.path.normpath(path) == os.path.normpath(bk13):
                    raise OSError(5, "Simulated crash before deleting backup")
                if os.path.basename(path) == "dxgi.dll":
                    raise OSError(5, "Simulated crash mid-uninstall")
                return real_remove(path, *a, **kw)

            with mock.patch("os.remove", side_effect=crash_after_restore_before_bk_del):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.uninstall(g13)
            # Live file already holds orig_bytes, backup copy still sits on disk, recorded in restored_backups
            self.assertEqual(read_bytes(os.path.join(g13, "OptiScaler.ini")), orig_bytes)
            self.assertTrue(os.path.isfile(bk13))
            # Retry uninstall cleanly recognizes already-restored redundant backup and completes!
            ds4_opti.uninstall(g13)
            self.assertEqual(read_bytes(os.path.join(g13, "OptiScaler.ini")), orig_bytes)
            self.assertFalse(os.path.exists(os.path.join(g13, ds4_opti.META)))

        # ==================== GROUP B: B01 - B10 ====================
        with tempfile.TemporaryDirectory() as tmp:
            # Pure override helper checks (B01-B06)
            # B01 + B05
            o_orig = "WINEDLLOVERRIDES=dinput8=n,b %command%"
            o_en = ds4_opti.with_override(ds4_opti.with_override(o_orig, "dxgi.dll"), "dinput8.dll")
            self.assertEqual(o_en, 'WINEDLLOVERRIDES="dinput8=n,b;dxgi=n,b" %command%')
            o_user_win = o_en + " -windowed"
            o_out = ds4_opti.without_override(ds4_opti.without_override(o_user_win, "dinput8.dll", o_orig), "dxgi.dll", o_orig)
            self.assertEqual(o_out, "WINEDLLOVERRIDES=dinput8=n,b %command% -windowed")

            # B02: multi-DLL, comma-shared, mixed case, custom modes, spaces inside quotes
            multi_orig = 'WINEDLLOVERRIDES="foo=n,b; DINPUT8,bar=b,n;baz=n" %command%'
            multi_en = ds4_opti.with_override(ds4_opti.with_override(multi_orig, "dxgi.dll"), "dinput8.dll")
            self.assertIn("DINPUT8,bar=b,n", multi_en)
            self.assertIn("dxgi=n,b", multi_en)
            multi_out = ds4_opti.without_override(ds4_opti.without_override(multi_en, "dinput8.dll", multi_orig), "dxgi.dll", multi_orig)
            self.assertEqual(multi_out, 'WINEDLLOVERRIDES="foo=n,b;DINPUT8,bar=b,n;baz=n" %command%')

            # B03: no dinput8 originally, and without %command% originally
            no_cmd_orig = "-fullscreen"
            no_cmd_en = ds4_opti.with_override(ds4_opti.with_override(no_cmd_orig, "dxgi.dll"), "dinput8.dll")
            no_cmd_out = ds4_opti.without_override(ds4_opti.without_override(no_cmd_en, "dinput8.dll", no_cmd_orig), "dxgi.dll", no_cmd_orig)
            self.assertEqual(no_cmd_out, "-fullscreen")

            # B04: custom load mode dinput8=b,n
            custom_orig = "WINEDLLOVERRIDES=dinput8=b,n %command%"
            custom_en = ds4_opti.with_override(ds4_opti.with_override(custom_orig, "dxgi.dll"), "dinput8.dll")
            self.assertIn("dinput8=b,n", custom_en)
            self.assertEqual(ds4_opti.without_override(custom_en, "dinput8.dll", custom_orig), custom_en)
            self.assertEqual(ds4_opti.without_override(custom_en, "dxgi.dll", custom_orig), custom_orig)

            # B06: Full wrapper chain (LSFG + MangoHud + Gamescope + Mako + CheatDeck with spaces) + user dinput8
            wrap_orig = (
                'ENABLE_LSFG=1 ~/lsfg mangohud gamescope -w 1280 -h 800 -- mako-run '
                'PROTON_REMOTE_DEBUG_CMD="/home/deck/My  Mods/cheat.sh" '
                'WINEDLLOVERRIDES=dinput8=n,b %command% -dx12'
            )
            wrap_en = ds4_opti.with_override(ds4_opti.with_override(wrap_orig, "dxgi.dll"), "dinput8.dll")
            wrap_later = wrap_en + " -windowed"
            wrap_out = ds4_opti.without_override(ds4_opti.without_override(wrap_later, "dinput8.dll", wrap_orig), "dxgi.dll", wrap_orig)
            self.assertEqual(wrap_out, wrap_orig + " -windowed")

            # Full end-to-end main.Plugin flows for B01, B07, B08, B09, B10 & legacy missing launch_original
            fake_decky = make_fake_decky(tmp)
            sys.modules["decky"] = fake_decky
            sys.modules.pop("main", None)
            import main

            steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
            mhw = os.path.join(steam_apps, "common", "MHWilds")
            write_bytes(os.path.join(mhw, "MonsterHunterWilds.exe"), b"MZ" + b"\x00" * 64)
            write_bytes(os.path.join(mhw, "nvngx_dlss.dll"), b"MZ")
            write_bytes(os.path.join(steam_apps, "appmanifest_2246340.acf"),
                        b'"AppState" { "appid" "2246340" "name" "Monster Hunter Wilds" "installdir" "MHWilds" }')
            rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
            opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_pr2")
            write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
            write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_pr2")

            async def run_b_flows():
                p = main.Plugin()
                await p._main()
                await p._scan_task

                # B01 + B05 + B07: User already has WINEDLLOVERRIDES=dinput8=n,b %command% on RE Engine game
                orig_lo = "WINEDLLOVERRIDES=dinput8=n,b %command%"
                en = await p.enable_game(2246340, orig_lo)
                self.assertTrue(en["ok"])
                self.assertEqual(en["launch_options"], 'WINEDLLOVERRIDES="dinput8=n,b;dxgi=n,b" %command%')
                self.assertNotIn("dinput8.dll", p.registry["2246340"].get("added_overrides", []))
                self.assertIn("dxgi.dll", p.registry["2246340"].get("added_overrides", []))

                # B08: Proxy auto-retry fails Steam save; user adds mangohud & -windowed; retry preserves dinput8=n,b!
                p.registry["2246340"]["installed_at"] = 1.0
                await p.session_started(2246340)
                end_r = await p.session_ended(2246340, en["launch_options"])
                self.assertTrue(end_r.get("retry") and end_r.get("pending_confirm"))
                nxt_stem = end_r["retry"].replace(".dll", "")
                edited_retry = 'WINEDLLOVERRIDES="dinput8=n,b;dxgi=n,b" mangohud %command% -windowed'
                rr = await p.retry_launch_sync(2246340, edited_retry)
                self.assertTrue(rr["ok"] and rr["pending_confirm"])
                self.assertIn("dinput8=n,b", rr["launch_options"])
                self.assertIn(f"{nxt_stem}=n,b", rr["launch_options"])
                self.assertNotIn("dxgi=n,b", rr["launch_options"])
                self.assertIn("mangohud", rr["launch_options"])
                self.assertIn("-windowed", rr["launch_options"])

                # B09: Steam readback mismatch keeps pending_launch_sync!
                bad_cf = await p.confirm_launch_options(2246340, edited_retry)
                self.assertFalse(bad_cf["ok"])
                self.assertTrue(p.registry["2246340"].get("pending_launch_sync"))

                # B10: Restart plugin -> pending sync still visible & completable!
                await p._unload()
                p2 = main.Plugin()
                await p2._main()
                await p2._scan_task
                st2 = (await p2.get_state())["state"]
                self.assertTrue(any(x["appid"] == 2246340 and x["kind"] == "sync" for x in st2["pending_cleanups"]))
                rr2 = await p2.retry_launch_sync(2246340, edited_retry)
                self.assertTrue((await p2.confirm_launch_options(2246340, rr2["launch_options"]))["ok"])

                # B07: Crash auto-disable -> Steam save fails -> user keeps -windowed -> retry preserves dinput8=n,b!
                ent2 = p2.registry["2246340"]
                ent2["quick_exits"] = main.QUICK_EXITS_OFF - 1
                off = await p2._quick_exit(2246340, ent2, "waiting", True, time.time() - 5, rr2["launch_options"], p2._game(2246340))
                self.assertTrue(off and off["turned_off"] and off["pending_confirm"])
                self.assertIn("dinput8=n,b", off["launch_options"])
                self.assertNotIn(f"{nxt_stem}=n,b", off["launch_options"])
                self.assertIn("-windowed", off["launch_options"])
                rr_off = await p2.retry_launch_sync(2246340, rr2["launch_options"])
                self.assertEqual(rr_off["launch_options"], "WINEDLLOVERRIDES=dinput8=n,b mangohud %command% -windowed")
                self.assertTrue((await p2.confirm_launch_options(2246340, rr_off["launch_options"]))["ok"])

                # Normal uninstall with user dinput8=n,b + -windowed also preserves exact user dinput8=n,b!
                en2 = await p2.enable_game(2246340, orig_lo)
                self.assertTrue(en2["ok"])
                dis = await p2.disable_game(2246340, en2["launch_options"] + " -windowed")
                self.assertTrue(dis["ok"] and dis["pending_confirm"])
                self.assertEqual(dis["launch_options"], "WINEDLLOVERRIDES=dinput8=n,b %command% -windowed")
                self.assertTrue((await p2.confirm_disable_game(2246340, dis["launch_options"]))["ok"])

                # Legacy registry record with missing launch_original (None) & no added_overrides MUST NOT delete dinput8!
                leg_entry = {"proxy": "dxgi.dll", "tried": ["dxgi.dll"], "reframework": True, "launch_original": None}
                leg_restored = main._restore_opti_launch_options(
                    leg_entry, 'WINEDLLOVERRIDES="dinput8=n,b;dxgi=n,b" %command% -windowed'
                )
                self.assertEqual(leg_restored, "WINEDLLOVERRIDES=dinput8=n,b %command% -windowed")
                await p2._unload()

            with fake_fsr4_cache(rt):
                asyncio.run(run_b_flows())

        # ==================== GROUP C: C01 - C09 ====================
        with tempfile.TemporaryDirectory() as tmp:
            pkg, f1, f2 = make_pkg(tmp)
            game_root = os.path.join(tmp, "GameRoot")
            exe_dir = os.path.join(game_root, "Binaries", "Win64")
            sub_dir = os.path.join(game_root, "Launcher")
            write_bytes(os.path.join(exe_dir, "Game.exe"), b"MZ")
            os.makedirs(sub_dir, exist_ok=True)

            # C01: single extra DLL deleted cleanly
            ds4_opti.install(exe_dir, "Game.exe", pkg, [f1], settings)
            self.assertTrue(ds4_opti.add_fsr4_copy(exe_dir, sub_dir, [f2], install_dir=game_root))
            extra_vk = os.path.join(sub_dir, ds4_opti.SUBFOLDER, "amdvkffx64.dll")
            self.assertTrue(os.path.isfile(extra_vk))
            ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertFalse(os.path.exists(extra_vk))
            self.assertFalse(os.path.exists(os.path.join(sub_dir, ds4_opti.SUBFOLDER)))
            self.assertFalse(os.path.exists(os.path.join(exe_dir, ds4_opti.META)))

            # C02 + C03 + C07: multiple extra DLLs, partial PermissionError -> first removed & persisted, second kept -> retry finishes!
            ds4_opti.install(exe_dir, "Game.exe", pkg, [f1], settings)
            self.assertTrue(ds4_opti.add_fsr4_copy(exe_dir, sub_dir, [f1, f2], install_dir=game_root))
            extra_dx = os.path.join(sub_dir, ds4_opti.SUBFOLDER, "amdxcffx64.dll")
            real_remove = os.remove

            def deny_vk(path, *a, **kw):
                if os.path.normpath(path) == os.path.normpath(extra_vk):
                    raise PermissionError(13, "Permission denied", path)
                return real_remove(path, *a, **kw)

            with mock.patch("os.remove", side_effect=deny_vk):
                with self.assertRaises(ds4_opti.InstallError) as ctx:
                    ds4_opti.uninstall(exe_dir, install_dir=game_root)
                self.assertIn("amdvkffx64.dll", str(ctx.exception))
            self.assertFalse(os.path.exists(extra_dx))
            self.assertTrue(os.path.isfile(extra_vk))
            self.assertTrue(os.path.isfile(os.path.join(exe_dir, ds4_opti.META, "manifest.json")))
            mf_part = ds4_opti.load_manifest(exe_dir)
            self.assertEqual(len(mf_part["extra"]), 1)
            self.assertEqual(os.path.normpath(mf_part["extra"][0]["path"]), os.path.normpath(extra_vk))
            # C07: lift permission error -> retry cleans remaining DLL and metadata cleanly!
            ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertFalse(os.path.exists(extra_vk))
            self.assertFalse(os.path.exists(os.path.join(exe_dir, ds4_opti.META)))

            # C04: extra DLL already deleted by user -> uninstall completes cleanly
            ds4_opti.install(exe_dir, "Game.exe", pkg, [f1], settings)
            ds4_opti.add_fsr4_copy(exe_dir, sub_dir, [f2], install_dir=game_root)
            os.remove(extra_vk)
            ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertFalse(os.path.exists(os.path.join(exe_dir, ds4_opti.META)))

            # C05: extra DLL replaced by user (SHA-256 mismatch) -> preserved, error raised, record kept!
            ds4_opti.install(exe_dir, "Game.exe", pkg, [f1], settings)
            ds4_opti.add_fsr4_copy(exe_dir, sub_dir, [f2], install_dir=game_root)
            write_bytes(extra_vk, b"USER_CUSTOM_AMDVK_REPLACEMENT")
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertEqual(read_bytes(extra_vk), b"USER_CUSTOM_AMDVK_REPLACEMENT")
            self.assertTrue(os.path.isfile(os.path.join(exe_dir, ds4_opti.META, "manifest.json")))
            # User removes their custom file -> uninstall finishes cleanly
            os.remove(extra_vk)
            ds4_opti.uninstall(exe_dir, install_dir=game_root)

            # C06: target OptiScaler/ contains another user file -> DLL removed, user file & folder preserved!
            ds4_opti.install(exe_dir, "Game.exe", pkg, [f1], settings)
            ds4_opti.add_fsr4_copy(exe_dir, sub_dir, [f2], install_dir=game_root)
            user_keep = os.path.join(sub_dir, ds4_opti.SUBFOLDER, "user_custom.dat")
            write_bytes(user_keep, b"DO_NOT_DELETE")
            ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertFalse(os.path.exists(extra_vk))
            self.assertEqual(read_bytes(user_keep), b"DO_NOT_DELETE")
            os.remove(user_keep)

            # C08: extra DLL removed, then _save() fails -> manifest preserved -> retry sees absent & finishes!
            ds4_opti.install(exe_dir, "Game.exe", pkg, [f1], settings)
            ds4_opti.add_fsr4_copy(exe_dir, sub_dir, [f2], install_dir=game_root)
            with mock.patch("ds4_opti._save", side_effect=OSError(28, "Disk full")):
                with self.assertRaises(ds4_opti.InstallError):
                    ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertFalse(os.path.exists(extra_vk))
            self.assertTrue(os.path.isfile(os.path.join(exe_dir, ds4_opti.META, "manifest.json")))
            ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertFalse(os.path.exists(os.path.join(exe_dir, ds4_opti.META)))

            # C09: Legacy string-format extra entry (verified hash succeeds; unverified hash preserved!)
            ds4_opti.install(exe_dir, "Game.exe", pkg, [f1, f2], settings)
            write_bytes(extra_vk, read_bytes(f2))
            mf_leg_ex = ds4_opti.load_manifest(exe_dir)
            mf_leg_ex["extra"] = [extra_vk]  # historical plain-string format
            ds4_opti._save(os.path.join(exe_dir, ds4_opti.META), mf_leg_ex)
            ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertFalse(os.path.exists(extra_vk))

            # C09b: Legacy string-format with unverified user content -> preserved + conflict error!
            ds4_opti.install(exe_dir, "Game.exe", pkg, [f1], settings)
            write_bytes(extra_vk, b"UNVERIFIED_FOREIGN_DLL")
            mf_leg_ex2 = ds4_opti.load_manifest(exe_dir)
            mf_leg_ex2["extra"] = [extra_vk]
            ds4_opti._save(os.path.join(exe_dir, ds4_opti.META), mf_leg_ex2)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(exe_dir, install_dir=game_root)
            self.assertEqual(read_bytes(extra_vk), b"UNVERIFIED_FOREIGN_DLL")
            self.assertTrue(os.path.isfile(os.path.join(exe_dir, ds4_opti.META, "manifest.json")))

        # ==================== GROUP D: D01 - D08 ====================
        with tempfile.TemporaryDirectory() as tmp:
            # D01 + D02 + D03 + D05 + D06 (conflict -> user resolves by removing .sml-backup)
            g_d = os.path.join(tmp, "leg_d")
            shim = os.path.join(g_d, "amdxc64.dll")
            bk = shim + ds4_legacy.BACKUP
            write_bytes(shim, b"PLUGIN_SHIM_D")
            shim_sha = dk_fs.sha256_file(shim)
            mpath = os.path.join(tmp, "manifest.json")
            dk_fs.write_json(mpath, {
                "7001": {
                    "target_dir": g_d,
                    "files": {"amdxc64.dll": shim_sha},
                    "backups": ["amdxc64.dll"],
                    "launch_original": "",
                    "launch_applied": "WINEDLLOVERRIDES=amdxc64=n,b %command%",
                }
            })
            # D01: missing .sml-backup -> InstallError + kept in manifest
            mf = ds4_legacy.Manifest(mpath)
            with self.assertRaises(ds4_legacy.InstallError):
                ds4_legacy.disable(mf, 7001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            mf1 = ds4_legacy.Manifest(mpath)
            self.assertIn(7001, mf1.entries)
            self.assertEqual(mf1.entries[7001].get("status"), "missing_backup")

            # D02: restore backup file, hit PermissionError on os.replace
            write_bytes(bk, b"ORIG_USER_DLL_D")
            real_replace = os.replace

            def deny_shim_replace(src, dst, *args, **kwargs):
                if os.path.normpath(dst) == os.path.normpath(shim):
                    raise PermissionError(13, "Permission denied", dst)
                return real_replace(src, dst, *args, **kwargs)

            with mock.patch("os.replace", side_effect=deny_shim_replace):
                with self.assertRaises(ds4_legacy.InstallError):
                    ds4_legacy.disable(mf1, 7001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            mf2 = ds4_legacy.Manifest(mpath)
            self.assertIn(7001, mf2.entries)
            self.assertEqual(mf2.entries[7001].get("status"), "io_error")

            # D03 + D05: user places DIFFERENT amdxc64.dll before retry -> conflict detected, BOTH preserved, record KEPT!
            write_bytes(shim, b"NEW_USER_DIFFERENT_DLL")
            res_conf = ds4_legacy.disable(mf2, 7001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            self.assertTrue(res_conf["unresolved"])
            self.assertEqual(res_conf["status"], "conflict")
            self.assertIn("amdxc64.dll", res_conf["kept"])
            self.assertIn("amdxc64.dll" + ds4_legacy.BACKUP, res_conf["kept"])
            self.assertEqual(read_bytes(shim), b"NEW_USER_DIFFERENT_DLL")
            self.assertEqual(read_bytes(bk), b"ORIG_USER_DLL_D")
            mf3 = ds4_legacy.Manifest(mpath)
            self.assertIn(7001, mf3.entries)
            self.assertFalse(mf3.entries[7001].get("files_cleaned"))
            # Repeat retry before resolving -> idempotent, no duplicate kept entries!
            res_conf2 = ds4_legacy.disable(mf3, 7001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            self.assertEqual(res_conf2["kept"], res_conf["kept"])
            self.assertIn(7001, ds4_legacy.Manifest(mpath).entries)

            # D06 (path 1: user keeps their new file & deletes .sml-backup) + D07 + D08 (Steam save fails & restart)
            os.remove(bk)
            mf4 = ds4_legacy.Manifest(mpath)
            res_d6 = ds4_legacy.disable(mf4, 7001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            self.assertFalse(res_d6["unresolved"])
            self.assertTrue(res_d6["pending_confirm"])
            self.assertEqual(res_d6["status"], "pending_launch_confirm")
            self.assertEqual(res_d6["launch_options"], "")
            self.assertEqual(read_bytes(shim), b"NEW_USER_DIFFERENT_DLL")
            # D07: Steam save failed / readback mismatch -> record kept!
            mf5 = ds4_legacy.Manifest(mpath)
            self.assertFalse(ds4_legacy.confirm_disable(mf5, 7001, "WINEDLLOVERRIDES=amdxc64=n,b %command%"))
            self.assertIn(7001, ds4_legacy.Manifest(mpath).entries)
            # D08: Reload manifest (restart) -> idempotent retry + confirm removes record!
            mf6 = ds4_legacy.Manifest(mpath)
            res_d8 = ds4_legacy.disable(mf6, 7001, "WINEDLLOVERRIDES=amdxc64=n,b %command%", staged=True)
            self.assertTrue(res_d8["pending_confirm"])
            self.assertTrue(ds4_legacy.confirm_disable(mf6, 7001, res_d8["launch_options"]))
            self.assertNotIn(7001, ds4_legacy.Manifest(mpath).entries)

            # D04: Same-named file with IDENTICAL content to .sml-backup -> redundant backup cleaned, completes!
            g_d4 = os.path.join(tmp, "leg_d4")
            shim4 = os.path.join(g_d4, "amdxc64.dll")
            bk4 = shim4 + ds4_legacy.BACKUP
            write_bytes(shim4, b"IDENTICAL_ORIG_BYTES")
            write_bytes(bk4, b"IDENTICAL_ORIG_BYTES")
            dk_fs.write_json(mpath, {
                "7002": {
                    "target_dir": g_d4,
                    "files": {},
                    "backups": ["amdxc64.dll"],
                    "launch_original": "",
                    "launch_applied": "",
                }
            })
            mf_d4 = ds4_legacy.Manifest(mpath)
            res_d4 = ds4_legacy.disable(mf_d4, 7002, "", staged=True)
            self.assertFalse(res_d4["unresolved"])
            self.assertEqual(res_d4["kept"], [])
            self.assertEqual(read_bytes(shim4), b"IDENTICAL_ORIG_BYTES")
            self.assertFalse(os.path.exists(bk4))
            self.assertNotIn(7002, ds4_legacy.Manifest(mpath).entries)

            # D06 (path 2: user resolves conflict by deleting their conflicting file -> backup restores cleanly!)
            g_d6b = os.path.join(tmp, "leg_d6b")
            shim6 = os.path.join(g_d6b, "amdxc64.dll")
            bk6 = shim6 + ds4_legacy.BACKUP
            write_bytes(shim6, b"USER_CONFLICT_FILE")
            write_bytes(bk6, b"ORIG_BACKUP_BYTES")
            dk_fs.write_json(mpath, {
                "7003": {
                    "target_dir": g_d6b,
                    "files": {},
                    "backups": ["amdxc64.dll"],
                    "launch_original": "",
                    "launch_applied": "",
                }
            })
            mf_d6b = ds4_legacy.Manifest(mpath)
            r_c = ds4_legacy.disable(mf_d6b, 7003, "", staged=True)
            self.assertTrue(r_c["unresolved"])
            os.remove(shim6)
            mf_d6b2 = ds4_legacy.Manifest(mpath)
            r_ok = ds4_legacy.disable(mf_d6b2, 7003, "", staged=True)
            self.assertFalse(r_ok["unresolved"])
            self.assertEqual(read_bytes(shim6), b"ORIG_BACKUP_BYTES")
            self.assertFalse(os.path.exists(bk6))
            self.assertNotIn(7003, ds4_legacy.Manifest(mpath).entries)

    def test_32_v311_pr3_migration_stale_backup_and_extra_trust(self):
        """Regression suite reproducing & verifying all 3 Codex Pr2 audit findings:
        1) Legacy OptiPatcher migration (_move_old_optipatcher) backs up pre-existing user OptiScaler/plugins/OptiPatcher.asi
           instead of overwriting it with os.replace(), and restores it losslessly on uninstall().
        2) Unity Bridge stale leftover backup (when post-commit os.remove(bk) failed) is refreshed with user's latest
           edits on re-enable instead of reusing expired backup—and safely cleaned on direct uninstall after user edits.
        3) Historical string-only extra AMD DLL ownership verification trusts ONLY official ds4_assets.FSR4_FILES and
           install-time fsr4_hashes (NEVER live mutable files in exe_dir), so manually upgrading both main and extra
           DLLs never causes either user file to be deleted."""
        from unittest import mock
        import ds4_opti

        settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft"}

        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4 = os.path.join(tmp, "fsr4")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI_PR3")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n"
                        b"[Plugins]\r\nLoadAsiPlugins=auto\r\n")
            f1 = os.path.join(fsr4, "amdxcffx64.dll")
            f2 = os.path.join(fsr4, "amdvkffx64.dll")
            write_bytes(f1, b"DX12_INSTALL_BYTES")
            write_bytes(f2, b"VK_INSTALL_BYTES")

            # ---- 1. Legacy OptiPatcher migration preserves pre-existing user OptiScaler/plugins/OptiPatcher.asi ----
            g1 = os.path.join(tmp, "g_op_mig")
            write_bytes(os.path.join(g1, "Game.exe"), b"MZ")
            ds4_opti.install(g1, "Game.exe", pkg, [f1], settings)
            old_op = os.path.join(g1, ds4_opti.OLD_OPTIPATCHER_REL)
            new_op = os.path.join(g1, ds4_opti.OPTIPATCHER_REL)
            write_bytes(old_op, b"OLD_PLUGIN_OPTIPATCHER")
            write_bytes(new_op, b"USER_PREEXISTING_OPTIPATCHER")
            mf1 = ds4_opti.load_manifest(g1)
            mf1["created"].append(ds4_opti.OLD_OPTIPATCHER_REL)
            ds4_opti._save(os.path.join(g1, ds4_opti.META), mf1)

            self.assertTrue(ds4_opti.move_old_optipatcher(g1))
            self.assertFalse(os.path.exists(old_op))
            self.assertEqual(read_bytes(new_op), b"OLD_PLUGIN_OPTIPATCHER")
            bk_new_op = os.path.join(g1, ds4_opti.META, "backup", ds4_opti.OPTIPATCHER_REL)
            self.assertEqual(read_bytes(bk_new_op), b"USER_PREEXISTING_OPTIPATCHER")
            # Uninstall restores user's original OptiScaler/plugins/OptiPatcher.asi byte-for-byte!
            ds4_opti.uninstall(g1)
            self.assertEqual(read_bytes(new_op), b"USER_PREEXISTING_OPTIPATCHER")
            self.assertFalse(os.path.exists(os.path.join(g1, ds4_opti.META)))

            # Also verify migration when old location ALSO had a user backup
            g1b = os.path.join(tmp, "g_op_mig_oldbk")
            write_bytes(os.path.join(g1b, "Game.exe"), b"MZ")
            ds4_opti.install(g1b, "Game.exe", pkg, [f1], settings)
            old_op_b = os.path.join(g1b, ds4_opti.OLD_OPTIPATCHER_REL)
            new_op_b = os.path.join(g1b, ds4_opti.OPTIPATCHER_REL)
            bk_old_b = os.path.join(g1b, ds4_opti.META, "backup", ds4_opti.OLD_OPTIPATCHER_REL)
            write_bytes(old_op_b, b"OLD_PLUGIN_OP_B")
            write_bytes(bk_old_b, b"USER_OLD_LOC_OP_B")
            write_bytes(new_op_b, b"USER_NEW_LOC_OP_B")
            mf1b = ds4_opti.load_manifest(g1b)
            mf1b["created"].append(ds4_opti.OLD_OPTIPATCHER_REL)
            mf1b["backups"].append(ds4_opti.OLD_OPTIPATCHER_REL)
            ds4_opti._save(os.path.join(g1b, ds4_opti.META), mf1b)
            self.assertTrue(ds4_opti.move_old_optipatcher(g1b))
            self.assertEqual(read_bytes(old_op_b), b"USER_OLD_LOC_OP_B")
            self.assertEqual(read_bytes(new_op_b), b"OLD_PLUGIN_OP_B")
            ds4_opti.uninstall(g1b)
            self.assertEqual(read_bytes(old_op_b), b"USER_OLD_LOC_OP_B")
            self.assertEqual(read_bytes(new_op_b), b"USER_NEW_LOC_OP_B")

            # ---- 2. Unity Bridge stale leftover backup refreshed with user's latest edit on re-enable ----
            g2 = os.path.join(tmp, "g_ub_stale")
            ub_asi = os.path.join(tmp, "ub.asi")
            ub_ini = os.path.join(tmp, "ub.ini")
            write_bytes(ub_asi, b"MZ_UB_ASI")
            write_bytes(ub_ini, b"[Plugin.UnityUpscalerBridge]\r\nForceTaa=false\r\n")
            write_bytes(os.path.join(g2, "Game.exe"), b"MZ")
            user_ini = os.path.join(g2, ds4_opti.UNITY_BRIDGE_INI_REL)
            v1_bytes = b"[Plugin.UnityUpscalerBridge]\r\nNote=original\r\nForceTaa=false\r\n"
            v2_bytes = b"[Plugin.UnityUpscalerBridge]\r\nNote=user change after disabling\r\nForceTaa=false\r\n"
            write_bytes(user_ini, v1_bytes)
            ds4_opti.install(g2, "Game.exe", pkg, [f1], settings)
            ds4_opti.add_unity_bridge(g2, ub_asi, ub_ini, "v0.5.2", force_taa=True)

            bk_ini = os.path.join(g2, ds4_opti.META, "backup", ds4_opti.UNITY_BRIDGE_INI_REL)
            real_rm = os.remove

            def fail_bk_del(path, *a, **kw):
                if os.path.normpath(path) == os.path.normpath(bk_ini):
                    raise PermissionError(13, "denied", path)
                return real_rm(path, *a, **kw)

            with mock.patch("os.remove", side_effect=fail_bk_del):
                self.assertTrue(ds4_opti.remove_unity_bridge(g2))
            self.assertEqual(read_bytes(user_ini), v1_bytes)
            self.assertTrue(os.path.isfile(bk_ini))  # Stale leftover backup remains on disk

            # User modifies their config after disabling
            write_bytes(user_ini, v2_bytes)
            # Re-enable and disable again -> MUST preserve v2_bytes (NOT stale v1_bytes)!
            self.assertTrue(ds4_opti.add_unity_bridge(g2, ub_asi, ub_ini, "v0.5.2", force_taa=True))
            self.assertEqual(read_bytes(bk_ini), v2_bytes)
            self.assertTrue(ds4_opti.remove_unity_bridge(g2))
            self.assertEqual(read_bytes(user_ini), v2_bytes)

            # Bonus path: stale leftover backup remains, user edits config, then runs direct full uninstall()
            self.assertTrue(ds4_opti.add_unity_bridge(g2, ub_asi, ub_ini, "v0.5.2", force_taa=True))
            with mock.patch("os.remove", side_effect=fail_bk_del):
                self.assertTrue(ds4_opti.remove_unity_bridge(g2))
            v3_bytes = b"[Plugin.UnityUpscalerBridge]\r\nNote=edited before full uninstall\r\nForceTaa=false\r\n"
            write_bytes(user_ini, v3_bytes)
            ds4_opti.uninstall(g2)
            self.assertEqual(read_bytes(user_ini), v3_bytes)
            self.assertFalse(os.path.exists(os.path.join(g2, ds4_opti.META)))

            # ---- 3. Legacy extra DLL ownership MUST NOT trust live mutable game-dir DLLs ----
            gr = os.path.join(tmp, "g_extra_root")
            g3 = os.path.join(gr, "Binaries", "Win64")
            sub3 = os.path.join(gr, "Launcher")
            write_bytes(os.path.join(g3, "Game.exe"), b"MZ")
            os.makedirs(sub3, exist_ok=True)
            ds4_opti.install(g3, "Game.exe", pkg, [f1, f2], settings)
            main_vk = os.path.join(g3, ds4_opti.SUBFOLDER, "amdvkffx64.dll")
            extra_vk = os.path.join(sub3, ds4_opti.SUBFOLDER, "amdvkffx64.dll")

            # User manually upgrades BOTH main and extra DLL to identical custom bytes
            upgraded = b"USER_MANUALLY_UPGRADED_AMDVK_V42"
            write_bytes(main_vk, upgraded)
            write_bytes(extra_vk, upgraded)
            mf3 = ds4_opti.load_manifest(g3)
            mf3["extra"] = [extra_vk]  # historical string-only format
            ds4_opti._save(os.path.join(g3, ds4_opti.META), mf3)

            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g3, install_dir=gr)
            self.assertEqual(read_bytes(main_vk), upgraded)
            self.assertEqual(read_bytes(extra_vk), upgraded)
            self.assertTrue(os.path.isfile(os.path.join(g3, ds4_opti.META, "manifest.json")))

            # Same test on a true pre-Pr3 historical manifest WITHOUT fsr4_hashes at all!
            mf3.pop("fsr4_hashes", None)
            ds4_opti._save(os.path.join(g3, ds4_opti.META), mf3)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g3, install_dir=gr)
            self.assertEqual(read_bytes(main_vk), upgraded)
            self.assertEqual(read_bytes(extra_vk), upgraded)

            # Conversely, when both main and extra AMD DLLs match explicit trusted digests (e.g. official ds4_assets.FSR4_FILES), it cleans cleanly
            main_dx = os.path.join(g3, ds4_opti.SUBFOLDER, "amdxcffx64.dll")
            ds4_opti.uninstall(
                g3, install_dir=gr,
                trusted_hashes={
                    "amdxcffx64.dll": [ds4_opti._sha256_regular_file(main_dx)],
                    "amdvkffx64.dll": [ds4_opti._sha256_regular_file(extra_vk)],
                },
            )
            self.assertFalse(os.path.exists(extra_vk))
            self.assertFalse(os.path.exists(main_dx))
            self.assertFalse(os.path.exists(os.path.join(g3, ds4_opti.META)))

    def test_33_online_advisory_souls_and_vac_rules(self):
        """Dark Souls trilogy suppresses misleading NO_UPSCALER_TIP and warns about server-side softban (zh & en),
        VAC list blocks tf_win64.exe/tf.exe/left4dead2.exe, and frontend dist includes the general online warning."""
        import ds4_i18n
        import ds4_opti

        orig_lang = ds4_i18n.get_lang()
        try:
            for exe, title in (
                ("DarkSoulsRemastered.exe", "DARK SOULS: REMASTERED"),
                ("DarkSoulsII.exe", "DARK SOULS II"),
                ("DarkSoulsIII.exe", "DARK SOULS III"),
            ):
                ds4_i18n.set_lang("zh")
                self.assertEqual(ds4_opti.not_working(exe), "")
                zh_vanilla = ds4_opti.tips(exe, [], title)
                self.assertIn("离线模式", zh_vanilla)
                self.assertIn("软封", zh_vanilla)
                self.assertIn("Gamescope FSR 1", zh_vanilla)
                self.assertNotIn(ds4_opti.NO_UPSCALER_TIP, zh_vanilla)
                self.assertEqual(zh_vanilla.count("软封"), 1)

                zh_mod = ds4_opti.tips(exe.upper(), ["DLSS"], title)
                self.assertIn("离线模式", zh_mod)
                self.assertIn("winmm.dll", zh_mod)
                self.assertNotIn("Gamescope FSR 1", zh_mod)

                ds4_i18n.set_lang("en")
                en_vanilla = ds4_opti.tips(exe, [], title)
                self.assertIn("offline mode", en_vanilla)
                self.assertIn("softban", en_vanilla)
                self.assertIn("Gamescope FSR 1", en_vanilla)
                self.assertNotIn(ds4_opti.NO_UPSCALER_TIP_EN, en_vanilla)
                self.assertEqual(en_vanilla.lower().count("softban"), 1)

                en_mod = ds4_opti.tips(exe.lower(), ["DLSS"], title)
                self.assertIn("offline mode", en_mod)
                self.assertIn("winmm.dll", en_mod)
                self.assertNotIn("Gamescope FSR 1", en_mod)
        finally:
            ds4_i18n.set_lang(orig_lang)

        # VAC auto-blocking for tf_win64.exe, tf.exe, and left4dead2.exe
        with tempfile.TemporaryDirectory() as tmp:
            for exe in ("tf_win64.exe", "tf.exe", "left4dead2.exe"):
                gdir = os.path.join(tmp, exe[:-4])
                write_bytes(os.path.join(gdir, exe), b"MZ" + b"\x00" * 64)
                info = ds4_opti.analyze(gdir)
                self.assertIsNotNone(info)
                self.assertEqual(info["anticheat"], "Valve Anti-Cheat")

        # Built frontend dist/index.js carries the bilingual general online/multiplayer anti-cheat reminder
        with open(os.path.join(BUILD_DIR, "dist", "index.js"), encoding="utf-8") as f:
            dist_js = f.read()
        self.assertIn("联机/多人游戏存在反作弊封号风险", dist_js)
        self.assertIn("Online/multiplayer games risk anti-cheat bans", dist_js)

    def test_34_v311_pr5_redteam_remediation(self):
        """Consolidated regression test covering all 5 red-team remediation blocks (Blocks 1-5):
        - Block 1: UTF-16LE UE Engine.ini lossless round-trip, duplicate section/key handling, legacy path traversal block
        - Block 2: Quoted %command% & escaped quotes launch-arg safety, UltraTears sibling isolation, binary VDF 0x07
        - Block 3: pending_uninstall state-machine protection, 4 safety gates in set_target_exe, disable_game clearing
                   stale pending_launch_sync, nested legacy manifest, update_components cancel reset
        - Block 4: Single-pass _import_local_fsr4 + SHA-256 verification, O(N) Wiki parser ReDoS guard, ZIP symlink/
                   zlib.error wrapping, dk_update variant & clash checks, dk_net.check_url whitespace/port rejection
        - Block 5: Non-blocking download_assets, staged enable_game & set_launch_arg retry/confirm, frontend dist/index.js
                   CheckPage conflict/override/rollback markers"""
        import io
        import stat
        import time
        import zipfile
        import dk_net
        import dk_update
        import ds4_assets
        import ds4_compat
        import ds4_games
        import ds4_legacy
        import ds4_native_vk
        import ds4_opti
        import main

        with tempfile.TemporaryDirectory() as tmp:
            # 1) Block 1: UTF-16LE Engine.ini + duplicate section/keys round-trip
            ue_ini = os.path.join(tmp, "Engine.ini")
            bk_dir = os.path.join(tmp, "ue_bk")
            orig_text = (
                "[/Script/Engine.RendererSettings]\r\n"
                "r.NGX.DLSS.DilateMotionVectors=1\r\n"
                "[/Script/Engine.RendererSettings]\r\n"
                "r.NGX.DLSS.DilateMotionVectors=1\r\n"
            )
            orig_bytes = orig_text.encode("utf-16")
            write_bytes(ue_ini, orig_bytes)
            recs = ds4_opti.apply_ue_dx11_fix([ue_ini], bk_dir)
            patched_bytes = read_bytes(ue_ini)
            self.assertTrue(patched_bytes.startswith(b"\xff\xfe") or patched_bytes.startswith(b"\xfe\xff"))
            patched_text = patched_bytes.decode("utf-16")
            self.assertNotIn("DilateMotionVectors=1", patched_text)
            self.assertEqual(patched_text.count("DilateMotionVectors=0"), 2)
            res = ds4_opti.restore_ue_dx11_fix(recs)
            self.assertEqual(res["remaining"], [])
            self.assertEqual(read_bytes(ue_ini), orig_bytes)

            # Block 1: legacy manifest rejects ../ path traversal
            bad_leg = os.path.join(tmp, "bad_legacy.json")
            write_bytes(bad_leg, json.dumps({
                "123": {"target_dir": tmp, "files": {"../victim.txt": "0" * 64},
                        "launch_original": "", "launch_applied": ""}
            }).encode("utf-8"))
            lm = ds4_legacy.Manifest(bad_leg)
            self.assertTrue(lm.problem)
            self.assertEqual(lm.entries, {})

            # 2) Block 2: Quoted %command% & -dx11 inside CheatDeck path preserved; UltraTears doesn't hijack siblings
            cd_opts = 'PROTON_REMOTE_DEBUG_CMD="/home/deck/My %command% -dx11 /cheat.exe" %command% -dx11'
            after_dx12, removed = ds4_opti.with_argument_diff(cd_opts, "-dx12", replace_conflicts=True)
            self.assertIn('"/home/deck/My %command% -dx11 /cheat.exe"', after_dx12)
            self.assertTrue(after_dx12.endswith("%command% -dx12"))
            self.assertEqual(removed, ["-dx11"])

            apps_dir = os.path.join(tmp, "Applications")
            os.makedirs(apps_dir, exist_ok=True)
            write_bytes(os.path.join(apps_dir, "ultratears"), b"\x7fELF" + b"\x00" * 64)
            heroic = os.path.join(apps_dir, "Heroic.AppImage")
            write_bytes(heroic, b"\x7fELF" + b"\x00" * 64)
            self.assertIsNone(ds4_native_vk.analyze(heroic, "Heroic Games Launcher"))

            # Binary VDF uint64 (0x07) does not discard shortcut
            vdf = (b"\x00shortcuts\x00\x000\x00"
                   b"\x07BigField\x00" + (123456789).to_bytes(8, "little") +
                   b"\x01AppName\x00MyGame\x00\x01Exe\x00\"/tmp/game.exe\"\x00\x08\x08\x08")
            parsed, _ = ds4_games._binary_map(vdf, 0)
            self.assertEqual(parsed["shortcuts"]["0"]["appname"], "MyGame")

            # 3) Block 4: Wiki ReDoS O(N), ZIP symlink refusal, dk_update variant & clash, dk_net.check_url
            t0 = time.perf_counter()
            ds4_compat.extract_meta("for linux " * 12000)
            self.assertLess(time.perf_counter() - t0, 0.25)

            rf_zip = os.path.join(tmp, "rf.zip")
            with zipfile.ZipFile(rf_zip, "w") as zf:
                zi = zipfile.ZipInfo("dinput8.dll")
                zi.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(zi, b"/etc/passwd")
                zf.writestr("sub/dinput8.dll", b"MZ_GOOD_REF")
            rf_out = os.path.join(tmp, "dinput8.dll")
            ds4_assets._extract_reframework(rf_zip, rf_out)
            self.assertEqual(read_bytes(rf_out), b"MZ_GOOD_REF")

            up = dk_update.Updates(repo="a/b", folder="DeckScale4", asset_prefix="DeckScale4",
                                   variant="lite", plugin_name="DeckScale 4", package_name="deckscale4",
                                   current="3.1.1", home=tmp, flags=[])
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("DeckScale4/main.py", b"x=1\n")
                zf.writestr("DeckScale4/dist/index.js", b"export default {};\n")
                zf.writestr("DeckScale4/plugin.json", json.dumps({
                    "name": "DeckScale 4", "main": "main.py", "bin": "dist/index.js", "version": "3.1.2", "flags": []
                }))
                zf.writestr("DeckScale4/package.json", json.dumps({"name": "deckscale4", "version": "3.1.2"}))
            with self.assertRaises(dk_update.UpdateError):
                up.validate(buf.getvalue(), "3.1.2")

            for bad_u in (" https://github.com/a", "https://github.com:/a", "https://github.com:0443/a"):
                with self.assertRaises(dk_net.NetError):
                    dk_net.check_url(bad_u, {"github.com"})

            # 4) Block 3 & Block 5: non-blocking download_assets, staged enable_game & set_launch_arg, pending_uninstall
            fake_decky = make_fake_decky(tmp)
            orig_decky = main.decky
            main.decky = fake_decky
            try:
                rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
                opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_pr5")
                write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
                write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                            b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
                write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_pr5")
                steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
                gdir = os.path.join(steam_apps, "common", "Pr5Game")
                write_bytes(os.path.join(gdir, "Game.exe"), b"MZ" + b"\x00" * 128)
                write_bytes(os.path.join(gdir, "nvngx_dlss.dll"), b"MZ")
                write_bytes(os.path.join(gdir, "NW", "re4.exe"), b"MZ" + b"\x00" * 128)
                write_bytes(os.path.join(steam_apps, "appmanifest_998877.acf"),
                            b'"AppState" { "appid" "998877" "name" "Pr5Game" "installdir" "Pr5Game" }')

                async def run_pr5():
                    p = main.Plugin()
                    await p._main()
                    await p._scan_task

                    # Non-blocking download_assets returns running immediately
                    started_ev = asyncio.Event()
                    release_ev = threading.Event()

                    def slow_fetch(*a, **kw):
                        started_ev.set()
                        release_ev.wait(2.0)

                    with _mock.patch.object(ds4_assets, "fetch", side_effect=slow_fetch):
                        dl_r = await p.download_assets()
                        self.assertTrue(dl_r["ok"])
                        self.assertEqual(dl_r["state"]["download"]["state"], "running")
                        release_ev.set()
                        if p._download_task:
                            await p._download_task

                    # Safety gate in set_target_exe refuses re4.exe
                    bad_sw = await p.set_target_exe(998877, "NW/re4.exe", "%command%")
                    self.assertFalse(bad_sw["ok"])

                    # Staged enable_game + retry_launch_sync preserves later -windowed edit
                    en = await p.enable_game(998877, "%command%")
                    self.assertTrue(en["ok"] and en["pending_confirm"])
                    rr_en = await p.retry_launch_sync(998877, "%command% -windowed")
                    self.assertIn("dxgi=n,b", rr_en["launch_options"])
                    self.assertIn("-windowed", rr_en["launch_options"])
                    self.assertTrue((await p.confirm_launch_options(998877, rr_en["launch_options"]))["ok"])

                    # Staged set_launch_arg does NOT mutate added_args on save failure, and retry merges cleanly
                    la = await p.set_launch_arg(998877, "-dx12", True, rr_en["launch_options"])
                    self.assertTrue(la["ok"] and la["pending_confirm"])
                    self.assertEqual(p.registry["998877"]["added_args"], [])
                    rr_la = await p.retry_launch_sync(998877, rr_en["launch_options"] + " -fullscreen")
                    self.assertIn("-dx12", rr_la["launch_options"])
                    self.assertIn("-fullscreen", rr_la["launch_options"])
                    self.assertTrue((await p.confirm_launch_options(998877, rr_la["launch_options"]))["ok"])
                    self.assertEqual(p.registry["998877"]["added_args"], ["-dx12"])

                    # disable_game clears pending_launch_sync & pending_uninstall blocks session/mutation
                    p.registry["998877"]["pending_launch_sync"] = True
                    dis = await p.disable_game(998877, rr_la["launch_options"])
                    self.assertTrue(dis["ok"] and dis["pending_confirm"])
                    self.assertFalse(p.registry["998877"].get("pending_launch_sync"))
                    self.assertFalse((await p.set_launch_arg(998877, "-dx11", True, rr_la["launch_options"]))["ok"])
                    self.assertFalse((await p.session_ended(998877, rr_la["launch_options"]))["managed"])
                    self.assertTrue((await p.confirm_disable_game(998877, dis["launch_options"]))["ok"])
                    await p._unload()

                with fake_fsr4_cache(rt):
                    asyncio.run(run_pr5())
            finally:
                main.decky = orig_decky

        # 5) Frontend bundle carries Block 5 fixes (CONFLICT_RE /, pending_uninstall guard, confirmLaunchOptions)
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        for marker in ("chkPendingUninstall", "正在等待完成卸载清理", "confirm_launch_options", "stateRefreshListeners"):
            self.assertIn(marker, bundle, f"Missing Block 5 frontend marker: {marker}")

    def test_35_v311_pr6_redteam_remediation(self):
        """Consolidated regression test covering all 4 Pr6 red-team remediation blocks (1 P0 + 12 P1 + 23 P2)."""
        import ds4_assets
        import ds4_compat
        import ds4_native_vk
        import ds4_opti
        import ds4_watch
        import dk_net
        import main
        from unittest import mock as _mock

        with tempfile.TemporaryDirectory() as tmp:
            # Block 1: BOM-less UTF-16LE/BE Engine.ini lossless round-trip + lowercase optiscaler.ini canonicalization
            ue_le = os.path.join(tmp, "Engine_le.ini")
            orig_le = "[/Script/Engine.RendererSettings]\r\nr.ScreenPercentage=100\r\n; 中文\r\n".encode("utf-16-le")
            write_bytes(ue_le, orig_le)
            recs_le = ds4_opti.apply_ue_dx11_fix([ue_le], os.path.join(tmp, "ue_bk_le"))
            self.assertIn("DilateMotionVectors=0", read_bytes(ue_le).decode("utf-16-le"))
            res_le = ds4_opti.restore_ue_dx11_fix(recs_le)
            self.assertEqual(res_le["remaining"], [])
            self.assertEqual(read_bytes(ue_le), orig_le)

            # Block 2: Launch-option parsing (export+;, missing %command%, non-native b,n, adjacent ;WINEDLLOVERRIDES=)
            self.assertEqual(
                ds4_opti.with_override('export WINEDLLOVERRIDES="dinput8=n,b"; %command%', "dxgi.dll"),
                'export WINEDLLOVERRIDES="dinput8=n,b;dxgi=n,b"; %command%',
            )
            self.assertEqual(
                ds4_opti.without_override('export WINEDLLOVERRIDES="dxgi=n,b"; %command%', "dxgi.dll"),
                "",
            )
            self.assertEqual(
                ds4_opti.without_override('export WINEDLLOVERRIDES="dxgi=n,b" FOO=1; %command%', "dxgi.dll"),
                "export FOO=1; %command%",
            )
            self.assertFalse(ds4_opti.has_override("WINEDLLOVERRIDES=dxgi=n,b", "dxgi.dll"))
            self.assertIn("%command%", ds4_opti.with_override("WINEDLLOVERRIDES=dinput8=n,b", "dxgi.dll"))
            self.assertTrue(ds4_opti.has_non_native_override("WINEDLLOVERRIDES=dxgi=b,n %command%", "dxgi.dll"))
            self.assertFalse(ds4_opti.has_non_native_override("WINEDLLOVERRIDES=dxgi=n,b", "dxgi.dll"))
            self.assertTrue(ds4_opti.has_override('WINEDLLOVERRIDES="a=b";WINEDLLOVERRIDES=dxgi=n,b %command%', "dxgi.dll"))
            self.assertEqual(
                ds4_opti.without_override("WINEDLLOVERRIDES=dxgi=n,b %command%", "dxgi.dll", original="   "),
                "",
            )
            # Block 2: lite_ran excludes FFX_API_RETURN_ERROR
            err_log = (
                "Created driver upscaler context\n"
                "Created driver upscaler context result: FFX_API_RETURN_ERROR\n"
                "FfxFsr4ContextCreate failed\n"
            )
            self.assertFalse(ds4_opti.lite_ran(err_log))

            # Block 3: dk_net IPv6 malformed URL -> NetError, ds4_compat Run in DX12, newest_* None/traversal guard
            with self.assertRaises(dk_net.NetError):
                dk_net.check_url("https://[invalid-ipv6/file", {"github.com"})
            self.assertEqual(ds4_compat.extract_meta("DX11 and DX12 both supported. Run in DX12.").get("dx12"), "settings")
            self.assertIsNone(ds4_assets.newest_nightly([{
                "draft": False,
                "assets": [{
                    "name": "OptiScaler_v10_20270101.7z",
                    "browser_download_url": "https://github.com/optiscaler/OptiScaler-nightly/releases/download/n/../evil.7z",
                    "size": 70000000, "state": "uploaded", "created_at": None, "digest": "sha256:" + "a" * 64,
                }],
            }]))
            self.assertIn("设置", ds4_opti.LINUX_BUILD)
            self.assertNotIn("更多", ds4_opti.LINUX_BUILD)

            # Block 2 + Block 4: P0-1 set_launch_arg preserves active enable pending_launch_sync, P1-8/P1-9, P1-10, P1-12
            fake_decky = make_fake_decky(tmp)
            orig_decky = main.decky
            main.decky = fake_decky
            try:
                rt = fake_decky.DECKY_PLUGIN_RUNTIME_DIR
                opti_dir = os.path.join(rt, "optiscaler", "OptiScaler_v10_pr6")
                write_bytes(os.path.join(opti_dir, "OptiScaler.dll"), b"MZ_OPTI")
                write_bytes(os.path.join(opti_dir, "OptiScaler.ini"),
                            b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
                write_bytes(os.path.join(rt, "optiscaler", "latest.txt"), b"OptiScaler_v10_pr6")
                steam_apps = os.path.join(fake_decky.DECKY_USER_HOME, ".local", "share", "Steam", "steamapps")
                pw_dir = os.path.join(steam_apps, "common", "Palworld")
                write_bytes(os.path.join(pw_dir, "Palworld-Win64-Shipping.exe"), b"MZ" + b"\x00" * 128)
                write_bytes(os.path.join(pw_dir, "nvngx_dlss.dll"), b"MZ")
                write_bytes(os.path.join(steam_apps, "appmanifest_1623730.acf"),
                            b'"AppState" { "appid" "1623730" "name" "Palworld" "installdir" "Palworld" }')

                async def run_pr6():
                    p = main.Plugin()
                    await p._main()
                    await p._scan_task

                    # P1-12: set_ue_dx11_fix(True) refuses uninstalled game
                    ue_uninst = await p.set_ue_dx11_fix(1623730, True)
                    self.assertFalse(ue_uninst["ok"])

                    # P0-1 + P1-9: enable_game fails save -> set_launch_arg & retry_launch_sync preserve WINEDLLOVERRIDES & -dx12
                    en = await p.enable_game(1623730, "%command% -dx11")
                    self.assertTrue(en["ok"] and en["pending_confirm"])
                    self.assertIn("dxgi=n,b", en["launch_options"])
                    self.assertIn("-dx12", en["launch_options"])
                    # Simulate retry_launch_sync while Steam still has -dx11 -> must replace -dx11 with required -dx12!
                    rr = await p.retry_launch_sync(1623730, "%command% -dx11")
                    self.assertTrue(rr["ok"])
                    self.assertIn("dxgi=n,b", rr["launch_options"])
                    self.assertIn("-dx12", rr["launch_options"])
                    self.assertNotIn("-dx11", rr["launch_options"])
                    # Simulate user calling set_launch_arg('-force-d3d12', True) before enable sync confirmed -> preserves WINEDLLOVERRIDES!
                    la = await p.set_launch_arg(1623730, "-force-d3d12", True, "%command% -dx11")
                    self.assertTrue(la["ok"] and la["pending_confirm"])
                    self.assertIn("dxgi=n,b", la["launch_options"])
                    self.assertIn("-force-d3d12", la["launch_options"])
                    self.assertEqual(p.registry["1623730"].get("pending_launch_reason"), "enable")
                    self.assertTrue((await p.confirm_launch_options(1623730, la["launch_options"]))["ok"])

                    # P1-8: set_launch_arg no-op clears stale pending_launch_sync
                    la2 = await p.set_launch_arg(1623730, "-dx12", True, la["launch_options"])
                    self.assertTrue(la2["ok"] and la2["pending_confirm"])
                    la_noop = await p.set_launch_arg(1623730, "-dx12", False, la["launch_options"])
                    self.assertTrue(la_noop["ok"] and not la_noop.get("pending_confirm"))
                    self.assertFalse(p.registry["1623730"].get("pending_launch_sync"))

                    # P1-10 + T3-P2-2: native_vk pending_uninstall exposed in _diagnose & _view
                    p.registry["999001"] = {
                        "mode": "native_vk", "exe_dir": tmp, "exe_name": "game.x86_64",
                        "verdict": "lite", "pending_uninstall": True, "native_env_var": "FSR4_UP",
                    }
                    p.games.append({
                        "appid": 999001, "name": "NativeTest", "mode": "native_vk",
                        "exe_dir": tmp, "exe_name": "game.x86_64", "upscalers": [],
                        "native_profile": "vk", "native_deploy": "env", "native_env_var": "FSR4_UP",
                    })
                    d_nat = p._diagnose(999001)
                    self.assertEqual(d_nat["appid"], 999001)
                    self.assertTrue(d_nat["pending_uninstall"])
                    self.assertEqual(p._view(p.games[-1])["verdict"], "pending_uninstall")
                    await p._unload()

                with fake_fsr4_cache(rt):
                    asyncio.run(run_pr6())
            finally:
                main.decky = orig_decky

        # Frontend bundle contains Pr6 Block 4 markers
        bundle = read_text(os.path.join(BUILD_DIR, "dist", "index.js"))
        for marker in ("Pending cleanup", "待清理", "hasWineDllOverride", "hasNativeEnvVar"):
            self.assertIn(marker, bundle, f"Missing Pr6 frontend marker: {marker}")

    def test_36_v311_pr7_main_dir_fsr4_dll_protection(self):
        """Regression suite verifying unified main-dir & extra-dir AMD FSR 4 DLL ownership protection on uninstall:
        1) Manually replacing main-dir amdxcffx64.dll or amdvkffx64.dll (individually or both) preserves user DLLs,
           keeps setup metadata/files intact, and raises an explicit InstallError naming the preserved file(s).
        2) After user moves/removes the custom DLL (or restores original), retrying uninstall succeeds cleanly.
        3) Pre-existing user AMD DLL backed up at install time and later upgraded to a 3rd version is NOT overwritten
           by the stale backup on uninstall; unmodified installs & rollback retries restore the backup cleanly.
        4) Legacy manifests without fsr4_hashes verify main-dir AMD DLLs via authoritative trusted digests only.
        5) repair() refreshes manifest['fsr4_hashes'] when restoring a missing AMD DLL."""
        import ds4_opti

        settings = {"watermark": False, "overlay": False, "overlay_size": "large", "overlay_pos": "topleft"}
        with tempfile.TemporaryDirectory() as tmp:
            pkg = os.path.join(tmp, "pkg")
            fsr4 = os.path.join(tmp, "fsr4")
            write_bytes(os.path.join(pkg, "OptiScaler.dll"), b"MZ_OPTI_PR7")
            write_bytes(os.path.join(pkg, "OptiScaler.ini"),
                        b"[Upscalers]\r\nDx12Upscaler=auto\r\n[FSR]\r\nFsr4GpuSupport=auto\r\nFsr4Model=auto\r\n")
            f_dx = os.path.join(fsr4, "amdxcffx64.dll")
            f_vk = os.path.join(fsr4, "amdvkffx64.dll")
            write_bytes(f_dx, b"AMD_DX12_INSTALLED_412")
            write_bytes(f_vk, b"AMD_VK_INSTALLED_412")

            # 1a. Manually replacing main-dir amdxcffx64.dll preserves file & aborts uninstall cleanly
            g1 = os.path.join(tmp, "g_dx")
            write_bytes(os.path.join(g1, "Game.exe"), b"MZ")
            ds4_opti.install(g1, "Game.exe", pkg, [f_dx, f_vk], settings)
            p_dx = os.path.join(g1, ds4_opti.SUBFOLDER, "amdxcffx64.dll")
            p_vk = os.path.join(g1, ds4_opti.SUBFOLDER, "amdvkffx64.dll")
            user_dx = b"USER_UPGRADED_AMDXCFFX64_CUSTOM"
            write_bytes(p_dx, user_dx)
            with self.assertRaises(ds4_opti.InstallError) as ctx1:
                ds4_opti.uninstall(g1)
            self.assertIn("amdxcffx64.dll", str(ctx1.exception))
            self.assertEqual(read_bytes(p_dx), user_dx)
            self.assertEqual(read_bytes(p_vk), b"AMD_VK_INSTALLED_412")
            self.assertTrue(os.path.isfile(os.path.join(g1, "dxgi.dll")))
            self.assertTrue(os.path.isfile(os.path.join(g1, ds4_opti.META, "manifest.json")))
            # User moves custom DLL aside and retries -> uninstall completes cleanly
            os.remove(p_dx)
            ds4_opti.uninstall(g1)
            self.assertFalse(os.path.exists(p_vk))
            self.assertFalse(os.path.exists(os.path.join(g1, "dxgi.dll")))
            self.assertFalse(os.path.exists(os.path.join(g1, ds4_opti.META)))

            # 1b. Manually replacing main-dir amdvkffx64.dll preserves file & aborts uninstall cleanly
            g2 = os.path.join(tmp, "g_vk")
            write_bytes(os.path.join(g2, "Game.exe"), b"MZ")
            ds4_opti.install(g2, "Game.exe", pkg, [f_dx, f_vk], settings)
            p_dx2 = os.path.join(g2, ds4_opti.SUBFOLDER, "amdxcffx64.dll")
            p_vk2 = os.path.join(g2, ds4_opti.SUBFOLDER, "amdvkffx64.dll")
            user_vk = b"USER_UPGRADED_AMDVKFFX64_CUSTOM"
            write_bytes(p_vk2, user_vk)
            with self.assertRaises(ds4_opti.InstallError) as ctx2:
                ds4_opti.uninstall(g2)
            self.assertIn("amdvkffx64.dll", str(ctx2.exception))
            self.assertEqual(read_bytes(p_vk2), user_vk)
            self.assertEqual(read_bytes(p_dx2), b"AMD_DX12_INSTALLED_412")
            # Replacing BOTH reports both filenames and preserves both
            write_bytes(p_dx2, user_dx)
            with self.assertRaises(ds4_opti.InstallError) as ctx_both:
                ds4_opti.uninstall(g2)
            self.assertIn("amdxcffx64.dll", str(ctx_both.exception))
            self.assertIn("amdvkffx64.dll", str(ctx_both.exception))
            self.assertEqual(read_bytes(p_dx2), user_dx)
            self.assertEqual(read_bytes(p_vk2), user_vk)

            # 2. Pre-existing user AMD DLL backed up at install, then upgraded to v3 after install -> NOT overwritten!
            g3 = os.path.join(tmp, "g_bk_upgrade")
            write_bytes(os.path.join(g3, "Game.exe"), b"MZ")
            p_dx3 = os.path.join(g3, ds4_opti.SUBFOLDER, "amdxcffx64.dll")
            orig_v1 = b"USER_ORIG_PREINSTALL_DX12_V1"
            write_bytes(p_dx3, orig_v1)
            ds4_opti.install(g3, "Game.exe", pkg, [f_dx], settings)
            # Upgrade live file to v3
            user_v3 = b"USER_UPGRADED_POSTINSTALL_DX12_V3"
            write_bytes(p_dx3, user_v3)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g3)
            self.assertEqual(read_bytes(p_dx3), user_v3)
            # Remove v3 so retry restores original pre-install v1 backup cleanly
            os.remove(p_dx3)
            ds4_opti.uninstall(g3)
            self.assertEqual(read_bytes(p_dx3), orig_v1)
            self.assertFalse(os.path.exists(os.path.join(g3, ds4_opti.META)))

            # 3. Legacy manifest without fsr4_hashes protects custom main-dir DLL unless trusted digest matches
            g4 = os.path.join(tmp, "g_legacy_no_hashes")
            write_bytes(os.path.join(g4, "Game.exe"), b"MZ")
            ds4_opti.install(g4, "Game.exe", pkg, [f_dx], settings)
            p_dx4 = os.path.join(g4, ds4_opti.SUBFOLDER, "amdxcffx64.dll")
            mf4 = ds4_opti.load_manifest(g4)
            mf4.pop("fsr4_hashes", None)
            ds4_opti._save(os.path.join(g4, ds4_opti.META), mf4)
            write_bytes(p_dx4, user_dx)
            with self.assertRaises(ds4_opti.InstallError):
                ds4_opti.uninstall(g4)
            self.assertEqual(read_bytes(p_dx4), user_dx)
            # Matching trusted hash allows uninstall
            ds4_opti.uninstall(g4, trusted_hashes={"amdxcffx64.dll": [ds4_opti._sha256_regular_file(p_dx4)]})
            self.assertFalse(os.path.exists(p_dx4))

            # 4. repair() refreshes manifest['fsr4_hashes'] when restoring a missing AMD DLL
            g5 = os.path.join(tmp, "g_repair_hash")
            write_bytes(os.path.join(g5, "Game.exe"), b"MZ")
            ds4_opti.install(g5, "Game.exe", pkg, [f_dx], settings)
            p_dx5 = os.path.join(g5, ds4_opti.SUBFOLDER, "amdxcffx64.dll")
            os.remove(p_dx5)
            f_dx_new = os.path.join(fsr4, "new_cache", "amdxcffx64.dll")
            write_bytes(f_dx_new, b"AMD_DX12_REPAIRED_NEW_BYTES")
            put_back = ds4_opti.repair(g5, pkg, [f_dx_new], settings)
            self.assertTrue(any("amdxcffx64.dll" in r.lower() for r in put_back))
            # Unmodified repaired DLL uninstalls cleanly because repair updated fsr4_hashes!
            ds4_opti.uninstall(g5)
            self.assertFalse(os.path.exists(p_dx5))
            self.assertFalse(os.path.exists(os.path.join(g5, ds4_opti.META)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
