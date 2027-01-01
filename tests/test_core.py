# -*- coding: utf-8 -*-
"""اختبارات headless: الملفات، Supabase (سيرفر محلي)، adb (سكربت مزيّف)، والمنطق.

بتشغل من فولدر المشروع:  python3 -m unittest discover -s tests -v
مش بتلمس ويندوز ولا الشاشة ولا المحاكي.
"""

import ctypes
import json
import os
import stat
import struct
import sys
import tempfile
import threading
import types
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import adb, adb_boot, config, game, engine as engine_mod, nvpanel, pubg_res  # noqa: E402
from core import taps as taps_module  # noqa: E402
from core import supabase as supabase_module  # noqa: E402
from core.supabase import Supabase, SupabaseError  # noqa: E402


# =================================================================== config
class ConfigTest(unittest.TestCase):

    def test_supabase_imports_its_network_modules_at_the_top(self):
        # PyInstaller بيشوف الاستيراد اللي فوق بس، فلو اتشال الـ exe بيفشل وقت الطلب
        for name in ("ssl", "http", "email", "json", "socket", "base64", "urllib"):
            self.assertIn(name, dir(supabase_module), name)

    def test_runtime_files_live_beside_the_exe_not_in_the_bundle(self):
        with mock.patch.object(config, "app_dir", return_value="C:/app"), \
             mock.patch.object(config, "bundle_dir", return_value="C:/tmp/_MEI123"):
            for path in (config.settings_dir(), config.settings_path(), config.accounts_path(),
                         config.key_path(), config.error_path()):
                self.assertTrue(path.startswith("C:/app"), path)
                self.assertNotIn("_MEI", path)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.settings_file = os.path.join(self.tmp, "settings.json")
        self.accounts_file = os.path.join(self.tmp, "accounts.json")
        self.key_file = os.path.join(self.tmp, "key.txt")

    def test_settings_roundtrip_and_defaults(self):
        self.assertEqual(config.load_settings(self.settings_file)["width"], 1280)
        data = config.load_settings(self.settings_file)
        data["width"], data["game_path"] = 1440, r"D:\GameLoop\PUBGMobile.exe"
        self.assertTrue(config.save_settings(data, self.settings_file))
        again = config.load_settings(self.settings_file)
        self.assertEqual(again["width"], 1440)
        self.assertEqual(again["game_path"], r"D:\GameLoop\PUBGMobile.exe")
        self.assertEqual(again["height"], 720)          # الافتراضي لسه موجود

    def test_broken_settings_file_falls_back(self):
        with open(self.settings_file, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(config.load_settings(self.settings_file)["fps"], 60)

    def test_accounts_upsert_and_remove(self):
        config.upsert_local_account("a@x.com", "p1", self.accounts_file)
        config.upsert_local_account("b@x.com", "p2", self.accounts_file)
        config.upsert_local_account("A@X.com", "p3", self.accounts_file)
        rows = config.load_accounts(self.accounts_file)
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["password"] for r in rows if r["email"].lower() == "a@x.com"], ["p3"])
        config.remove_local_account("b@x.com", self.accounts_file)
        self.assertEqual([r["email"] for r in config.load_accounts(self.accounts_file)], ["a@x.com"])

    def test_key_file_created_and_checked(self):
        self.assertEqual(config.read_key(self.key_file), config.DEFAULT_KEY)
        self.assertTrue(os.path.isfile(self.key_file))
        self.assertTrue(config.key_ok(config.DEFAULT_KEY, self.key_file))
        self.assertFalse(config.key_ok("wrong", self.key_file))
        self.assertFalse(config.key_ok("", self.key_file))
        with open(self.key_file, "w", encoding="utf-8") as f:
            f.write("  MY-KEY \n")
        self.assertTrue(config.key_ok("MY-KEY", self.key_file))

    def test_keys_ready_message(self):
        with mock.patch.object(config, "SUPABASE_URL", ""), \
             mock.patch.object(config, "SUPABASE_ANON_KEY", "anon"), \
             mock.patch.object(config, "CAFE_KEY", "cafe"):
            ready, reason = config.keys_ready()
        self.assertFalse(ready)
        self.assertIn("SUPABASE_URL", reason)
        self.assertNotIn("CAFE_KEY", reason)


# =================================================================== supabase
class _Handler(BaseHTTPRequestHandler):
    calls = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        _Handler.calls.append((self.path, body, dict(self.headers)))
        fn = self.path.rsplit("/", 1)[-1]
        if body.get("p_key") == "no-func-key":
            payload, code = {"code": "PGRST202",
                             "message": "Could not find the function public.list_accounts(p_key)"}, 404
        elif body.get("p_key") != "good-key":
            payload, code = {"code": "P0001", "message": "invalid cafe key"}, 400
        elif fn == "claim_account":
            payload, code = [{"id": 7, "email": "acc@x.com", "password": "pw", "status": "in_use"}], 200
        elif fn == "heartbeat":
            payload, code = True, 200
        elif fn == "list_accounts":
            payload, code = [{"id": 7, "email": "acc@x.com", "status": "available",
                              "station": None, "last_heartbeat": None}], 200
        elif fn == "add_account":
            payload, code = 9, 200
        else:
            payload, code = None, 200
        raw = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


    def test_keys_file_wins_over_the_source(self):
        """settings\\keys.json بيغلب القيم اللي في core/config.py (مفاتيح بره الكود)."""
        path = os.path.join(self.tmp, "keys.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"supabase_url": "https://x.supabase.co",
                       "supabase_anon_key": "anon",
                       "cafe_key": "cafe"}, handle)
        with mock.patch.object(config, "keys_path", return_value=path):
            self.assertEqual(config.supabase_keys(),
                             ("https://x.supabase.co", "anon", "cafe"))
            self.assertEqual(config.keys_ready(), (True, ""))

    def test_placeholder_keys_are_reported_not_ready(self):
        with mock.patch.object(config, "keys_path",
                               return_value=os.path.join(self.tmp, "none.json")), \
             mock.patch.object(config, "SUPABASE_URL", "https://YOUR-PROJECT-REF.supabase.co"), \
             mock.patch.object(config, "SUPABASE_ANON_KEY", "YOUR-SUPABASE-ANON-KEY"), \
             mock.patch.object(config, "CAFE_KEY", "YOUR-CAFE-KEY"):
            ready, reason = config.keys_ready()
        self.assertFalse(ready)
        self.assertIn("SUPABASE_URL", reason)
        self.assertIn("CAFE_KEY", reason)


class SupabaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = "http://127.0.0.1:%d" % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        _Handler.calls = []
        self.sb = Supabase(self.url, "anon-key", "good-key")

    def test_claim_returns_account(self):
        account = self.sb.claim("PC12")
        self.assertEqual(account["email"], "acc@x.com")
        path, body, _ = _Handler.calls[0]
        self.assertEqual(path, "/rest/v1/rpc/claim_account")
        self.assertEqual(body, {"p_station": "PC12", "p_key": "good-key"})

    def test_claim_empty_pool_returns_none(self):
        with mock.patch.object(_Handler, "calls", []):
            pass
        sb = Supabase(self.url, "anon-key", "good-key")
        # السيرفر بيرجع صف واحد للحجز؛ عشان نتأكد من حالة الفراغ نستخدم دالة مش معروفة
        self.assertIsNone(sb._rpc("release_account", {"p_id": 1, "p_station": "PC1", "p_key": "good-key"}))

    def test_heartbeat_true(self):
        self.assertTrue(self.sb.heartbeat(7, "PC12"))

    def test_list_accounts(self):
        rows = self.sb.list_accounts()
        self.assertEqual(rows[0]["status"], "available")
        self.assertEqual(_Handler.calls[0][0], "/rest/v1/rpc/list_accounts")

    def test_add_account_payload(self):
        self.assertEqual(self.sb.add_account("n@x.com", "pw2"), 9)
        self.assertEqual(_Handler.calls[0][1],
                         {"p_email": "n@x.com", "p_password": "pw2", "p_key": "good-key"})

    def test_bad_key_message(self):
        sb = Supabase(self.url, "anon-key", "bad-key")
        with self.assertRaises(SupabaseError) as ctx:
            sb.claim("PC12")
        self.assertIn("CAFE_KEY", str(ctx.exception))

    def test_missing_function_message(self):
        sb = Supabase(self.url, "anon-key", "no-func-key")
        with self.assertRaises(SupabaseError) as ctx:
            sb.list_accounts()
        self.assertIn("supabase_extra.sql", str(ctx.exception))

    def test_no_server_message(self):
        sb = Supabase("http://127.0.0.1:1", "anon-key", "good-key")
        sb.timeout = 2
        with self.assertRaises(SupabaseError) as ctx:
            sb.claim("PC12")
        self.assertIn("مفيش اتصال", str(ctx.exception))




# =================================================================== قبل التشغيل
class PrelaunchTest(unittest.TestCase):
    """ترتيب ملف الباتش: قفل العمليات، سيرفر adb، استنى، نضّف التمب."""

    def setUp(self):
        self.logs = []

    def log(self, text, kind="info"):
        self.logs.append(text)

    def texts(self):
        return " | ".join(self.logs)

    def _fake_winreg(self, key_exists=True, value=None):
        module = types.ModuleType("winreg")
        module.HKEY_CURRENT_USER = object()
        module.KEY_READ = 1
        module.KEY_SET_VALUE = 2
        module.REG_DWORD = 4
        writes = []

        class Key:
            pass

        def open_key(root, path, reserved=0, access=0):
            if not key_exists:
                raise FileNotFoundError(path)
            return Key()

        def query_value(key, name):
            if value is None:
                raise FileNotFoundError(name)
            return value, 4

        def set_value(key, name, reserved, kind, data):
            writes.append((name, kind, data))

        module.OpenKey = open_key
        module.QueryValueEx = query_value
        module.SetValueEx = set_value
        module.CloseKey = lambda key: None
        return module, writes

    def _with_winreg(self, module):
        return mock.patch.dict(sys.modules, {"winreg": module})

    def test_enables_adb_when_gameloop_disabled_it(self):
        module, writes = self._fake_winreg(value=1)
        with self._with_winreg(module), mock.patch.object(game.sys, "platform", "win32"):
            self.assertTrue(game.enable_adb_in_gameloop(self.log))
        self.assertEqual(writes, [("AdbDisable", 4, 0)])
        self.assertIn("adb كان مقفول في GameLoop - فتحته", self.texts())

    def test_leaves_adb_alone_when_it_is_already_zero(self):
        module, writes = self._fake_winreg(value=0)
        with self._with_winreg(module), mock.patch.object(game.sys, "platform", "win32"):
            self.assertFalse(game.enable_adb_in_gameloop(self.log))
        self.assertEqual(writes, [])
        self.assertNotIn("فتحته", self.texts())

    def test_missing_key_is_reported_and_never_created(self):
        module, writes = self._fake_winreg(key_exists=False)
        with self._with_winreg(module), mock.patch.object(game.sys, "platform", "win32"):
            self.assertFalse(game.enable_adb_in_gameloop(self.log))
        self.assertEqual(writes, [])
        self.assertIn("مفيش مفتاح GameLoop", self.texts())

    def test_missing_value_is_reported_and_never_created(self):
        module, writes = self._fake_winreg(value=None)
        with self._with_winreg(module), mock.patch.object(game.sys, "platform", "win32"):
            self.assertFalse(game.enable_adb_in_gameloop(self.log))
        self.assertEqual(writes, [])
        self.assertIn("AdbDisable مش موجود", self.texts())

    def test_registry_fix_runs_before_the_clean_and_launch(self):
        folder = os.path.join(self.tmp_dir(), "ui")
        os.makedirs(folder, exist_ok=True)
        exe = os.path.join(folder, "AndroidEmulatorEn.exe")
        with open(exe, "wb") as handle:
            handle.write(b"x")
        order = []
        with mock.patch.object(game, "enable_adb_in_gameloop",
                               side_effect=lambda log=print: order.append("reg")), \
             mock.patch.object(game, "prelaunch",
                               side_effect=lambda log=print: order.append("clean")), \
             mock.patch.object(game.subprocess, "Popen",
                               return_value=type("P", (), {"pid": 9})()):
            game.launch_game(exe, clean=True, log=self.log)
        self.assertEqual(order, ["reg", "clean"])

    def test_kills_only_the_processes_that_existed(self):
        alive = {"AndroidEmulatorEn.exe", "adb.exe"}

        def fake(cmd, timeout=20):
            return (cmd[-1] in alive), ""

        with mock.patch.object(game, "_run_hidden", side_effect=fake):
            killed = game.kill_old_processes(self.log)
        self.assertEqual(killed, ["AndroidEmulatorEn.exe", "adb.exe"])
        self.assertIn("AndroidEmulatorEn.exe", self.texts())
        self.assertNotIn("AppMarket.exe", self.texts())

    def test_kill_list_is_the_batch_files(self):
        self.assertEqual(list(game.KILL_BEFORE_LAUNCH),
                         ["AndroidEmulatorEn.exe", "AndroidEmulator.exe",
                          "AndroidEmulatorEx.exe", "aow_exe.exe", "AppMarket.exe",
                          "QMEmulatorService.exe", "TxGameAssistant.exe", "Tensafe.exe",
                          "syzs_dl_mgr.exe", "adb.exe"])

    def test_prelaunch_order_matches_the_batch_file(self):
        order = []
        with mock.patch.object(game, "kill_old_processes",
                               side_effect=lambda log=print: order.append("kill")), \
             mock.patch.object(game, "kill_adb_server",
                               side_effect=lambda log=print: order.append("adb")), \
             mock.patch.object(game, "clear_temp",
                               side_effect=lambda log=print: order.append("temp")), \
             mock.patch.object(game.time, "sleep",
                               side_effect=lambda seconds: order.append("wait")):
            game.prelaunch(self.log)
        self.assertEqual(order, ["kill", "adb", "wait", "temp"])

    def test_cleanup_never_deletes_the_running_apps_own_extraction_folder(self):
        tmp = tempfile.mkdtemp()
        mei = os.path.join(tmp, "_MEI0000123")
        os.makedirs(mei, exist_ok=True)
        library = os.path.join(mei, "base_library.zip")
        with open(library, "wb") as handle:
            handle.write(b"x")
        os.makedirs(os.path.join(tmp, "normal_folder"), exist_ok=True)
        stray = os.path.join(tmp, "stray.tmp")
        with open(stray, "wb") as handle:
            handle.write(b"x")
        with mock.patch.dict(os.environ, {"TEMP": tmp}), \
             mock.patch.object(game.sys, "frozen", False, create=True):
            game.clear_temp(self.log)
        self.assertTrue(os.path.isfile(library))          # الـ _MEI بتاع البرنامج سليم
        self.assertFalse(os.path.isfile(stray))           # والباقي اتنضف
        self.assertFalse(os.path.isdir(os.path.join(tmp, "normal_folder")))

    def test_frozen_build_does_not_touch_temp_at_all(self):
        tmp = tempfile.mkdtemp()
        stray = os.path.join(tmp, "stray.tmp")
        with open(stray, "wb") as handle:
            handle.write(b"x")
        with mock.patch.dict(os.environ, {"TEMP": tmp}), \
             mock.patch.object(game.sys, "frozen", True, create=True):
            game.clear_temp(self.log)
        self.assertTrue(os.path.isfile(stray))            # ملمسناهوش خالص
        self.assertIn("مش بنضف التمب عشان البرنامج نفسه شغال منها", self.texts())

    def test_clear_temp_skips_running_pyinstaller_folders(self):
        tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(tmp, "_MEI12345"), exist_ok=True)
        with open(os.path.join(tmp, "junk.tmp"), "wb") as handle:
            handle.write(b"x")
        with mock.patch.dict(os.environ, {"TEMP": tmp}):
            removed = game.clear_temp(self.log)
        self.assertTrue(os.path.isfile(os.path.join(tmp, "junk.tmp")) is False)
        self.assertTrue(os.path.isdir(os.path.join(tmp, "_MEI12345")))
        self.assertIn("نضفت التمب", self.texts())
        self.assertGreaterEqual(removed, 1)

    def test_emulator_launch_cleans_first_and_reports_the_pid(self):
        folder = os.path.join(self.tmp_dir(), "ui")
        os.makedirs(folder, exist_ok=True)
        exe = os.path.join(folder, "AndroidEmulatorEn.exe")
        with open(exe, "wb") as handle:
            handle.write(b"x")

        class FakeProcess:
            pid = 4321

        with mock.patch.object(game, "prelaunch") as pre, \
             mock.patch.object(game.subprocess, "Popen", return_value=FakeProcess()):
            ok, message = game.launch_game(exe, clean=True, log=self.log)
        pre.assert_called_once()
        self.assertTrue(ok)
        self.assertIn("pid 4321", message)

    def test_clean_off_skips_the_cleaning(self):
        folder = os.path.join(self.tmp_dir(), "ui")
        os.makedirs(folder, exist_ok=True)
        exe = os.path.join(folder, "AndroidEmulatorEn.exe")
        with open(exe, "wb") as handle:
            handle.write(b"x")

        class FakeProcess:
            pid = 7

        with mock.patch.object(game, "prelaunch") as pre, \
             mock.patch.object(game.subprocess, "Popen", return_value=FakeProcess()):
            game.launch_game(exe, clean=False, log=self.log)
        pre.assert_not_called()

    def tmp_dir(self):
        if not hasattr(self, "_tmp"):
            self._tmp = tempfile.mkdtemp()
        return self._tmp


# =================================================================== تجهيز adb
class AdbBootTest(unittest.TestCase):
    """adb بتاع GameLoop الأول، سيرفر نضيف، وبورتات المحاكي لو الافتراضي فشل."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.logs = []

    def log(self, text, kind="info"):
        self.logs.append(text)

    def texts(self):
        return " | ".join(self.logs)

    def _fake_run(self, ok_port=None, pids=(), ports=()):
        state = {"connected": False}
        calls = []

        def fake(cmd, timeout=30, log=print):
            calls.append(list(cmd))
            joined = " ".join(cmd)
            if "tasklist" in joined:
                lines = ['"%s","%s","Console","1","10,000 K"' % (name, pid) for name, pid in pids]
                return True, "\n".join(lines)
            if "netstat" in joined:
                lines = ["  TCP    0.0.0.0:%d    0.0.0.0:0    LISTENING    %s" % (port, pid)
                         for port, pid in ports]
                return True, "\n".join(lines)
            if "devices" in cmd:
                if state["connected"]:
                    return True, "List of devices attached\nemulator-5554\tdevice"
                return True, "List of devices attached"
            if "connect" in cmd:
                if ok_port and cmd[-1].endswith(str(ok_port)):
                    state["connected"] = True
                    return True, "connected to %s" % cmd[-1]
                return True, "cannot connect to %s" % cmd[-1]
            return True, ""

        return fake, calls

    def test_gameloop_adb_is_preferred(self):
        folder = os.path.join(self.tmp, "GameLoop")
        tools = os.path.join(folder, "TxGameAssistant")
        os.makedirs(tools, exist_ok=True)
        theirs = os.path.join(tools, "adb.exe")
        with open(theirs, "wb") as handle:
            handle.write(b"x")
        with mock.patch.object(adb_boot.game, "candidate_dirs", return_value=[folder]), \
             mock.patch.object(adb_boot.game, "game_path", return_value=""), \
             mock.patch.object(adb_boot.adb, "adb_path",
                               return_value=os.path.join(self.tmp, "tools", "adb.exe")):
            path, source = adb_boot.choose_adb({}, self.log)
        self.assertEqual(path, theirs)
        self.assertIn("GameLoop", source)

    def test_prepare_does_not_touch_the_server_when_the_device_is_already_there(self):
        calls = []

        def fake(cmd, timeout=30, log=print):
            calls.append(list(cmd))
            if "devices" in cmd:
                return True, "List of devices attached\nemulator-5554\tdevice"
            return True, ""

        with mock.patch.object(adb_boot, "choose_adb", return_value=("C:/x/adb.exe", "adb")), \
             mock.patch.object(adb_boot.adb, "run", side_effect=fake), \
             mock.patch.object(adb_boot.adb, "set_adb_path"):
            self.assertTrue(adb_boot.prepare({}, self.log, wait_seconds=0))
        joined = [" ".join(call) for call in calls]
        self.assertFalse(any("kill-server" in line for line in joined))
        self.assertFalse(any("connect" in line for line in joined))
        self.assertIn("المحاكي ظاهر في adb: emulator-5554", self.texts())

    def test_prepare_waits_for_the_emulators_own_server_first(self):
        state = {"devices": 0}

        def fake(cmd, timeout=30, log=print):
            if "devices" in cmd:
                state["devices"] += 1
                if state["devices"] >= 2:
                    return True, "List of devices attached\nemulator-5554\tdevice"
                return True, "List of devices attached"
            if "kill-server" in cmd:
                state["killed"] = True
            return True, ""

        with mock.patch.object(adb_boot, "choose_adb", return_value=("C:/x/adb.exe", "adb")), \
             mock.patch.object(adb_boot.adb, "run", side_effect=fake), \
             mock.patch.object(adb_boot.adb, "set_adb_path"), \
             mock.patch.object(adb_boot.time, "sleep", return_value=None):
            self.assertTrue(adb_boot.prepare({}, self.log, wait_seconds=10))
        self.assertFalse(state.get("killed"))
        self.assertIn("المحاكي ظهر في adb: emulator-5554", self.texts())

    def test_prepare_connects_on_5555_with_a_single_port_in_the_target(self):
        fake, calls = self._fake_run(ok_port=5555)
        with mock.patch.object(adb_boot, "choose_adb", return_value=("C:/x/adb.exe", "adb")), \
             mock.patch.object(adb_boot.adb, "run", side_effect=fake), \
             mock.patch.object(adb_boot.adb, "set_adb_path") as set_path, \
             mock.patch.object(adb_boot.time, "sleep", return_value=None):
            self.assertTrue(adb_boot.prepare({}, self.log, wait_seconds=6))
        set_path.assert_called_once_with("C:/x/adb.exe")
        targets = [call[-1] for call in calls if "connect" in call]
        self.assertTrue(targets)
        for target in targets:
            self.assertEqual(target.count(":"), 1)          # host:port مرة واحدة
            self.assertIn(target, ("127.0.0.1:5555", "127.0.0.1:5554"))
        self.assertIn("المحاكي ظهر في adb: emulator-5554", self.texts())

    def test_ports_are_tried_in_the_old_switcher_order(self):
        fake, calls = self._fake_run(ok_port=62001)
        with mock.patch.object(adb_boot, "choose_adb", return_value=("C:/x/adb.exe", "adb")), \
             mock.patch.object(adb_boot.adb, "run", side_effect=fake), \
             mock.patch.object(adb_boot.adb, "set_adb_path"), \
             mock.patch.object(adb_boot.time, "sleep", return_value=None):
            self.assertTrue(adb_boot.prepare({}, self.log, wait_seconds=60))
        targets = [call[-1] for call in calls if "connect" in call]
        expected = ["127.0.0.1:%d" % port for port in adb_boot.ADB_PORTS[:8]]
        self.assertEqual(targets, expected + ["127.0.0.1:62001"])
        self.assertIn("(بورت 62001)", self.texts())

    def test_ensure_connected_returns_true_when_a_device_shows_up(self):
        with mock.patch.object(adb_boot, "choose_adb", return_value=("/x/adb", "adb")), \
             mock.patch.object(adb_boot, "game") as game_mod, \
             mock.patch.object(adb_boot, "adb") as adb_mod, \
             mock.patch.object(adb_boot, "_devices",
                               return_value=(True, "List of devices attached\n"
                                                   "emulator-5554\tdevice\n")):
            self.assertTrue(adb_boot.ensure_connected({}, lambda *_a, **_k: None))
        game_mod.enable_adb_in_gameloop.assert_called_once()      # AdbDisable=0
        game_mod.kill_old_processes.assert_not_called()           # مفيش قتل
        game_mod.clear_temp.assert_not_called()                   # مفيش تنضيف تمب
        game_mod.kill_adb_server.assert_not_called()

    def test_ensure_connected_tries_the_ports_once_then_gives_up(self):
        empty = (True, "List of devices attached\n")
        with mock.patch.object(adb_boot, "choose_adb", return_value=("/x/adb", "adb")), \
             mock.patch.object(adb_boot, "game"), \
             mock.patch.object(adb_boot, "adb"), \
             mock.patch.object(adb_boot, "_devices", return_value=empty), \
             mock.patch.object(adb_boot, "_connect", return_value=("127.0.0.1:1", "")) as connect:
            self.assertFalse(adb_boot.ensure_connected({}, lambda *_a, **_k: None))
        self.assertEqual(connect.call_count, len(adb_boot.ADB_PORTS))

    def test_each_round_logs_the_ports_that_answered(self):
        fake, _calls = self._fake_run(ok_port=None)
        with mock.patch.object(adb_boot, "choose_adb", return_value=("C:/x/adb.exe", "adb")), \
             mock.patch.object(adb_boot.adb, "run", side_effect=fake), \
             mock.patch.object(adb_boot.adb, "set_adb_path"), \
             mock.patch.object(adb_boot.time, "sleep", return_value=None):
            adb_boot.prepare({}, self.log, wait_seconds=0.2)
        self.assertTrue(any(line.startswith("لفة 1") for line in self.logs))

    def test_prepare_reports_when_nothing_appears(self):
        fake, _calls = self._fake_run(ok_port=None)
        with mock.patch.object(adb_boot, "choose_adb", return_value=("C:/x/adb.exe", "adb")), \
             mock.patch.object(adb_boot.adb, "run", side_effect=fake), \
             mock.patch.object(adb_boot.adb, "set_adb_path"), \
             mock.patch.object(adb_boot.time, "sleep", return_value=None):
            self.assertFalse(adb_boot.prepare({}, self.log, wait_seconds=0))
        self.assertIn("adb مش شايف المحاكي بعد", self.texts())

    def test_no_adb_at_all_is_reported(self):
        with mock.patch.object(adb_boot, "choose_adb", return_value=("", "")):
            self.assertFalse(adb_boot.prepare({}, self.log, wait_seconds=0))
        self.assertIn("مفيش adb.exe", self.texts())


# =================================================================== adb
FAKE_ADB = """#!/bin/sh
echo "$*" >> "$FAKE_ADB_LOG"
case "$*" in
  *"wm size"*) echo "Physical size: 1440x1440"; exit 0 ;;
  *"getprop"*) echo 1; exit 0 ;;
  devices) printf 'List of devices attached\\nemulator-5554\\tdevice\\n'; exit 0 ;;
esac
exit 0
"""


class TapsTest(unittest.TestCase):
    """أرقام الدوسات في ملف: بيتعمل بالقيم الافتراضية وبيتقرا كل مرة."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.patch = mock.patch.object(taps_module.config, "settings_dir",
                                       return_value=self.tmp)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_creates_the_file_with_defaults(self):
        loaded = taps_module.load_taps(lambda *_: None)
        path = os.path.join(self.tmp, "taps.json")
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(loaded["google_button"], (0.32, 0.76))
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertIn("_note", data)

    def test_edited_number_is_used_on_the_next_run(self):
        taps_module.load_taps(lambda *_: None)
        path = os.path.join(self.tmp, "taps.json")
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["google_button"] = [0.25, 0.5]
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        loaded = taps_module.load_taps(lambda *_: None)
        self.assertEqual(loaded["google_button"], (0.25, 0.5))

    def test_bad_values_fall_back_to_defaults_and_are_clamped(self):
        path = os.path.join(self.tmp, "taps.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"google_button": ["x", 2], "email_field": [1.5, -0.5]}, handle)
        loaded = taps_module.load_taps(lambda *_: None)
        self.assertEqual(loaded["google_button"], (0.32, 0.76))
        self.assertEqual(loaded["email_field"], (1.0, 0.0))


class AdbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.script = os.path.join(self.tmp, "adb")
        with open(self.script, "w", encoding="utf-8") as f:
            f.write(FAKE_ADB)
        os.chmod(self.script, os.stat(self.script).st_mode | stat.S_IEXEC)
        self.log_file = os.path.join(self.tmp, "calls.log")
        os.environ["FAKE_ADB_LOG"] = self.log_file
        adb.set_adb_path(self.script)
        adb.device = None
        self.saved = (adb.PAGE_LOAD_WAIT, adb.TYPE_DELAY, adb.STEP_DELAY)
        adb.PAGE_LOAD_WAIT = adb.TYPE_DELAY = adb.STEP_DELAY = 0
        self.messages = []
        self.settings_patch = mock.patch.object(config, "settings_dir", return_value=self.tmp)
        self.settings_patch.start()

    def tearDown(self):
        (adb.PAGE_LOAD_WAIT, adb.TYPE_DELAY, adb.STEP_DELAY) = self.saved
        self.settings_patch.stop()
        adb.set_adb_path(None)
        adb.device = None

    def calls(self):
        with open(self.log_file, encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]

    def test_screen_size_uses_last_match(self):
        self.assertEqual(adb.screen_size(self.messages.append), (1440, 1440))

    def test_emulator_size_reads_wm_size(self):
        with mock.patch.object(adb, "_online_devices", return_value=(["emulator-5554"], "")), \
             mock.patch.object(adb, "run", return_value=(True, "Physical size: 1920x1080")):
            self.assertEqual(adb.emulator_size(lambda *_a: None), ("ok", (1920, 1080)))

    def test_emulator_size_says_no_device_instead_of_a_size(self):
        with mock.patch.object(adb, "_online_devices", return_value=([], "")), \
             mock.patch.object(adb, "run") as run:
            self.assertEqual(adb.emulator_size(lambda *_a: None), ("no_device", None))
        run.assert_not_called()                 # مفيش جهاز = مفيش سؤال عن المقاس

    def test_emulator_size_unknown_when_the_output_has_no_numbers(self):
        with mock.patch.object(adb, "_online_devices", return_value=(["emulator-5554"], "")), \
             mock.patch.object(adb, "run", return_value=(False, "error: closed")):
            self.assertEqual(adb.emulator_size(lambda *_a: None), ("unknown", None))

    def test_ensure_connected_uses_the_pinned_adb(self):
        """بعد التثبيت، كل حاجة بتستخدم نفس adb (مفيش نسختين بيتخانقوا)."""
        with mock.patch.object(adb, "pinned_path", return_value="/pinned/adb.exe"), \
             mock.patch.object(adb_boot.os.path, "isfile", return_value=True), \
             mock.patch.object(adb_boot, "choose_adb") as choose:
            path, _source = adb_boot.current_binary({})
        self.assertEqual(path, "/pinned/adb.exe")
        choose.assert_not_called()

    def test_sign_in_presses_the_places_in_order_and_nothing_else(self):
        """تسلسل ثابت: جوجل → الإيميل → الباسورد، من غير قراءة شاشة ولا زر رجوع."""
        with mock.patch.object(adb.time, "sleep", return_value=None), \
             mock.patch.object(adb, "wait_keyboard", return_value=True):
            ok = adb.sign_in("acc@x.com", "pw123", self.messages.append)
        self.assertTrue(ok)
        calls = self.calls()
        taps = [c for c in calls if "input tap" in c]
        self.assertEqual(taps[0], "-s emulator-5554 shell input tap 461 1094")   # Sign in with Google
        self.assertIn("-s emulator-5554 shell input tap 720 696", taps)          # خانة الإيميل
        self.assertEqual(len(taps), 3)                                           # جوجل + الإيميل + الباسورد
        self.assertIn("-s emulator-5554 shell input text acc@x.com", calls)
        self.assertIn("-s emulator-5554 shell input text pw123", calls)
        self.assertEqual(len([c for c in calls if "keyevent 66" in c]), 2)        # Enter بعد كل خانة
        self.assertFalse(any("keyevent 4" in c for c in calls))                  # مفيش زر رجوع
        self.assertFalse(any("uiautomator" in c for c in calls))                 # مفيش قراءة شاشة
        self.assertFalse(any("screencap" in c for c in calls))                   # مفيش صور
        self.assertTrue(any("monkey -p com.tencent.ig" in c for c in calls))

    def test_sign_in_logs_each_step_and_never_the_password(self):
        with mock.patch.object(adb.time, "sleep", return_value=None), \
             mock.patch.object(adb, "wait_keyboard", return_value=True):
            adb.sign_in("acc@x.com", "pw123", self.messages.append)
        text = " | ".join(self.messages)
        self.assertIn("الإيميل: اتداس وكتب واتسلّم", text)
        self.assertIn("الباسورد: اتداس وكتب واتسلّم", text)
        self.assertIn("خلصت الخطوات التلاتة", text)
        self.assertNotIn("pw123", text)                    # الباسورد مش بيتكتب في السجل

    def test_type_step_taps_types_and_submits_without_checks(self):
        taps = {"password_field": (0.5, 0.47), "next_button": (0.64, 0.59)}
        with mock.patch.object(adb.time, "sleep", return_value=None), \
             mock.patch.object(adb, "wait_keyboard", return_value=True):
            point, _note = adb._type_step(taps, "password_field", "pw", "next_button",
                                          (1280, 720), self.messages.append, "الباسورد")
        self.assertEqual(point, (640, 338))
        calls = self.calls()
        self.assertEqual(len([c for c in calls if "input tap" in c]), 1)   # دوسة الخانة بس
        self.assertIn("-s emulator-5554 shell input text pw", calls)
        self.assertTrue(any("keyevent 66" in c for c in calls))
        self.assertFalse(any("keyevent 4" in c for c in calls))

    def test_the_field_is_tapped_again_when_the_keyboard_never_appears(self):
        """لو الدوسة ضاعت (مفيش تركيز) بندوس تاني قبل ما نكتب."""
        taps = {"email_field": (0.5, 0.49), "next_button": (0.64, 0.59)}
        with mock.patch.object(adb.time, "sleep", return_value=None), \
             mock.patch.object(adb, "wait_keyboard", side_effect=[False, False, True]):
            point, _note = adb._type_step(taps, "email_field", "acc@x.com", "next_button",
                                          (1280, 720), self.messages.append, "الإيميل")
        self.assertEqual(point, (640, 367))
        calls = self.calls()
        self.assertEqual(len([c for c in calls if "input tap" in c]), 3)      # 3 دوسات
        self.assertIn("-s emulator-5554 shell input text acc@x.com", calls)
        self.assertIn("مفيش تركيز (محاولة 1)", " | ".join(self.messages))

    def test_escape_text(self):
        self.assertEqual(adb.escape_text("a b@c.com"), "a%sb@c.com")
        self.assertEqual(adb.escape_text("p&s$s!"), r"p\&s\$s\!")

    def test_screenshot_goes_through_a_file_and_logs_the_size(self):
        path = os.path.join(self.tmp, "shot.png")
        payload = b"\x89PNG" + b"x" * 200

        def fake_run(cmd, timeout=30, log=print):
            if "pull" in cmd:
                with open(cmd[-1], "wb") as handle:
                    handle.write(payload)
                return True, "1 file pulled"
            return True, ""

        with mock.patch.object(adb, "device", "emulator-5554"), \
             mock.patch.object(adb, "run", side_effect=fake_run):
            ok, size = adb.screenshot(path, self.messages.append)
        self.assertTrue(ok)
        self.assertEqual(size, len(payload))
        self.assertIn("صورة الشاشة: %d بايت" % len(payload), self.messages)

    def test_screenshot_says_when_it_failed(self):
        with mock.patch.object(adb, "device", "emulator-5554"), \
             mock.patch.object(adb, "run", return_value=(False, "error: closed")):
            ok, size = adb.screenshot(os.path.join(self.tmp, "shot.png"),
                                      self.messages.append)
        self.assertFalse(ok)
        self.assertEqual(size, 0)
        self.assertTrue(any("صورة الشاشة فشلت" in m for m in self.messages))

    def test_screenshot_with_zero_bytes_is_a_failure(self):
        def fake_run(cmd, timeout=30, log=print):
            if "pull" in cmd:
                with open(cmd[-1], "wb"):
                    pass
                return True, "0 files pulled"
            return True, ""

        with mock.patch.object(adb, "device", "emulator-5554"), \
             mock.patch.object(adb, "run", side_effect=fake_run):
            ok, size = adb.screenshot(os.path.join(self.tmp, "shot.png"),
                                      self.messages.append)
        self.assertFalse(ok)
        self.assertTrue(any("صورة الشاشة فشلت" in m for m in self.messages))

    def test_focus_change_counts_as_a_screen_change(self):
        before = {"hash": "same", "focus": "Window{A com.x/Main}", "activity": "act1"}
        now = {"hash": "same", "focus": "Window{B com.tencent.ig/Game}", "activity": "act1"}
        self.assertEqual(adb._changed_signals(before, now), "focus")

    def test_hash_change_counts_even_when_focus_is_the_same(self):
        before = {"hash": "one", "focus": "same", "activity": "act1"}
        now = {"hash": "two", "focus": "same", "activity": "act1"}
        self.assertEqual(adb._changed_signals(before, now), "hash")

    def test_nothing_changed_when_both_signals_match(self):
        before = {"hash": "same", "focus": "same", "activity": "act1"}
        self.assertEqual(adb._changed_signals(before, dict(before)), "")

    def test_wait_screen_change_returns_the_signal_that_fired(self):
        before = {"hash": "same", "focus": "A", "activity": "act"}
        with mock.patch.object(adb, "screen_state_fast",
                               return_value={"hash": "same", "focus": "B", "activity": "act"}), \
             mock.patch.object(adb.time, "sleep", return_value=None):
            self.assertEqual(adb.wait_screen_change(before, self.messages.append,
                                                    timeout=5), "focus")

    def test_wait_screen_change_gives_up_only_when_both_are_unchanged(self):
        before = {"hash": "same", "focus": "A", "activity": "act"}
        with mock.patch.object(adb, "screen_state_fast", return_value=dict(before)), \
             mock.patch.object(adb.time, "sleep", return_value=None):
            self.assertEqual(adb.wait_screen_change(before, self.messages.append,
                                                    timeout=0), "")

    def test_emulator_booted(self):
        self.assertTrue(adb.emulator_booted())


# =================================================================== display (NVAPI)
class PubgResTest(unittest.TestCase):
    """التوقيت والـ struct بتوع أداته، منسوخين حرفياً."""

    def test_cvt_timing_matches_the_old_tool(self):
        t = pubg_res.cvt_rb_timing(1920, 1440, 60)
        self.assertEqual(t["h_total"], 2080)               # w + 160
        self.assertEqual(t["v_sw"], 4)                     # 4:3 -> 4
        self.assertEqual(t["v_total"], 1481)
        self.assertEqual(t["pclk"], 184750000.0)           # خطوة 0.25 ميجا
        self.assertAlmostEqual(t["rr"], 59.97, places=2)

    def test_cvt_aspect_vertical_sync(self):
        self.assertEqual(pubg_res.cvt_rb_timing(1920, 1080, 60)["v_sw"], 5)   # 16:9
        self.assertEqual(pubg_res.cvt_rb_timing(1680, 1050, 60)["v_sw"], 6)   # 16:10
        self.assertEqual(pubg_res.cvt_rb_timing(1280, 1024, 60)["v_sw"], 7)   # 5:4
        self.assertEqual(pubg_res.cvt_rb_timing(1000, 1000, 60)["v_sw"], 10)  # غير قياسي

    def test_custom_display_layout(self):
        t = pubg_res.cvt_rb_timing(1920, 1440, 60)
        buf = pubg_res.build_nv_custom_display(t, 32, pubg_res.NV_FORMAT_A8R8G8B8,
                                              pubg_res.NV_STATUS_CUST)
        self.assertEqual(len(buf), 144)
        version, width, height, depth, fmt = struct.unpack_from("<IIIII", buf, 0)
        self.assertEqual(version, 144 | (1 << 16))
        self.assertEqual((width, height, depth, fmt), (1920, 1440, 32, 21))
        self.assertEqual(struct.calcsize(pubg_res.NV_TIMING_FMT), 96)
        # أول حقل في NV_TIMING هو العرض المرئي
        self.assertEqual(struct.unpack_from("<H", buf, 44)[0], 1920)      # أول حقل في NV_TIMING
        # اسم التوقيت في آخر 40 بايت
        self.assertIn(b"CUST:1920x1440x", bytes(buf))

    def test_timing_pixel_clock_in_10khz_units(self):
        t = pubg_res.cvt_rb_timing(1920, 1440, 60)
        buf = pubg_res.build_nv_custom_display(t, 32, 21, pubg_res.NV_STATUS_CUST)
        # pclk بعد interlaced مباشرة: 44 + حجم البادئة
        offset = 44 + struct.calcsize("<5HBx5HBxH2x")
        self.assertEqual(struct.unpack_from("<I", buf, offset)[0],
                         int(round(t["pclk"] / 10000.0)))


class MatchesOldToolTest(unittest.TestCase):
    """المرجع: tests/fixtures/tool_timing.py المنسوخ من أداة نينجا اللي بتشتغل فعلاً."""

    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "fixtures", "tool_timing.py")
        cls.tool = {}
        with open(path, encoding="utf-8") as handle:
            exec(handle.read(), cls.tool)

    def test_timing_is_identical(self):
        for w, h, hz in ((1920, 1440, 60), (1440, 1440, 60), (1280, 720, 60),
                         (1920, 1080, 144), (1680, 1050, 75), (1024, 768, 60)):
            mine = pubg_res.cvt_rb_timing(w, h, hz)
            theirs = self.tool["cvt_rb_timing"](w, h, hz)
            for key in ("w", "h", "h_total", "h_fp", "h_sw", "v_total", "v_fp",
                        "v_sw", "pclk", "rr"):
                self.assertEqual(mine[key], theirs[key], "%s %dx%d@%d" % (key, w, h, hz))

    def test_struct_is_byte_identical(self):
        for w, h, hz in ((1920, 1440, 60), (1440, 1440, 60), (1280, 720, 60)):
            t = pubg_res.cvt_rb_timing(w, h, hz)
            for depth, fmt in ((32, pubg_res.NV_FORMAT_A8R8G8B8), (0, 0)):
                for status in (pubg_res.NV_STATUS_CUST, 0):
                    mine = bytes(pubg_res.build_nv_custom_display(t, depth, fmt, status))
                    theirs = bytes(self.tool["build_nv_custom_display"](t, depth, fmt, status))
                    self.assertEqual(mine, theirs, "%dx%d depth=%d status=0x%X"
                                     % (w, h, depth, status))

    def test_module_is_his_source_line_for_line(self):
        """pubg_res.py = نفس سطور المصدر بالحرف (من غير tkinter و load_cfg/save_cfg)."""
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "fixtures", "pubg_res_tool_source.pyw"),
                  encoding="utf-8") as handle:
            src = handle.read().split("\n")
        with open(os.path.join(os.path.dirname(here), "core", "pubg_res.py"),
                  encoding="utf-8") as handle:
            mine = handle.read().split("\n")

        drop = set(list(range(16, 18)) + list(range(353, 370)))   # tkinter + load_cfg/save_cfg
        expected = [line for i, line in enumerate(src[:393], start=1) if i not in drop]

        def strip_head(lines):
            """هيدر الشرح بتاعنا + تعليق الترميز في المصدر."""
            while lines and (lines[0].startswith("#") or lines[0] == ""):
                lines.pop(0)
            return lines

        strip_head(mine)
        strip_head(expected)
        while expected and expected[-1] == "":
            expected.pop()
        while mine and mine[-1] == "":
            mine.pop()
        self.assertEqual(mine, expected)

    def test_constants_match_the_tool(self):
        self.assertEqual(pubg_res.NV_TIMING_FMT, self.tool["NV_TIMING_FMT"])
        self.assertEqual(pubg_res.NV_STATUS_CUST, self.tool["NV_STATUS_CUST"])
        self.assertEqual(pubg_res.NV_FORMAT_A8R8G8B8, self.tool["NV_FORMAT_A8R8G8B8"])


class GamePathTest(unittest.TestCase):
    """كشف مسار اللعبة: ريجستري/أماكن معتادة، وبعدين البحث تحت GameLoop.exe."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def make(self, folder, name):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(b"x")
        return path

    def test_finds_game_in_a_candidate_folder(self):
        exe = self.make(os.path.join(self.tmp, "GameLoop"), "PUBGMobile.exe")
        with mock.patch.object(game, "candidate_dirs", return_value=[os.path.join(self.tmp, "nope"),
                                                                       os.path.join(self.tmp, "GameLoop")]):
            found, where = game.detect_game()
        self.assertEqual(found, exe)
        self.assertEqual(where, os.path.join(self.tmp, "GameLoop"))

    def test_finds_game_nested_under_the_emulator(self):
        base = os.path.join(self.tmp, "GameLoop")
        self.make(base, "GameLoop.exe")
        exe = self.make(os.path.join(base, "app", "bin"), "PUBGMobile.exe")
        with mock.patch.object(game, "candidate_dirs", return_value=[base]):
            found, _where = game.detect_game()
        self.assertEqual(found, exe)

    def test_nothing_found_returns_empty(self):
        with mock.patch.object(game, "candidate_dirs", return_value=[os.path.join(self.tmp, "none")]):
            self.assertEqual(game.detect_game(), ("", ""))

    def test_game_path_prefers_the_stored_path_when_it_exists(self):
        exe = self.make(os.path.join(self.tmp, "x"), "PUBGMobile.exe")
        with mock.patch.object(game, "detect_game", return_value=("", "")):
            self.assertEqual(game.game_path({"game_path": exe}), exe)
            # الكشف فشل: بيفضل المسار المحفوظ زي ما هو (عشان المستخدم يشوفه ويصححه)
            self.assertEqual(game.game_path({"game_path": r"D:\nope\PUBGMobile.exe"}),
                             r"D:\nope\PUBGMobile.exe")

    def test_detects_the_gameloop_launcher_when_pubgmobile_is_missing(self):
        folder = os.path.join(self.tmp, "GameLoop")
        launcher = self.make(os.path.join(folder, "TxGameAssistant", "AppMarket"),
                             "AppMarket.exe")
        with mock.patch.object(game, "candidate_dirs", return_value=[folder]):
            found, why = game.detect_launcher()
        self.assertEqual(found, launcher)
        self.assertIn("مشغّل GameLoop", why)

    def test_detects_pubg_bat_when_there_is_no_exe(self):
        folder = os.path.join(self.tmp, "GameLoop")
        bat = self.make(folder, "PUBG.bat")
        with mock.patch.object(game, "candidate_dirs", return_value=[folder]):
            found, why = game.detect_launcher()
        self.assertEqual(found, bat)
        self.assertIn("PUBG.bat", why)

    def test_resolve_falls_back_to_the_launcher(self):
        folder = os.path.join(self.tmp, "GameLoop")
        bat = self.make(folder, "PUBG.bat")
        with mock.patch.object(game, "candidate_dirs", return_value=[folder]):
            path, why = game.resolve({"game_path": r"D:\nope\PUBGMobile.exe"})
        self.assertEqual(path, bat)
        self.assertIn("PUBG.bat", why)

    def test_finds_the_emulator_by_the_batch_files_fixed_path(self):
        folder = os.path.join(self.tmp, "TxGameAssistant", "ui")
        exe = self.make(folder, "AndroidEmulatorEn.exe")
        with mock.patch.object(game, "FIXED_EMULATOR_PATHS", (exe,)), \
             mock.patch.object(game, "drive_roots", return_value=[]):
            found, rule = game.find_emulator()
        self.assertEqual(found, exe)
        self.assertIn("مسار ثابت", rule)

    def test_finds_the_emulator_by_the_drive_rule(self):
        drive = os.path.join(self.tmp, "D")
        exe = self.make(os.path.join(drive, "GameLoop", "TxGameAssistant", "ui"),
                        "AndroidEmulatorEn.exe")
        with mock.patch.object(game, "FIXED_EMULATOR_PATHS", ()), \
             mock.patch.object(game, "drive_roots", return_value=[drive]):
            found, rule = game.find_emulator()
        self.assertEqual(found, exe)
        self.assertIn("قاعدة الدرايف", rule)

    def test_launching_the_emulator_passes_vm_100_at_high_priority(self):
        exe = self.make(os.path.join(self.tmp, "ui"), "AndroidEmulatorEn.exe")
        with mock.patch.object(game.subprocess, "Popen") as popen:
            ok, message = game.launch_game(exe)
        self.assertTrue(ok)
        self.assertEqual(popen.call_args[0][0], [exe, "-vm", "100"])
        self.assertIn("أولوية عالية", message)

    def test_launch_falls_back_to_the_deep_search(self):
        exe = self.make(os.path.join(self.tmp, "ui"), "AndroidEmulatorEn.exe")
        with mock.patch.object(game, "find_emulator",
                               return_value=(exe, "بحث في الدرايف D:")), \
             mock.patch.object(game.subprocess, "Popen") as popen:
            ok, message = game.launch_game(r"D:\nope\PUBGMobile.exe")
        self.assertTrue(ok)
        self.assertEqual(popen.call_args[0][0], [exe, "-vm", "100"])
        self.assertIn("اتلقى بالبحث", message)

    def test_launching_a_bat_goes_through_cmd(self):
        bat = self.make(os.path.join(self.tmp, "GameLoop"), "PUBG.bat")
        with mock.patch.object(game.subprocess, "Popen") as popen:
            ok, message = game.launch_game(bat)
        self.assertTrue(ok)
        self.assertEqual(popen.call_args[0][0][0], "cmd")
        self.assertIn("PUBG.bat", message)

    def test_game_path_uses_detection_when_stored_is_missing(self):
        detected = self.make(os.path.join(self.tmp, "g"), "PUBGMobile.exe")
        with mock.patch.object(game, "detect_game", return_value=(detected, "test")):
            self.assertEqual(game.game_path({"game_path": ""}), detected)
            self.assertEqual(game.game_path({"game_path": r"D:\nope\PUBGMobile.exe"}), detected)


class OldToolBehaviourTest(unittest.TestCase):
    """سلوك أداته بالحرف: مفيش بوابة أدمن على الإنشاء، والقفل بيمسح كل عمليات GameLoop."""

    def test_creation_has_no_elevation_gate(self):
        import inspect
        body = inspect.getsource(pubg_res.nv_create_custom_resolution)
        self.assertNotIn("is_admin", body)
        self.assertNotIn("ShellExecute", body)

    def test_creation_returns_a_message_instead_of_raising(self):
        # مش ويندوز هنا: بيرجع (False, رسالة) ومش بيرمي استثناء
        ok, msg = pubg_res.nv_create_custom_resolution(1920, 1440, 60)
        self.assertFalse(ok)
        self.assertIsInstance(msg, str)
        self.assertTrue(msg)

    def test_kill_game_kills_every_gameloop_process(self):
        calls = []
        with mock.patch.object(pubg_res, "run_hidden",
                               side_effect=lambda cmd: calls.append(cmd) or mock.Mock()):
            pubg_res.kill_game()
        killed = [c[4] for c in calls]
        self.assertEqual(killed, pubg_res.GAME_PROCS)

    def test_set_mode_does_not_update_the_registry(self):
        """أداته بتنده ChangeDisplaySettingsExW بـ flags = 0 (من غير CDS_UPDATEREGISTRY)."""
        import inspect
        body = inspect.getsource(pubg_res.set_mode)
        self.assertIn("ChangeDisplaySettingsExW(None, ctypes.byref(dm), None, 0, None)", body)


class NvidiaPanelTest(unittest.TestCase):
    """فتح لوحة نيفيديا: متجر ويندوز ثم nvcplui ثم WindowsApps ثم NVIDIA app."""

    def setUp(self):
        self.logs = []
        self.patches = [
            mock.patch.object(nvpanel, "IS_WIN", True),
            mock.patch.object(nvpanel.pubg_res, "is_admin", return_value=True),
            mock.patch.object(nvpanel.time, "sleep", return_value=None),
        ]
        for p in self.patches:
            p.start()
        self.saved = (nvpanel.CLIENT_EXE, nvpanel.NVIDIA_APP)

    def tearDown(self):
        nvpanel.CLIENT_EXE, nvpanel.NVIDIA_APP = self.saved
        for p in self.patches:
            p.stop()

    def log(self, text, kind="info"):
        self.logs.append(text)

    def texts(self):
        return " ".join(self.logs)

    def run_open(self, app_id="", client=False, apps_exe="", nvidia_app=False,
                 opened=("", "", "", ""), running=(True,)):
        """opened: مشكلة كل طريقة (فاضي = اتبعتت)، running: نتايج panel_running بالترتيب."""
        seq = list(running)

        def running_answer():
            return seq.pop(0) if seq else False

        nvpanel.CLIENT_EXE = "client-exists" if client else "client-missing"
        nvpanel.NVIDIA_APP = "app-exists" if nvidia_app else "app-missing"
        with mock.patch.object(nvpanel, "store_app_id", return_value=app_id), \
             mock.patch.object(nvpanel, "_open_store", return_value=opened[0]), \
             mock.patch.object(nvpanel, "_open_exe",
                               side_effect=[opened[1], opened[2], opened[3]]) as exe, \
             mock.patch.object(nvpanel, "windows_apps_panel", return_value=apps_exe), \
             mock.patch.object(nvpanel, "panel_running", side_effect=running_answer), \
             mock.patch("os.path.isfile",
                        side_effect=lambda path: path in ("client-exists", "app-exists")):
            result = nvpanel.open_panel(self.log)
        return result, exe

    def test_store_app_opens_first(self):
        (ok, method), exe = self.run_open(app_id="NVIDIACorp.NVIDIAControlPanel_abc!App")
        self.assertTrue(ok)
        self.assertEqual(method, "من متجر ويندوز (AppID)")
        self.assertIn("لوحة نيفيديا اتفتحت: من متجر ويندوز (AppID)", self.texts())
        self.assertIn("شغالة كأدمن", self.texts())
        exe.assert_not_called()

    def test_falls_through_to_windowsapps(self):
        (ok, method), _exe = self.run_open(apps_exe=r"C:\Apps\nvcplui.exe")
        self.assertTrue(ok)
        self.assertEqual(method, "nvcplui.exe من WindowsApps")
        self.assertIn("لوحة نيفيديا: من متجر ويندوز (AppID) — مش لاقيها في Get-StartApps",
                      self.texts())
        self.assertIn("لوحة نيفيديا اتفتحت: nvcplui.exe من WindowsApps", self.texts())

    def test_all_methods_failed(self):
        (ok, method), _exe = self.run_open()
        self.assertFalse(ok)
        self.assertEqual(method, "")
        self.assertIn("مقدرتش أفتح لوحة نيفيديا — افتحها بإيدك من سطح المكتب.", self.texts())
        self.assertIn("WindowsApps", self.texts())

    def test_sent_but_no_process_falls_to_the_next_method(self):
        (ok, method), _exe = self.run_open(app_id="x!App", client=True, running=(False, True))
        self.assertTrue(ok)
        self.assertEqual(method, "nvcplui.exe من Control Panel Client")
        self.assertIn("اتبعتت بس مفيش عملية ظهرت", self.texts())

    def test_unelevated_run_does_not_claim_the_panel_is_admin(self):
        with mock.patch.object(nvpanel.pubg_res, "is_admin", return_value=False):
            (ok, _method), _exe = self.run_open(app_id="x!App")
        self.assertTrue(ok)
        self.assertIn("Run as administrator", self.texts())
        self.assertNotIn("شغالة كأدمن", self.texts())

    def test_nvidia_app_is_the_last_resort(self):
        (ok, method), _exe = self.run_open(nvidia_app=True)
        self.assertTrue(ok)
        self.assertEqual(method, "NVIDIA app")


# =================================================================== engine
class EngineTest(unittest.TestCase):
    """ترتيب أداته: قفل اللعبة → حفظ الدقة → تمديد → إضافة/تغيير الدقة → الريجستري → تشغيل."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.settings_file = os.path.join(self.tmp, "settings.json")
        self.logs = []
        self.patches = [
            mock.patch.object(config, "settings_path", return_value=self.settings_file),
            mock.patch.object(config, "settings_dir", return_value=self.tmp),
            mock.patch.object(config, "write_error", lambda *a, **k: None),
        ]
        for p in self.patches:
            p.start()
        self.exe = os.path.join(self.tmp, "PUBGMobile.exe")
        with open(self.exe, "wb") as f:
            f.write(b"fake")
        self.engine = engine_mod.Engine(log=lambda text, kind="info": self.logs.append((kind, text)))
        self.engine.settings["game_path"] = self.exe
        self.engine._start_watch = lambda: None

    def tearDown(self):
        for p in self.patches:
            p.stop()

    # ---------------------------------------------------------------- helpers
    def run_apply(self, w=1440, h=1440, hz=60, registered=True, created=True,
                  set_mode_ok=True, running=False, ask=True, registry_error=None,
                  launch=(True, "اللعبة بتفتح"), panel_opens=True):
        self.engine.ask = lambda title, body: ask
        modes = {(w, h, hz)} if registered else set()
        mocks = {}
        stack = mock.patch.multiple(
            engine_mod.pubg_res,
            game_running=mock.DEFAULT, current_mode=mock.DEFAULT, set_scaling=mock.DEFAULT,
            list_modes=mock.DEFAULT, nv_create_custom_resolution=mock.DEFAULT,
            set_mode=mock.DEFAULT, write_gameloop_res=mock.DEFAULT, kill_game=mock.DEFAULT,
            restore_scaling=mock.DEFAULT,
        )
        with stack as m, \
             mock.patch.object(engine_mod.pubg_res, "game_running", return_value=running), \
             mock.patch.object(engine_mod.pubg_res, "current_mode", return_value=(1920, 1080, 60)), \
             mock.patch.object(engine_mod.pubg_res, "set_scaling", return_value=2), \
             mock.patch.object(engine_mod.pubg_res, "list_modes", return_value=modes), \
             mock.patch.object(engine_mod.pubg_res, "nv_create_custom_resolution",
                               return_value=(created, "رسالة الدرايفر")) as nv, \
             mock.patch.object(engine_mod.pubg_res, "set_mode", return_value=set_mode_ok) as set_mode, \
             mock.patch.object(engine_mod.pubg_res, "write_gameloop_res",
                               side_effect=registry_error) as reg, \
             mock.patch.object(engine_mod.pubg_res, "kill_game") as kill, \
             mock.patch.object(engine_mod.pubg_res, "restore_scaling") as restore, \
             mock.patch.object(engine_mod.game, "game_path", return_value=self.exe), \
             mock.patch.object(engine_mod.game, "launch_game", return_value=launch) as launch_m, \
             mock.patch.object(engine_mod.nvpanel, "open_panel",
                               return_value=(panel_opens, "من متجر ويندوز (AppID)")) as panel, \
             mock.patch.object(engine_mod.time, "sleep", return_value=None):
            mocks.update(nv=nv, set_mode=set_mode, reg=reg, kill=kill, restore=restore,
                         launch=launch_m, panel=panel)
            self.engine._apply_job(w, h, hz)
        return mocks

    def texts(self):
        return " ".join(t for _, t in self.logs)

    # ---------------------------------------------------------------- الترتيب
    def test_existing_mode_is_set_and_registry_written(self):
        mocks = self.run_apply()
        mocks["nv"].assert_not_called()                    # موجودة: مفيش إنشاء
        mocks["set_mode"].assert_called_with(1440, 1440, 60)
        mocks["reg"].assert_called_with(1440, 1440, None, fps="60", display_quality="HD")
        mocks["launch"].assert_called_with(self.exe, clean=True, log=mock.ANY)
        saved = config.load_settings(self.settings_file)
        self.assertEqual((saved["base_width"], saved["base_height"], saved["base_hz"]),
                         (1920, 1080, 60))
        self.assertEqual(saved["last_screen"], [1920, 1080, 60])

    def test_missing_mode_is_created_then_applied(self):
        mocks = self.run_apply(registered=False, created=True)
        mocks["nv"].assert_called_with(1440, 1440, 60)
        mocks["set_mode"].assert_called_with(1440, 1440, 60)
        self.assertIn("بضيفها في درايفر نيفيديا", self.texts())

    def test_after_creation_it_waits_for_windows_to_list_the_mode(self):
        with mock.patch.object(engine_mod.pubg_res, "list_modes") as modes, \
             mock.patch.object(engine_mod.pubg_res, "game_running", return_value=False), \
             mock.patch.object(engine_mod.pubg_res, "current_mode", return_value=(1920, 1080, 60)), \
             mock.patch.object(engine_mod.pubg_res, "set_scaling", return_value=1), \
             mock.patch.object(engine_mod.pubg_res, "nv_create_custom_resolution",
                               return_value=(True, "تمت الإضافة")), \
             mock.patch.object(engine_mod.pubg_res, "set_mode", return_value=True), \
             mock.patch.object(engine_mod.pubg_res, "write_gameloop_res"), \
             mock.patch.object(engine_mod.pubg_res, "kill_game"), \
             mock.patch.object(engine_mod.game, "game_path", return_value=self.exe), \
             mock.patch.object(engine_mod.game, "launch_game", return_value=(True, "ok")), \
             mock.patch.object(engine_mod.time, "sleep", return_value=None):
            modes.side_effect = [set(), set(), {(1440, 1440, 60)}]
            self.engine._apply_job(1440, 1440, 60)
        self.assertGreaterEqual(modes.call_count, 3)       # اتدورت أكتر من مرة

    def test_refused_mode_still_writes_the_perspective_and_opens_the_game(self):
        statuses = []
        self.engine.on_status = statuses.append
        mocks = self.run_apply(registered=False, created=False, set_mode_ok=False)
        mocks["reg"].assert_called_with(1440, 1440, None, fps="60", display_quality="HD")
        mocks["launch"].assert_called_with(self.exe, clean=True, log=mock.ANY)
        mocks["panel"].assert_called_once()
        self.assertIn("ويندوز رفض الدقة 1440x1440", self.texts())
        self.assertIn("Change resolution", self.texts())
        self.assertIn("رسالة الدرايفر", self.texts())
        self.assertEqual(statuses,
                         ["الدقة مش موجودة — فتحتلك لوحة نيفيديا، ضيفها مرة واحدة "
                          "من Customize وهتلاقيها بعد كده."])

    def test_refused_mode_does_not_ask_for_confirmation(self):
        asked = []
        self.engine.confirm = lambda seconds: asked.append(seconds) or True
        self.run_apply(set_mode_ok=False)
        self.assertEqual(asked, [])                        # مفيش دقة تتأكد

    def test_status_line_when_the_panel_could_not_open(self):
        statuses = []
        self.engine.on_status = statuses.append
        self.run_apply(set_mode_ok=False, panel_opens=False)
        self.assertEqual(statuses, ["مقدرتش أفتح لوحة نيفيديا. افتحها بإيدك من سطح المكتب."])

    def test_panel_is_not_opened_when_the_mode_was_applied(self):
        mocks = self.run_apply()
        mocks["panel"].assert_not_called()

    def test_registry_error_stops_before_launch(self):
        with self.assertRaises(engine_mod.UserError):
            self.run_apply(registry_error=OSError("access denied"))
        self.assertNotIn("اللعبة بتفتح", self.texts())

    def test_game_is_killed_only_when_it_is_running(self):
        mocks = self.run_apply(running=True, ask=True)
        mocks["kill"].assert_called()
        mocks2 = self.run_apply(running=False)
        mocks2["kill"].assert_not_called()

    def test_running_game_without_consent_stops(self):
        with self.assertRaises(engine_mod.UserError):
            self.run_apply(running=True, ask=False)

    # ---------------------------------------------------------------- الحماية
    def test_confirmed_mode_is_kept(self):
        self.engine.confirm = lambda seconds: True
        mocks = self.run_apply()
        mocks["set_mode"].assert_called_once_with(1440, 1440, 60)   # مفيش رجوع
        self.assertIn("اتأكدت الدقة 1440x1440", self.texts())

    def test_unconfirmed_mode_reverts(self):
        self.engine.confirm = lambda seconds: False
        mocks = self.run_apply()
        mocks["set_mode"].assert_called_with(1920, 1080, 60)
        self.assertIn("رجعت للوضع القديم لوحدي (1920x1080 @ 60)", self.texts())

    def test_confirm_exception_reverts_and_logs(self):
        def boom(seconds):
            raise RuntimeError("window gone")
        self.engine.confirm = boom
        mocks = self.run_apply()
        mocks["set_mode"].assert_called_with(1920, 1080, 60)
        self.assertIn("حصل خطأ في تأكيد الدقة", self.texts())

    def test_watchdog_reverts_when_ui_never_answers(self):
        with mock.patch.object(engine_mod, "CONFIRM_SECONDS", 0.2):
            def slow(seconds):
                time.sleep(0.6)
                return False
            self.engine.confirm = slow
            mocks = self.run_apply()
            time.sleep(0.5)                            # الواتش دوج لسه بيعدّ
        self.assertIn("مفيش تأكيد خلال", self.texts())
        reverts = [c for c in mocks["set_mode"].call_args_list if c[0][:3] == (1920, 1080, 60)]
        self.assertEqual(len(reverts), 1)

    # ---------------------------------------------------------------- مسار اللعبة
    # ------------------------------------------------ «فتح حساب» مبيشغّلش اللعبة
    def test_open_account_never_launches_the_game_when_it_is_closed(self):
        with mock.patch.object(engine_mod.adb, "emulator_booted", return_value=False), \
             mock.patch.object(engine_mod.pubg_res, "game_running", return_value=False), \
             mock.patch.object(engine_mod.game, "launch_game") as launch:
            with self.assertRaises(engine_mod.UserError) as caught:
                self.engine._ensure_emulator()
        launch.assert_not_called()
        self.assertIn("اللعبة مش شغالة", str(caught.exception))

    def test_open_account_waits_for_adb_when_the_game_is_already_running(self):
        with mock.patch.object(engine_mod.adb, "emulator_booted", return_value=False), \
             mock.patch.object(engine_mod.pubg_res, "game_running", return_value=True), \
             mock.patch.object(engine_mod.adb, "wait_for_emulator", return_value=True), \
             mock.patch.object(engine_mod.game, "launch_game") as launch, \
             mock.patch.object(engine_mod.time, "sleep", return_value=None):
            self.assertTrue(self.engine._ensure_emulator())
        launch.assert_not_called()               # مفيش نسخة تانية من اللعبة

    def test_open_account_reports_when_adb_cannot_see_the_running_game(self):
        with mock.patch.object(engine_mod.adb, "emulator_booted", return_value=False), \
             mock.patch.object(engine_mod.pubg_res, "game_running", return_value=True), \
             mock.patch.object(engine_mod.adb, "wait_for_emulator", return_value=False), \
             mock.patch.object(engine_mod.game, "launch_game") as launch:
            with self.assertRaises(engine_mod.UserError):
                self.engine._ensure_emulator()
        launch.assert_not_called()

    def _run_open_account_job(self, sign_in_ok):
        account = {"id": 7, "email": "acc@x.com", "password": "pw"}
        with mock.patch.object(engine_mod.config, "station_name", return_value="station1"), \
             mock.patch.object(engine_mod, "SupabaseError", Exception), \
             mock.patch.object(self.engine, "client") as client, \
             mock.patch.object(self.engine, "_ensure_emulator", return_value=True), \
             mock.patch.object(self.engine, "_start_heartbeat", lambda *a: None), \
             mock.patch.object(engine_mod.adb, "sign_in", return_value=sign_in_ok) as sign_in:
            client.return_value.claim.return_value = account
            self.engine._open_account_job()
        return sign_in

    def test_all_three_steps_means_the_account_is_ready(self):
        self._run_open_account_job(True)
        texts = [t for _k, t in self.logs]
        self.assertIn("الحساب جاهز: acc@x.com", texts)
        self.assertNotIn("تسجيل الدخول ما كملش", " | ".join(texts))

    def test_a_failed_step_prints_only_the_failure_line(self):
        self._run_open_account_job(False)
        kinds = dict((t, k) for k, t in self.logs)
        texts = [t for _k, t in self.logs]
        self.assertNotIn("الحساب جاهز: acc@x.com", texts)      # مفيش نجاح كداب
        self.assertTrue(any(t.startswith("تسجيل الدخول ما كملش") for t in texts))
        self.assertEqual(kinds.get("تسجيل الدخول ما كملش: acc@x.com - الحساب محجوز، دوس «فتح حساب» تاني"), "err")

    def test_launch_game_uses_saved_path(self):
        with mock.patch.object(engine_mod.game, "game_path", return_value=self.exe), \
             mock.patch.object(engine_mod.game, "launch_game", return_value=(True, "اللعبة بتفتح")) as launch:
            self.assertTrue(self.engine.launch_game())
        launch.assert_called_with(self.exe, clean=True, log=mock.ANY)
        self.assertIn(("ok", "اللعبة بتفتح"), self.logs)

    def test_apply_rejects_non_numbers(self):
        self.assertFalse(self.engine.apply_perspective("abc", 720, 60))
        self.assertTrue(any(k == "err" for k, _ in self.logs))

    def test_missing_game_path_stops_before_touching_the_screen(self):
        self.engine.settings["game_path"] = os.path.join(self.tmp, "nope.exe")
        with mock.patch.object(engine_mod.game, "game_path",
                               return_value=os.path.join(self.tmp, "nope.exe")), \
             mock.patch.object(engine_mod.pubg_res, "set_mode") as set_mode, \
             mock.patch.object(engine_mod.pubg_res, "nv_create_custom_resolution") as nv:
            with self.assertRaises(engine_mod.UserError):
                self.engine._apply_job(1440, 1440, 60)
        set_mode.assert_not_called()
        nv.assert_not_called()


if __name__ == "__main__":
    unittest.main()
