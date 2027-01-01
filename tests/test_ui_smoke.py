# -*- coding: utf-8 -*-
"""
اختبار الواجهة من غير شاشة: بنركب tkinter مزيّف ونتأكد إن النوافذ بتتبني،
وإن المفتاح بيفتح قسم الحسابات، وإن الإضافة بتتحفظ، وإن السجل بيمشي،
وإن شاشة التحميل 3 ثواني، وإن «فتح حساب» مقفول لحد ما اللعبة تشتغل بالمنظور الأساسي.

الواجهة الحقيقية محتاجة ويندوز/شاشة - الاختبار ده بيتأكد من الكود بس.
"""

import os
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# =================================================================== tkinter مزيّف
class _Widget:
    def __init__(self, master=None, **kw):
        self.master = master
        self.kw = dict(kw)
        self.packed = False
        self.items = []
        self.children = []
        self.afters = []
        self.destroyed = False
        if master is not None and hasattr(master, "children"):
            master.children.append(self)

    # هندسة
    def pack(self, *a, **k):
        self.packed = True

    def grid(self, *a, **k):
        self.packed = True

    def place(self, *a, **k):
        self.packed = True
        self.kw.setdefault("place", (a, k))

    def pack_forget(self, *a, **k):
        self.packed = False

    def place_forget(self, *a, **k):
        self.packed = False

    def pack_propagate(self, *a, **k):
        pass

    def grid_columnconfigure(self, *a, **k):
        pass

    columnconfigure = grid_columnconfigure
    rowconfigure = grid_columnconfigure

    # خصائص
    def config(self, **kw):
        self.kw.update(kw)

    configure = config

    def cget(self, key):
        return self.kw.get(key)

    def winfo_exists(self):
        return not self.destroyed

    def lift(self):
        pass

    def destroy(self):
        self.destroyed = True

    def focus_set(self):
        pass

    def focus_force(self):
        pass

    def grab_set(self):
        self.kw["grab"] = True

    def grab_release(self):
        self.kw["grab"] = False

    def title(self, text):
        self.kw["title"] = text

    def geometry(self, value):
        self.kw["geometry"] = value

    def protocol(self, name, func):
        self.kw["protocol"] = func

    def overrideredirect(self, value=True):
        self.kw["overrideredirect"] = value

    def attributes(self, *a, **k):
        self.kw["attributes"] = (a, k)
        self.attrs = getattr(self, "attrs", [])
        self.attrs.append((a, k))

    wm_attributes = attributes

    def transient(self, master=None):
        self.kw["transient"] = master

    def withdraw(self):
        self.kw["withdrawn"] = True

    def deiconify(self):
        self.kw["withdrawn"] = False

    def iconify(self):
        self.kw["iconified"] = True

    def iconbitmap(self, path=None):
        self.kw["iconbitmap"] = path

    def bind(self, sequence=None, func=None, *a, **k):
        self.binds = getattr(self, "binds", {})
        if sequence is not None:
            self.binds[sequence] = func

    def update_idletasks(self):
        pass

    def after(self, ms, func=None, *args):
        if func is not None:
            self.afters.append(func)

    def mainloop(self):
        pass

    # قياسات
    def winfo_width(self):
        return self.kw.get("width") or 900

    def winfo_height(self):
        return self.kw.get("height") or 540

    def winfo_rootx(self):
        return 100

    def winfo_rooty(self):
        return 100

    def winfo_screenwidth(self):
        return 1920

    def winfo_screenheight(self):
        return 1080

    def winfo_id(self):
        return 1

    def winfo_reqheight(self):
        return self.kw.get("reqheight", 620)

    # نصوص
    def insert(self, index, text=None, *args, **kw):
        self.items.append(text if text is not None else kw.get("values"))

    def delete(self, *a):
        self.items = []

    def see(self, *a):
        pass

    def get(self):
        return "".join(str(i) for i in self.items)

    def tag_config(self, *a, **k):
        pass

    def yview(self, *a, **k):
        pass

    def set(self, *a, **k):
        pass

    # Treeview
    def heading(self, *a, **k):
        pass

    def column(self, *a, **k):
        pass

    def get_children(self):
        return tuple()

    def selection(self):
        return tuple()

    # Canvas
    def create_image(self, *a, **k):
        return 1

    def create_text(self, *a, **k):
        return 2

    def create_rectangle(self, *a, **k):
        return 3

    def create_line(self, *a, **k):
        return 4

    def create_oval(self, *a, **k):
        return 5

    def coords(self, *a, **k):
        pass

    def itemconfig(self, *a, **k):
        pass


class _Photo:
    def __init__(self, file=None, format=None, **kw):
        self.file = file
        self.format = format

    def width(self):
        return 512

    def height(self):
        return 341

    def subsample(self, *a):
        return self


class _Style:
    def __init__(self, *a, **k):
        pass

    def configure(self, *a, **k):
        pass

    def map(self, *a, **k):
        pass

    def theme_use(self, *a, **k):
        pass


class _Root(_Widget):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)


def _install_fake_tkinter():
    tk = types.ModuleType("tkinter")
    for name in ("Frame", "Label", "LabelFrame", "Entry", "Button", "Text", "Toplevel",
                 "Checkbutton", "Canvas", "Scrollbar"):
        setattr(tk, name, type(name, (_Widget,), {}))
    tk.Tk = _Root
    tk.StringVar = lambda value="": _Var(value)
    tk.BooleanVar = lambda value=False: _Var(value)
    tk.PhotoImage = _Photo
    tk.TclError = RuntimeError

    ttk = types.ModuleType("tkinter.ttk")
    for name in ("Frame", "Label", "LabelFrame", "Entry", "Button", "Treeview",
                 "Checkbutton"):
        setattr(ttk, name, type(name, (_Widget,), {}))
    ttk.Style = _Style

    messagebox = types.ModuleType("tkinter.messagebox")
    messagebox.calls = []
    messagebox.askyesno = lambda title, body, **k: messagebox.calls.append(("askyesno", title)) or True
    messagebox.showinfo = lambda title, body, **k: messagebox.calls.append(("info", title))
    messagebox.showwarning = lambda title, body, **k: messagebox.calls.append(("warning", title))
    messagebox.showerror = lambda title, body, **k: messagebox.calls.append(("error", title))

    filedialog = types.ModuleType("tkinter.filedialog")
    filedialog.askopenfilename = lambda **k: ""

    tk.ttk, tk.messagebox, tk.filedialog = ttk, messagebox, filedialog
    sys.modules["tkinter"] = tk
    sys.modules["tkinter.ttk"] = ttk
    sys.modules["tkinter.messagebox"] = messagebox
    sys.modules["tkinter.filedialog"] = filedialog
    return messagebox


class _Var:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


# =================================================================== الاختبار
def _walk(widget):
    for child in getattr(widget, "children", []):
        yield child
        for deeper in _walk(child):
            yield deeper


class UiSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.messagebox = _install_fake_tkinter()
        import kunai_launcher
        cls.ui = kunai_launcher

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.messagebox.calls.clear()
        self.patches = [
            mock.patch("core.config.app_dir", return_value=self.tmp),
            mock.patch("core.config.bundle_dir", return_value=self.tmp),
            # الاختبار ما يلمسش الشبكة أبداً: بنقول إن المفاتيح ناقصة
            mock.patch("core.config.keys_ready",
                       return_value=(False, "المفاتيح دي فاضية في core/config.py: CAFE_KEY")),
        ]
        for p in self.patches:
            p.start()
        os.makedirs(os.path.join(self.tmp, "tools"), exist_ok=True)
        with open(os.path.join(self.tmp, "tools", "adb.exe"), "wb") as handle:
            handle.write(b"fake adb")
        self.ui.adb._adb_path = None            # نخلي الفحص يدور من الأول كل مرة
        self.root = _Root()
        self.app = self.ui.App(self.root)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_window_builds_with_defaults(self):
        self.assertEqual(self.app.w_var.get(), "1280")
        self.assertEqual(self.app.h_var.get(), "720")
        self.assertEqual(self.app.fps_var.get(), "60")
        self.assertEqual(self.app.open_btn.kw["text"], "فتح حساب")
        self.assertEqual(self.app.launch_btn.kw["text"], "العب")
        self.assertEqual(self.app.apply_btn.kw["text"], "تنفيذ")
        self.assertEqual(self.app.account_label.kw["text"], "مفيش حساب مفتوح")

    def test_window_is_borderless_900x540(self):
        self.assertTrue(self.root.kw.get("overrideredirect"))
        self.assertTrue(self.root.kw["geometry"].startswith("900x540"))
        self.assertEqual(self.app.restore_btn.kw["text"], "إرجاع المنظور")

    def test_splash_runs_three_seconds_and_closes(self):
        splash = self.app.splash
        self.assertIsNotNone(splash)
        self.assertIn(self.app.finish_splash, splash.afters)
        self.app.finish_splash()
        self.assertTrue(splash.destroyed)
        self.assertFalse(self.root.kw.get("withdrawn"))

    def test_account_gate_starts_closed(self):
        self.assertEqual(self.app.open_btn.kw["state"], "disabled")
        self.assertTrue(self.app.gate_label.kw["text"].startswith("مش جاهز"))

    def test_natural_size_is_captured_when_missing(self):
        self.assertEqual(self.app.engine.settings.get("base_width"), 0)
        with mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 60)):
            self.assertTrue(self.app.capture_natural_size())
        saved = self.ui.config.load_settings()
        self.assertEqual((saved["base_width"], saved["base_height"]), (1920, 1080))

    def test_recorded_natural_size_is_never_overwritten(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        with mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1440, 1440, 60)):
            self.assertFalse(self.app.capture_natural_size())
        self.assertEqual(self.app.engine.settings["base_width"], 1920)

    def test_gate_line_names_both_numbers(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1280, 720, 60)):
            self.app.refresh_account_gate()
        self.assertEqual(self.app.open_btn.kw["state"], "disabled")
        self.assertEqual(self.app.gate_label.kw["text"],
                         "مش جاهز: سطح المكتب 1280x720 - لازم 1920x1080")

    def test_gate_line_when_open(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 75)), \
             mock.patch.object(self.app, "emulator_mode", return_value=("ok", (1920, 1080))):
            self.app.refresh_account_gate()
        self.assertEqual(self.app.open_btn.kw["state"], "normal")
        self.assertEqual(self.app.gate_label.kw["text"],
                         "جاهز: سطح المكتب والمحاكي 1920x1080")

    def test_gate_line_names_the_emulator_size(self):
        """مقاس المحاكي مش زي الطبيعي: البوابة بتفتح (الدوسات بالنسب) والسطر بيقول المقاسين."""
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 60)), \
             mock.patch.object(self.app, "emulator_mode", return_value=("ok", (1280, 720))):
            self.app.refresh_account_gate()
        self.assertEqual(self.app.open_btn.kw["state"], "normal")
        self.assertEqual(self.app.gate_label.kw["text"],
                         "جاهز: المحاكي 1280x720 (المقاس الطبيعي 1920x1080)")

    def test_gate_line_says_adb_is_not_connected_not_a_size_mismatch(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        self.app._boot_next_try = time.time() + 60      # حلقة انتظار خلصت ولسه في تهدئة
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 60)), \
             mock.patch.object(self.app, "emulator_mode", return_value=("no_device", None)):
            self.app.refresh_account_gate()
        self.assertEqual(self.app.open_btn.kw["state"], "disabled")
        self.assertEqual(self.app.gate_label.kw["text"], "مش جاهز: adb مش شايف المحاكي")

    def test_gate_line_says_the_emulator_is_booting(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        self.app._boot_until = time.time() + 60          # المحاكي لسه بيقلع
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 60)), \
             mock.patch.object(self.app, "emulator_mode", return_value=("no_device", None)), \
             mock.patch.object(self.app, "request_adb_connect") as connect:
            self.app.refresh_account_gate()
        self.assertEqual(self.app.open_btn.kw["state"], "disabled")
        self.assertEqual(self.app.gate_label.kw["text"], "المحاكي بيقلع... استنى")
        connect.assert_not_called()                       # حلقة الإقلاع هي اللي بتحاول

    def test_gate_line_says_booting_while_the_process_is_down(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        self.app._boot_until = time.time() + 60
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=False):
            self.app.refresh_account_gate()
        self.assertEqual(self.app.gate_label.kw["text"], "المحاكي بيقلع... استنى")

    def test_launching_starts_the_boot_watch(self):
        with mock.patch.object(self.app.engine, "launch_game", return_value=True), \
             mock.patch.object(self.app, "_start_boot_watch") as watch:
            self.app.on_launch_game()
        watch.assert_called_once_with()

    def test_no_adb_device_starts_the_boot_watch_even_when_the_game_was_opened_by_hand(self):
        """مش مهم مين فتح اللعبة: البرنامج بيستنى adb لوحده ويقول «بيقلع... استنى»."""
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 60)), \
             mock.patch.object(self.app, "emulator_mode", return_value=("no_device", None)), \
             mock.patch.object(self.app, "_start_boot_watch") as watch:
            self.app.refresh_account_gate()
        self.assertEqual(self.app.gate_label.kw["text"], "المحاكي بيقلع... استنى")
        watch.assert_called_once_with()

    def test_no_adb_device_starts_a_quiet_connect_attempt(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        self.app._boot_next_try = time.time() + 60      # بعد حلقة الانتظار: المحاولة الصامتة
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 60)), \
             mock.patch.object(self.app, "emulator_mode", return_value=("no_device", None)), \
             mock.patch.object(self.app, "request_adb_connect") as connect:
            self.app.refresh_account_gate()
        connect.assert_called_once_with()
        self.assertEqual(self.app.open_btn.kw["state"], "disabled")   # البوابة لسه مقفولة

    def test_ready_but_busy_says_so(self):
        self.app.adb_preparing = True
        self.app.apply_gate(True, "جاهز: سطح المكتب والمحاكي 1920x1080")
        self.assertEqual(self.app.open_btn.kw["state"], "disabled")
        self.assertEqual(self.app.gate_label.kw["text"], "جاهز - بس فيه عملية شغالة دلوقتي")
        self.app.adb_preparing = False

    def test_connect_attempts_are_rate_limited(self):
        with mock.patch.object(self.ui.adb_boot, "ensure_connected", return_value=False) as ensure:
            self.app.request_adb_connect()
            self.app.request_adb_connect()          # في محاولة شغالة
            time.sleep(0.05)
            self.app.request_adb_connect()          # لسه في الـ20 ثانية
        self.assertEqual(ensure.call_count, 1)

    def test_the_gate_line_reaches_the_log_once_per_change(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=False):
            self.app.refresh_account_gate()
            self.app.refresh_account_gate()
            self.app.refresh_account_gate()
        lines = [str(i) for i in self.app.log_box.items if "مش جاهز" in str(i)]
        self.assertEqual(len(lines), 1)                 # مش كل 2.5 ثانية
        self.assertIn("مش جاهز: المحاكي مش شغال", lines[0])

    def test_a_change_in_the_gate_line_is_logged_again(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=False):
            self.app.refresh_account_gate()
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1366, 768, 60)):
            self.app.refresh_account_gate()
        text = "".join(str(i) for i in self.app.log_box.items)
        self.assertIn("مش جاهز: المحاكي مش شغال", text)
        self.assertIn("مش جاهز: سطح المكتب 1366x768 - لازم 1920x1080", text)

    def test_emulator_mode_is_cached_for_a_few_seconds(self):
        self.app._emu_cache = None
        with mock.patch.object(self.ui.adb, "emulator_size",
                               return_value=("ok", (1920, 1080))) as size:
            self.assertEqual(self.app.emulator_mode(), ("ok", (1920, 1080)))
            self.assertEqual(self.app.emulator_mode(), ("ok", (1920, 1080)))
        self.assertEqual(size.call_count, 1)

    def test_account_gate_opens_only_at_recorded_size(self):
        self.app.engine.settings["base_width"] = 1920
        self.app.engine.settings["base_height"] = 1080
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=False), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 60)):
            self.app.refresh_account_gate()
            self.assertEqual(self.app.open_btn.kw["state"], "disabled")
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1440, 1440, 60)):
            self.app.refresh_account_gate()
            self.assertEqual(self.app.open_btn.kw["state"], "disabled")
        with mock.patch.object(self.ui.pubg_res, "game_running", return_value=True), \
             mock.patch.object(self.ui.pubg_res, "current_mode", return_value=(1920, 1080, 60)), \
             mock.patch.object(self.app, "emulator_mode", return_value=("ok", (1920, 1080))):
            self.app.refresh_account_gate()
            self.assertEqual(self.app.open_btn.kw["state"], "normal")

    def test_account_open_disables_the_button(self):
        self.app.on_state({"email": "acc@x.com"}, False)
        self.assertEqual(self.app.open_btn.kw["state"], "disabled")
        self.assertEqual(self.app.close_btn.kw["state"], "normal")

    def test_key_gate_blocks_wrong_key(self):
        self.app.open_settings()
        self.app.key_var.set("wrong")
        self.app.unlock_accounts()
        self.assertIn(("error", "مفتاح غلط"), self.messagebox.calls)
        self.assertFalse(self.app.accounts_frame.packed)

    def test_key_gate_opens_accounts(self):
        self.app.open_settings()
        self.app.key_var.set(self.ui.config.read_key())
        self.app.unlock_accounts()
        self.assertTrue(self.app.accounts_frame.packed)
        self.assertIn("المفاتيح", self.app.accounts_note.kw["text"])   # مفيش مفاتيح Supabase

    def test_add_account_saves_locally(self):
        self.app.open_settings()
        self.app.key_var.set(self.ui.config.read_key())
        self.app.unlock_accounts()
        self.app.new_email.set("acc@x.com")
        self.app.new_pass.set("pw")
        self.app.add_account()
        rows = self.ui.config.load_accounts()
        self.assertEqual(rows, [{"email": "acc@x.com", "password": "pw"}])
        self.assertEqual(self.app.new_email.get(), "")

    def test_settings_window_is_topmost_and_keeps_main_in_place(self):
        before = self.root.kw.get("geometry")
        self.app.open_settings()
        win = self.app.settings_win
        self.assertEqual(win.kw["attributes"][0], ("-topmost", True))
        self.assertEqual(self.root.kw.get("geometry"), before)

    def test_settings_is_owned_transient_of_main(self):
        self.app.open_settings()
        win = self.app.settings_win
        self.assertIs(win.kw["transient"], self.root)

    def test_settings_centres_on_the_main_window_not_the_screen(self):
        self.app.open_settings()
        geometry = self.app.settings_win.kw["geometry"]
        self.assertTrue(geometry.startswith("640x"))
        # الشاشة 1920 والرئيسية على 100: النص على الرئيسية = 230 مش 640
        self.assertIn("+230+", geometry)

    def test_settings_reasserts_topmost_on_focus(self):
        self.app.open_settings()
        win = self.app.settings_win

        def topmost_calls():
            return [c for c in win.attrs if c[0] == ("-topmost", True)]

        self.assertTrue(topmost_calls())                 # اتطبقت وقت الفتح
        applied = len(topmost_calls())
        self.assertIn("<FocusIn>", win.binds)            # مربوطة على رجوع الأولوية
        win.binds["<FocusIn>"](None)
        self.assertEqual(len(topmost_calls()), applied + 1)

    def test_settings_grab_released_and_topmost_cleared_on_close(self):
        self.app.open_settings()
        win = self.app.settings_win
        self.assertTrue(win.kw.get("grab"))
        self.app.close_settings()
        self.assertFalse(win.kw.get("grab"))
        self.assertIsNone(self.app.settings_win)
        self.assertEqual(win.attrs[-1][0], ("-topmost", False))
        # فتحها تاني بيبني نافذة جديدة
        self.app.open_settings()
        self.assertIsNot(self.app.settings_win, win)

    def test_no_fonts_folder_means_no_registration(self):
        self.assertEqual(self.ui.register_private_fonts(), [])
        self.assertEqual(self.ui.fonts_dir(), os.path.join(self.tmp, "assets", "fonts"))

    def test_font_choice_and_source(self):
        fake = types.ModuleType("tkinter.font")
        fake.families = lambda root: ("Segoe UI", "Cairo")
        sys.modules["tkinter.font"] = fake
        try:
            self.assertEqual(self.ui.pick_ui_font(self.root, ["C:/x/assets/fonts/c.ttf"]),
                             ("Cairo", "assets\\fonts"))
            self.assertEqual(self.ui.pick_ui_font(self.root, []), ("Cairo", "system"))
            fake.families = lambda root: ("Segoe UI", "Cairo SemiBold")
            self.assertEqual(self.ui.pick_ui_font(self.root, []), ("Cairo SemiBold", "system"))
            fake.families = lambda root: ("Segoe UI", "Tahoma")
            self.assertEqual(self.ui.pick_ui_font(self.root, []), ("Segoe UI", "system"))
        finally:
            del sys.modules["tkinter.font"]
        self.assertEqual(self.ui.UI_FONT, "Segoe UI")     # مفيش خط خاص: زي ما هو

    def test_network_modules_self_check(self):
        self.assertEqual(self.ui.network_modules_ok(), [])
        with mock.patch.object(self.ui, "NET_MODULES",
                               ("json", "totally_missing_module_xyz")):
            missing = self.ui.network_modules_ok()
        self.assertEqual(len(missing), 1)
        self.assertIn("totally_missing_module_xyz", missing[0])
        self.assertIn("مكتبات الشبكة: تمام",
                      "".join(str(item) for item in self.app.log_box.items))

    def test_startup_logs_the_font_line(self):
        self.assertTrue(any(str(item).startswith("الخط المستخدم:")
                            for item in self.app.log_box.items))
        self.assertIn("من النظام", "".join(str(i) for i in self.app.log_box.items))

    def test_background_scale_pairs(self):
        # 1200x720 في 900x540 = تلت تربع بالظبط
        self.assertEqual(self.ui.fit_scale(1200, 720, 900, 540), (3, 4))
        self.assertEqual(self.ui.fit_scale(2400, 1440, 900, 540), (3, 8))
        # صورة صغيرة بتتكبر: أكبر حاجة بتدخل
        self.assertEqual(self.ui.fit_scale(100, 60, 900, 540), (8, 1))
        # مفيش نسبة بتدخل: بترجع None (وبتتعرض زي ما هي في النص)
        self.assertIsNone(self.ui.fit_scale(5000, 5000, 900, 540))
        self.assertIsNone(self.ui.fit_scale(0, 0, 900, 540))

    def test_background_image_is_scaled_not_cropped(self):
        os.makedirs(os.path.join(self.tmp, "assets"), exist_ok=True)
        with open(os.path.join(self.tmp, "assets", "background.png"), "wb") as handle:
            handle.write(b"not-a-real-png")
        root = _Root()
        app = self.ui.App(root)
        # الصورة الوهمية بترجع 512x341 من الـ PhotoImage المزيف: لازم تتحط في النص
        self.assertIsNotNone(app.bg_photo)
        self.assertIs(app.bg_photo, app._bg_layers[-1])

    def test_assets_found_next_to_exe_or_in_project(self):
        # جنب الـ exe الأول
        os.makedirs(os.path.join(self.tmp, "dist", "assets"), exist_ok=True)
        with mock.patch("core.config.app_dir", return_value=os.path.join(self.tmp, "dist")):
            self.assertEqual(self.ui.assets_dir(),
                             os.path.join(self.tmp, "dist", "assets"))
        # وإلا فولدر المشروع (أب فولدر الـ exe)
        os.makedirs(os.path.join(self.tmp, "assets"), exist_ok=True)
        with mock.patch("core.config.app_dir", return_value=os.path.join(self.tmp, "dist2")):
            self.assertEqual(self.ui.assets_dir(), os.path.join(self.tmp, "assets"))

    def test_log_drawer_toggles(self):
        self.assertFalse(self.app.log_visible)
        self.app.toggle_log()
        self.assertTrue(self.app.log_visible)
        self.assertTrue(self.app.log_card.packed)
        self.app.toggle_log()
        self.assertFalse(self.app.log_visible)
        self.assertFalse(self.app.log_card.packed)

    def test_log_and_state_reach_widgets(self):
        self.app.log_threadsafe("اتحجز الحساب", "ok")
        self.app.state_threadsafe({"email": "acc@x.com"}, False)
        self.app.pump()
        self.assertIn("[تمام] اتحجز الحساب\n", self.app.log_box.items)
        self.assertEqual(self.app.account_label.kw["text"], "الحساب: acc@x.com")

    def test_apply_reads_the_three_fields(self):
        self.app.w_var.set("1440")
        self.app.h_var.set("1440")
        self.app.fps_var.set("60")
        with mock.patch.object(self.app.engine, "apply_perspective") as apply:
            self.app.on_apply()
        apply.assert_called_once_with("1440", "1440", "60")

    def test_buttons_call_the_same_engine_calls(self):
        with mock.patch.object(self.app.engine, "launch_game") as launch, \
             mock.patch.object(self.app.engine, "close_account") as close_acc, \
             mock.patch.object(self.app.engine, "restore_screen") as restore:
            self.app.on_launch_game()
            self.app.on_close_account()
            self.app.on_restore()
        launch.assert_called_once_with()
        close_acc.assert_called_once_with()
        restore.assert_called_once_with()
        # «فتح حساب» بيمر بتجهيز adb الأول
        with mock.patch.object(self.app.engine, "open_account") as open_acc:
            self._open_account_and_wait(wait_for=open_acc)
        open_acc.assert_called_once_with()

    def _build_ask_dialog(self):
        """بينفذ الحاجة المتجدولة اللي بتبني نافذة التأكيد (after 0)."""
        if self.app.ask_win is None:
            self.root.afters.pop()()            # آخر حاجة اتجدولت = بناء النافذة
        return self.app.ask_win

    def _open_account_and_wait(self, prepare_ok=True, confirm=True, wait_for=None):
        """بيدوس الزرار (مرتين لو confirm)، وبعدها يستنى الـ thread اللي بيجهز adb.

        wait_for: mock (زي engine.open_account) بنستنى لحد ما يتنادى كمان،
        لأن adb_preparing بيرجع False قبل النداء عليه بكام ميكروثانية.
        """
        with mock.patch.object(self.ui.adb_boot, "prepare", return_value=prepare_ok):
            self.app.on_open_account()
            if confirm:
                self.app.on_open_account()       # الدوسة التانية = تأكيد
            for _ in range(600):
                done = not self.app.adb_preparing
                if done and (wait_for is None or wait_for.called):
                    break
                time.sleep(0.01)
            time.sleep(0.1)                  # الـ thread بيكتب سطر الحالة بعد الـ finally
            self.app.pump()                  # نقرا اللي الـ thread بعته

    def test_open_account_switches_to_the_game_and_never_launches_it(self):
        with mock.patch.object(self.app, "bring_game_forward") as bring, \
             mock.patch.object(self.app.engine, "open_account") as open_acc, \
             mock.patch.object(self.app.engine, "launch_game") as launch:
            self._open_account_and_wait(wait_for=open_acc)
        bring.assert_called_once_with()          # يقلب على اللعبة الأول
        open_acc.assert_called_once_with()       # وبعدها نفس خطوات المحرك
        launch.assert_not_called()               # مفيش تشغيل ولا إعادة تشغيل
        self.assertFalse(self.app.adb_preparing)

    def test_open_account_stops_when_adb_cannot_connect(self):
        with mock.patch.object(self.app.engine, "open_account") as open_acc:
            self._open_account_and_wait(prepare_ok=False)
        open_acc.assert_not_called()
        self.assertIn("adb مش شايف المحاكي", self.app.status_label.kw["text"])

    def test_first_press_only_arms_the_button(self):
        with mock.patch.object(self.ui.adb_boot, "prepare") as prepare, \
             mock.patch.object(self.app, "bring_game_forward") as bring:
            self.app.on_open_account()
        self.assertEqual(self.app.open_btn.kw["text"], "متأكد؟ اضغط تاني")
        self.assertIn("مستني تأكيد تاني على الزرار ...",
                      "".join(str(i) for i in self.app.log_box.items))
        prepare.assert_not_called()
        bring.assert_not_called()
        self.assertFalse(self.app.adb_preparing)

    def test_first_press_opens_no_window_at_all(self):
        before = len(list(_walk(self.root)))
        self.app.on_open_account()
        self.assertEqual(len(list(_walk(self.root))), before)   # مفيش Toplevel خالص
        self.assertGreater(self.app._confirm_deadline, time.time())   # مؤقت على الرئيسية

    def test_second_press_runs_the_flow(self):
        with mock.patch.object(self.ui.adb_boot, "prepare", return_value=True), \
             mock.patch.object(self.app, "bring_game_forward") as bring, \
             mock.patch.object(self.app.engine, "open_account") as open_acc:
            self._open_account_and_wait(wait_for=open_acc)
        bring.assert_called_once_with()
        open_acc.assert_called_once_with()
        text = "".join(str(i) for i in self.app.log_box.items)
        self.assertIn("ماشي، ببدأ تسجيل الدخول", text)
        self.assertEqual(self.app.open_btn.kw["text"], "فتح حساب")

    def test_confirm_expires_and_nothing_happens(self):
        with mock.patch.object(self.ui.adb_boot, "prepare") as prepare, \
             mock.patch.object(self.app, "bring_game_forward") as bring:
            self.app.on_open_account()                 # أول دوسة
            self.app._confirm_deadline = time.time() - 1   # عدّت الـ3 ثواني
            self.app._confirm_expired()
        prepare.assert_not_called()
        bring.assert_not_called()
        self.assertEqual(self.app.open_btn.kw["text"], "فتح حساب")
        self.assertIn("اتلغى - مفيش تأكيد",
                      "".join(str(i) for i in self.app.log_box.items))

    def test_a_late_old_timer_does_not_cancel_a_new_confirm(self):
        with mock.patch.object(self.ui.adb_boot, "prepare") as prepare:
            self.app.on_open_account()                 # تسليح أول
            self.app._confirm_deadline = time.time() - 1
            self.app._confirm_expired()                # خلص الأول
            self.app.on_open_account()                 # تسليح تاني
            self.app._confirm_expired()                # المؤقت القديم اتأخر وجا دلوقتي
            self.assertEqual(self.app.open_btn.kw["text"], "متأكد؟ اضغط تاني")
            self.assertGreater(self.app._confirm_deadline, time.time())
        prepare.assert_not_called()

    def test_closing_gate_takes_the_confirm_down_with_it(self):
        self.app.on_open_account()
        self.assertEqual(self.app.open_btn.kw["text"], "متأكد؟ اضغط تاني")
        self.app.apply_gate(False, "مقفول: اللعبة مش شغالة")
        self.assertEqual(self.app.open_btn.kw["text"], "فتح حساب")
        self.assertEqual(self.app._confirm_deadline, 0.0)

    def test_a_broken_handler_is_logged_and_the_app_stays(self):
        with mock.patch.object(self.app, "_arm_confirm", side_effect=RuntimeError("بوم")), \
             mock.patch.object(self.ui.adb_boot, "prepare") as prepare:
            self.app.on_open_account()
        prepare.assert_not_called()
        self.assertFalse(self.app.adb_preparing)
        self.assertIn("مشكلة في زرار فتح حساب",
                      "".join(str(i) for i in self.app.log_box.items))

    def test_watchdog_says_when_the_ui_stopped_ticking(self):
        self.app.busy = True
        self.app._heartbeat = time.time() - 10          # الواجهة ما دقّتش 10 ثواني
        self.assertTrue(self.app._watchdog_check())
        self.app.pump()                                 # السطر يظهر لما ترجع تدق
        self.assertIn("الواجهة واقفة - فيه حاجة عمالة تمنعها",
                      "".join(str(i) for i in self.app.log_box.items))
        self.assertFalse(self.app._watchdog_check())    # سطر واحد بس للسكة

    def test_watchdog_is_quiet_when_the_ui_is_fine(self):
        self.app.busy = True
        self.app._heartbeat = time.time()
        self.assertFalse(self.app._watchdog_check())

    def test_crash_line_names_the_exception_and_the_function(self):
        self.ui.install_crash_handlers(self.app)
        try:
            raise ValueError("مشكلة في الاختبار")
        except ValueError:
            exc_type, exc, tb = sys.exc_info()
        self.app.root.report_callback_exception(exc_type, exc, tb)
        line = [str(item) for item in self.app.log_box.items if "خطأ غير متوقع" in str(item)][0]
        self.assertIn("ValueError", line)
        self.assertIn("مشكلة في الاختبار", line)
        self.assertIn("test_crash_line", line)          # اسم الدالة اللي وقع فيها
        self.assertEqual(line.strip().count("\n"), 0)   # سطر واحد

    def test_hotkey_event_brings_the_launcher_up(self):
        with mock.patch.object(self.app, "show_above_game") as show:
            self.app.events.put(("hotkey",))
            self.app.pump()
        show.assert_called_once_with()

    def test_hotkey_text_is_visible(self):
        self.assertIn("Ctrl+Alt+K", self.app.hotkey_label.kw["text"])

    def test_pin_toggles_topmost_on_the_main_window(self):
        self.assertFalse(self.app.pinned)
        self.app.toggle_pin()
        self.assertTrue(self.app.pinned)
        self.assertEqual(self.root.attrs[-1][0], ("-topmost", True))
        self.app.toggle_pin()
        self.assertFalse(self.app.pinned)
        self.assertEqual(self.root.attrs[-1][0], ("-topmost", False))

    def test_dragging_the_titlebar_moves_the_window(self):
        press = self.app.titlebar.binds["<ButtonPress-1>"]
        move = self.app.titlebar.binds["<B1-Motion>"]
        press(types.SimpleNamespace(x_root=500, y_root=400))      # مفيش استثناء
        move(types.SimpleNamespace(x_root=530, y_root=420))
        # النافذة كانت على 100,100 → الفرق (400,300) → الحركة (130,120)
        self.assertEqual(self.root.kw["geometry"], "+130+120")

    def test_dragging_the_settings_window_moves_it(self):
        self.app.open_settings()
        win = self.app.settings_win
        win.kw["geometry"] = "640x620+230+220"
        bar = [c for c in _walk(win) if "<ButtonPress-1>" in getattr(c, "binds", {})][0]
        bar.binds["<ButtonPress-1>"](types.SimpleNamespace(x_root=300, y_root=300))
        bar.binds["<B1-Motion>"](types.SimpleNamespace(x_root=320, y_root=310))
        self.assertEqual(win.kw["geometry"], "+120+110")

    def test_adb_missing_is_said_clearly_and_blocks_only_open_account(self):
        with mock.patch.object(self.ui.adb_boot, "choose_adb", return_value=("", "")):
            self.app.adb_binary = ""
            self.app._adb_checked_at = 0
            self.assertFalse(self.app.adb_ready())
            self.app.log_adb_state()
            self.assertIn("adb مش موجود", self.app.status_label.kw["text"])
            self.assertEqual(self.app.account_gate()[1], self.ui.ADB_MISSING_SHORT)
            with mock.patch.object(self.app.engine, "open_account") as open_acc, \
                 mock.patch.object(self.app, "bring_game_forward") as bring:
                self.app.on_open_account()
            open_acc.assert_not_called()          # مفيش محاولة ولا قائمة مسارات
            bring.assert_not_called()
        self.assertIn("adb مش موجود", "".join(str(i) for i in self.app.log_box.items))

    def test_title_match_never_picks_a_browser(self):
        self.assertFalse(self.ui.title_looks_like_game(
            "ninjadiscord40-jpg/AccPubg - Google Chrome"))
        self.assertTrue(self.ui.title_looks_like_game("GameLoop"))
        self.assertTrue(self.ui.title_looks_like_game("PUBG MOBILE"))
        self.assertFalse(self.ui.title_looks_like_game(""))

    def test_game_pids_reads_tasklist(self):
        rows = ('"AndroidEmulatorEn.exe","4242","Console","1","500,000 K"\n'
                '"chrome.exe","777","Console","1","90,000 K"')
        with mock.patch.object(self.ui.adb, "run", return_value=(True, rows)):
            pids = self.app.game_pids()
        self.assertEqual(pids, {4242: "AndroidEmulatorEn.exe"})

    def test_bring_game_forward_uses_the_process_not_the_title(self):
        with mock.patch.object(self.app, "game_pids",
                               return_value={4242: "AndroidEmulatorEn.exe"}), \
             mock.patch.object(self.app, "window_for_pids",
                               return_value=(5, "whatever", 4242)), \
             mock.patch.object(self.app, "raise_window") as raise_win, \
             mock.patch.object(self.app, "window_by_title") as by_title:
            self.assertTrue(self.app.bring_game_forward())
        raise_win.assert_called_once_with(5)
        by_title.assert_not_called()
        self.assertIn("AndroidEmulatorEn.exe (pid 4242)",
                      "".join(str(i) for i in self.app.log_box.items))

    def test_bring_game_forward_falls_back_to_the_title(self):
        with mock.patch.object(self.app, "game_pids", return_value={}), \
             mock.patch.object(self.app, "window_for_pids", return_value=(None, "", 0)), \
             mock.patch.object(self.app, "window_by_title",
                               return_value=(7, "GameLoop")), \
             mock.patch.object(self.app, "raise_window") as raise_win:
            self.assertTrue(self.app.bring_game_forward())
        raise_win.assert_called_once_with(7)
        self.assertIn("بالنافذة: GameLoop", "".join(str(i) for i in self.app.log_box.items))

    def test_confirm_dialog_button_keeps_mode(self):
        done, answer = threading.Event(), {"value": False}
        self.app.show_confirm(15, done, answer)
        win = self.root.children[-1]
        button = [c for c in _walk(win) if "command" in c.kw][0]
        button.kw["command"]()
        self.assertTrue(done.is_set())
        self.assertTrue(answer["value"])

    def test_confirm_dialog_times_out(self):
        done, answer = threading.Event(), {"value": False}
        self.app.show_confirm(2, done, answer)
        win = self.root.children[-1]
        for _ in range(2):                                  # نداء العدّاد مرتين
            win.afters.pop(0)()
        self.assertTrue(done.is_set())
        self.assertFalse(answer["value"])

    def test_confirm_threadsafe_pumps_the_dialog(self):
        self.app.confirm_threadsafe  # موجودة ومربوطة بالمحرك
        self.assertIs(self.app.engine.confirm.__func__, self.ui.App.confirm_threadsafe)

    def test_clean_before_launch_setting_is_saved(self):
        self.app.open_settings()
        self.assertTrue(self.app.clean_var.get())          # افتراضي مفتوح
        self.app.clean_var.set(False)
        self.app.save_settings()
        self.assertFalse(self.ui.config.load_settings()["clean_before_launch"])

    def test_startup_logs_the_taps_file(self):
        text = "".join(str(item) for item in self.app.log_box.items)
        self.assertIn("أرقام الدوسات:", text)
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "settings", "taps.json")))

    def test_screenshot_button_saves_the_screen(self):
        self.app.open_settings()
        with mock.patch.object(self.ui.adb, "save_screen",
                               return_value="/tmp/screen.png"), \
             mock.patch.object(self.ui.adb, "screen_size", return_value=(1280, 720)):
            self.app.save_screen_shot()
            for _ in range(300):
                if not self.app.events.empty():
                    break
                time.sleep(0.01)
            self.app.pump()
        self.assertIn("صورة الشاشة: /tmp/screen.png (1280x720)",
                      "".join(str(item) for item in self.app.log_box.items))

    def test_screenshot_button_says_when_there_is_no_device(self):
        self.app.open_settings()
        with mock.patch.object(self.ui.adb, "save_screen", return_value=""):
            self.app.save_screen_shot()
            for _ in range(300):
                if not self.app.events.empty():
                    break
                time.sleep(0.01)
            self.app.pump()
        self.assertIn("مقدرتش أجيب صورة الشاشة",
                      "".join(str(item) for item in self.app.log_box.items))

    def test_settings_save_writes_file(self):
        self.app.open_settings()
        self.app.game_var.set(r"D:\GameLoop\PUBGMobile.exe")
        self.app.base_w.set("1920")
        self.app.base_h.set("1080")
        self.app.base_hz.set("60")
        self.app.save_settings()
        saved = self.ui.config.load_settings()
        self.assertEqual(saved["game_path"], r"D:\GameLoop\PUBGMobile.exe")
        self.assertEqual((saved["base_width"], saved["base_height"], saved["base_hz"]),
                         (1920, 1080, 60))


if __name__ == "__main__":
    unittest.main()
