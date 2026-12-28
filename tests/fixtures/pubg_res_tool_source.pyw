# -*- coding: utf-8 -*-
"""
PUBG / GameLoop Resolution Tool
- بيغير دقة الويندوز (الطول/العرض/الفريمات Hz)
- بيكتب نفس الدقة جوه إعدادات GameLoop (VMResWidth / VMResHeight)  => المنظور جوه اللعبة
- بيفتح D:\\GameLoop\\PUBGMobile.exe
- بيختفي في شريط المهام، ولما اللعبة تتقفل بيرجّع الدقة القديمة
مفيش أي مكتبات خارجية، بايثون عادي بس.
"""
import os
import sys
import json
import time
import ctypes
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

IS_WIN = os.name == "nt"
if IS_WIN:
    import winreg

DEFAULT_EXE = r"D:\GameLoop\PUBGMobile.exe"
CFG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PubgResTool")
CFG_FILE = os.path.join(CFG_DIR, "config.json")

REG_PATH = r"Software\Tencent\MobileGamePC"          # HKCU
SCALING_ROOT = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers\Configuration"  # HKLM

# عمليات GameLoop (بنقفلها قبل التعديل لأن اللعبة بتكتب الريجستري تاني وهي بتقفل)
GAME_PROCS = [
    "AndroidEmulatorEn.exe", "AndroidEmulatorEx.exe", "aow_exe.exe",
    "AppMarket.exe", "TBSWebRenderer.exe", "GameLoop.exe", "PUBGMobile.exe",
    "TenSafe.exe", "bugreport.exe",
]
# لو واحدة من دول شغالة يبقى اللعبة شغالة
WATCH_PROCS = ["androidemulatoren.exe", "androidemulatorex.exe", "aow_exe.exe", "pubgmobile.exe"]

PRESETS = ["1024x576", "1280x720", "1280x800", "1280x960", "1440x1080", "1600x900",
           "1680x1050", "1920x1080", "1024x768", "800x600"]
HZ_LIST = ["60"]  # يتم تحديثها ديناميكيًا حسب أوضاع الشاشة الفعلية

NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW


# ----------------------------------------------------------------- Windows helpers
class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", ctypes.c_wchar * 32),
        ("dmSpecVersion", ctypes.c_ushort),
        ("dmDriverVersion", ctypes.c_ushort),
        ("dmSize", ctypes.c_ushort),
        ("dmDriverExtra", ctypes.c_ushort),
        ("dmFields", ctypes.c_uint32),
        ("dmPositionX", ctypes.c_int32),
        ("dmPositionY", ctypes.c_int32),
        ("dmDisplayOrientation", ctypes.c_uint32),
        ("dmDisplayFixedOutput", ctypes.c_uint32),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_wchar * 32),
        ("dmLogPixels", ctypes.c_ushort),
        ("dmBitsPerPel", ctypes.c_uint32),
        ("dmPelsWidth", ctypes.c_uint32),
        ("dmPelsHeight", ctypes.c_uint32),
        ("dmDisplayFlags", ctypes.c_uint32),
        ("dmDisplayFrequency", ctypes.c_uint32),
        ("dmICMMethod", ctypes.c_uint32),
        ("dmICMIntent", ctypes.c_uint32),
        ("dmMediaType", ctypes.c_uint32),
        ("dmDitherType", ctypes.c_uint32),
        ("dmReserved1", ctypes.c_uint32),
        ("dmReserved2", ctypes.c_uint32),
        ("dmPanningWidth", ctypes.c_uint32),
        ("dmPanningHeight", ctypes.c_uint32),
    ]


DM_PELSWIDTH, DM_PELSHEIGHT, DM_DISPLAYFREQUENCY = 0x80000, 0x100000, 0x400000
ENUM_CURRENT_SETTINGS = -1


def _new_dm():
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(DEVMODEW)
    return dm


def current_mode():
    dm = _new_dm()
    if not ctypes.windll.user32.EnumDisplaySettingsW(None, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
        return None
    return dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency


def list_modes():
    modes, i = set(), 0
    dm = _new_dm()
    while ctypes.windll.user32.EnumDisplaySettingsW(None, i, ctypes.byref(dm)):
        modes.add((dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency))
        i += 1
    return modes


def set_mode(w, h, hz):
    """يغير دقة الشاشة (مؤقت لحد ريستارت). بيرجع True لو نجح."""
    attempts = [True, False] if hz else [False]
    for with_hz in attempts:
        dm = _new_dm()
        ctypes.windll.user32.EnumDisplaySettingsW(None, ENUM_CURRENT_SETTINGS, ctypes.byref(dm))
        dm.dmPelsWidth, dm.dmPelsHeight = w, h
        dm.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT
        if with_hz:
            dm.dmDisplayFrequency = hz
            dm.dmFields |= DM_DISPLAYFREQUENCY
        if ctypes.windll.user32.ChangeDisplaySettingsExW(None, ctypes.byref(dm), None, 0, None) == 0:
            return True
    return False


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate_and_exit():
    if getattr(sys, "frozen", False):
        exe, args = sys.executable, sys.argv[1:]
    else:
        exe = sys.executable
        if exe.lower().endswith("python.exe"):
            exe = exe[:-10] + "pythonw.exe"
        args = [os.path.abspath(sys.argv[0])] + sys.argv[1:]
    params = " ".join('"%s"' % a for a in args)
    ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    sys.exit(0)


def run_hidden(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, errors="ignore",
                          creationflags=NO_WINDOW if IS_WIN else 0)


def game_running():
    out = run_hidden(["tasklist", "/FO", "CSV", "/NH"]).stdout.lower()
    return any(p in out for p in WATCH_PROCS)


def kill_game():
    for p in GAME_PROCS:
        run_hidden(["taskkill", "/F", "/T", "/IM", p])


# ----------------------------------------------------------------- NVIDIA custom resolution (NVAPI)
# التركيب متأكد منه من فحص الدرايفر على جهاز المستخدم:
#   NV_TIMING = 96 bytes ، NV_CUSTOM_DISPLAY = 144 bytes
NV_IDS = {
    "Initialize": 0x0150E828, "Unload": 0xD22BDD7E, "GetErrorMessage": 0x6C2D048C,
    "GetDisplayId": 0xAE457190, "Try": 0x1F7DB630, "Save": 0x49882876, "Revert": 0xBF6C1762,
}
NV_TIMING_FMT = "<5HBx5HBxH2xI" + "I" + "H2x" + "II" + "H2x" + "I" + "40s"   # NV_TIMING + NV_TIMINGEXT
NV_STATUS_CUST = 0x40001C00     # القيمة اللي الدرايفر نفسه رجّعها لتوقيت مخصص
NV_FORMAT_A8R8G8B8 = 21


def cvt_rb_timing(w, h, hz):
    """توقيت CVT Reduced-Blanking (v1) — نفس اللي نيفيديا بتستخدمه في الوضع Automatic."""
    import math
    ratio = w / h
    if abs(ratio - 4 / 3) < 0.02:
        vsync = 4
    elif abs(ratio - 16 / 9) < 0.02:
        vsync = 5
    elif abs(ratio - 16 / 10) < 0.02:
        vsync = 6
    elif abs(ratio - 5 / 4) < 0.02 or abs(ratio - 15 / 9) < 0.02:
        vsync = 7
    else:
        vsync = 10
    h_total = w + 160
    h_period = ((1e6 / hz) - 460.0) / h          # microseconds
    vbi = int(math.floor(460.0 / h_period)) + 1
    vbi = max(vbi, 3 + vsync + 6)
    v_total = h + vbi
    pclk = math.floor(hz * h_total * v_total / 250000.0) * 250000.0   # Hz, خطوة 0.25MHz
    return dict(w=w, h=h, h_total=h_total, h_fp=48, h_sw=32, v_total=v_total, v_fp=3,
                v_sw=vsync, pclk=pclk, rr=pclk / (h_total * v_total))


def build_nv_custom_display(t, depth, color_fmt, status):
    import struct as st
    buf = bytearray(144)
    st.pack_into("<IIIII4fff", buf, 0, 144 | (1 << 16), t["w"], t["h"], depth, color_fmt,
                 0.0, 0.0, 1.0, 1.0, 1.0, 1.0)
    name = ("CUST:%dx%dx%.3fHz" % (t["w"], t["h"], t["rr"])).encode("ascii")
    st.pack_into(NV_TIMING_FMT, buf, 44,
                 t["w"], 0, t["h_fp"], t["h_sw"], t["h_total"], 0,          # H: visible,border,fp,sw,total,pol(+)
                 t["h"], 0, t["v_fp"], t["v_sw"], t["v_total"], 1,          # V: ... pol(-)
                 0, int(round(t["pclk"] / 10000.0)),                        # interlaced, pclk (10kHz)
                 0, int(round(t["rr"])), int(round(t["rr"] * 1000)), 0, 1,  # ext: flag, rr, rrx1k, aspect, rep
                 status, name)
    return buf


def nv_create_custom_resolution(w, h, hz):
    """بيضيف دقة مخصصة في درايفر نيفيديا. بيرجع (نجح؟، رسالة تقنية)."""
    if not IS_WIN:
        return False, "not windows"
    try:
        dll = ctypes.CDLL("nvapi64.dll" if ctypes.sizeof(ctypes.c_void_p) == 8 else "nvapi.dll")
    except OSError as e:
        return False, "مفيش درايفر نيفيديا (%s)" % e
    qi = dll.nvapi_QueryInterface
    qi.restype = ctypes.c_void_p
    qi.argtypes = [ctypes.c_uint32]
    fn = {k: qi(v) for k, v in NV_IDS.items()}
    if not all(fn.values()):
        return False, "الدرايفر ناقص دوال: " + ", ".join(k for k, v in fn.items() if not v)

    def call(name, argtypes, *args):
        return ctypes.CFUNCTYPE(ctypes.c_int, *argtypes)(fn[name])(*args)

    def err(rc):
        b = ctypes.create_string_buffer(64)
        call("GetErrorMessage", [ctypes.c_int, ctypes.c_void_p], rc, b)
        return "%d %s" % (rc, b.value.decode("ascii", "replace"))

    rc = call("Initialize", [])
    if rc != 0:
        return False, "Initialize: " + err(rc)
    try:
        class DD(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_uint32), ("DeviceName", ctypes.c_wchar * 32),
                        ("DeviceString", ctypes.c_wchar * 128), ("StateFlags", ctypes.c_uint32),
                        ("DeviceID", ctypes.c_wchar * 128), ("DeviceKey", ctypes.c_wchar * 128)]
        name, i = None, 0
        while True:
            d = DD()
            d.cb = ctypes.sizeof(d)
            if not ctypes.windll.user32.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
                break
            if d.StateFlags & 4:
                name = d.DeviceName
                break
            i += 1
        did = ctypes.c_uint32(0)
        rc = call("GetDisplayId", [ctypes.c_char_p, ctypes.c_void_p], (name or "").encode("ascii"), ctypes.byref(did))
        if rc != 0 or not did.value:
            return False, "GetDisplayId: " + err(rc)
        ids = (ctypes.c_uint32 * 1)(did.value)
        t = cvt_rb_timing(w, h, hz)
        last = ""
        for depth, fmt in ((32, NV_FORMAT_A8R8G8B8), (0, 0)):
            for status in (NV_STATUS_CUST, 0):
                buf = build_nv_custom_display(t, depth, fmt, status)
                cb = (ctypes.c_char * len(buf)).from_buffer(buf)
                rc = call("Try", [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p], ids, 1, ctypes.byref(cb))
                if rc != 0:
                    last = "Try(depth=%d,status=0x%X): %s" % (depth, status, err(rc))
                    continue
                rc = call("Save", [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32], ids, 1, 1, 1)
                if rc == 0:
                    return True, "تمت إضافة %dx%d @ %.2fHz (pclk %.1fMHz)" % (w, h, t["rr"], t["pclk"] / 1e6)
                call("Revert", [ctypes.c_void_p, ctypes.c_uint32], ids, 1)
                last = "Save: " + err(rc)
        call("Revert", [ctypes.c_void_p, ctypes.c_uint32], ids, 1)
        return False, last
    finally:
        call("Unload", [])


# ----------------------------------------------------------------- registry
def write_gameloop_res(w, h, dpi=None, fps="60", display_quality="HD"):
    """تكتب الدقة وخيارات GameLoop التي تم التحقق من قيمها بالتقارير."""
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "VMResWidth", 0, winreg.REG_DWORD, w)
        winreg.SetValueEx(k, "VMResHeight", 0, winreg.REG_DWORD, h)
        if dpi:
            winreg.SetValueEx(k, "VMDPI", 0, winreg.REG_DWORD, dpi)

        # القيم مثبتة من تقارير المستخدم: 30=4، 40=5، 60=6، 90=7.
        fps_values = {"30": 4, "40": 5, "60": 6, "90": 7}
        if str(fps) in fps_values:
            winreg.SetValueEx(k, "com.tencent.ig_FPSLevel", 0, winreg.REG_DWORD, fps_values[str(fps)])
        # Default لا يكتب قيمة غير معروفة؛ يترك إعداد GameLoop الحالي كما هو.

        # تقارير الجودة جاءت بمفاتيح مختلفة، فنحافظ على أسماء المفاتيح كما التقطتها الأداة.
        if display_quality == "HD":
            winreg.SetValueEx(k, "com.tencent.ig_ContentScale", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "com.tencent.ig_RenderQuality", 0, winreg.REG_DWORD, 1)
        elif display_quality == "Smooth":
            winreg.SetValueEx(k, "com.tencent.codm_RenderQuality", 0, winreg.REG_DWORD, 0)
        elif display_quality == "Balanced":
            winreg.SetValueEx(k, "com.tencent.codm_RenderQuality", 0, winreg.REG_DWORD, 1)
        # Auto لم يسجل التقرير قيمة مؤكدة له؛ نتركه دون كتابة تخمينية.


def _scaling_paths(path=""):
    """بيلف على كل مفاتيح Configuration ويرجع اللي فيها قيمة Scaling."""
    full = SCALING_ROOT + ("\\" + path if path else "")
    flags = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, full, 0, flags) as k:
            try:
                winreg.QueryValueEx(k, "Scaling")
                yield path
            except OSError:
                pass
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                yield from _scaling_paths(sub if not path else path + "\\" + sub)
                i += 1
    except OSError:
        return


def set_scaling(value, backup=None):
    """Scaling=3 يعني تمديد على الشاشة كلها (Full-screen). بيحتاج أدمن."""
    flags = winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE | winreg.KEY_WOW64_64KEY
    n = 0
    for p in list(_scaling_paths()):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SCALING_ROOT + "\\" + p, 0, flags) as k:
                old = winreg.QueryValueEx(k, "Scaling")[0]
                if backup is not None and p not in backup:
                    backup[p] = old
                winreg.SetValueEx(k, "Scaling", 0, winreg.REG_DWORD, value)
                n += 1
        except OSError:
            pass
    return n


def restore_scaling(backup):
    flags = winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
    for p, v in backup.items():
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SCALING_ROOT + "\\" + p, 0, flags) as k:
                winreg.SetValueEx(k, "Scaling", 0, winreg.REG_DWORD, v)
        except OSError:
            pass


# ----------------------------------------------------------------- config
def load_cfg():
    try:
        with open(CFG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(cfg):
    try:
        os.makedirs(CFG_DIR, exist_ok=True)
        with open(CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ----------------------------------------------------------------- GUI (modern dark)
C_BG = "#0f1115"
C_CARD = "#171a21"
C_FIELD = "#20242d"
C_BORDER = "#2a303c"
C_TEXT = "#e9ecf3"
C_MUTED = "#8a93a8"
C_ACCENT = "#5b8def"
C_ACCENT_H = "#7aa5ff"
C_OK = "#3ddc97"
C_ERR = "#ff6b6b"
FONT = "Segoe UI"


def find_game():
    """يدوّر على اللعبة: المسار الافتراضي الأول وبعدين باقي الدرايفات."""
    if os.path.isfile(DEFAULT_EXE):
        return DEFAULT_EXE
    for c in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        p = c + r":\GameLoop\PUBGMobile.exe"
        if os.path.isfile(p):
            return p
    return DEFAULT_EXE


def center(win, over=None):
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    if over is not None:
        x = over.winfo_x() + (over.winfo_width() - w) // 2
        y = over.winfo_y() + (over.winfo_height() - h) // 2
    else:
        x = (win.winfo_screenwidth() - w) // 2
        y = (win.winfo_screenheight() - h) // 2
    win.geometry("+%d+%d" % (max(x, 0), max(y, 0)))


class RoundButton(tk.Canvas):
    def __init__(self, parent, text, command, bg=C_ACCENT, hover=C_ACCENT_H, fg="#ffffff",
                 height=46, radius=12, size=12, bold=True):
        super().__init__(parent, height=height, bg=parent["bg"], highlightthickness=0, bd=0)
        self.cmd, self.colors, self.fg, self.r = command, (bg, hover), fg, radius
        self.text, self.enabled, self.cur = text, True, bg
        self.font = (FONT, size, "bold" if bold else "normal")
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Enter>", lambda e: self._set(self.colors[1]))
        self.bind("<Leave>", lambda e: self._set(self.colors[0]))
        self.bind("<ButtonRelease-1>", self._click)

    def _set(self, c):
        if self.enabled:
            self.cur = c
            self.draw()

    def _click(self, _e):
        if self.enabled and self.cmd:
            self.cmd()

    def draw(self):
        self.delete("all")
        w, h, r = self.winfo_width(), self.winfo_height(), self.r
        if w < 4:
            return
        pts = [r, 0, w - r, 0, w, 0, w, r, w, h - r, w, h, w - r, h, r, h, 0, h, 0, h - r, 0, r, 0, 0]
        col = self.cur if self.enabled else C_BORDER
        self.create_polygon(pts, smooth=True, fill=col, outline=col)
        self.create_text(w // 2, h // 2, text=self.text, fill=self.fg if self.enabled else C_MUTED, font=self.font)

    def set_enabled(self, on):
        self.enabled = on
        self.cur = self.colors[0]
        self.draw()

    def set_text(self, t):
        self.text = t
        self.draw()


class Toggle(tk.Frame):
    """مفتاح تشغيل/إيقاف عصري."""

    def __init__(self, parent, text, var):
        super().__init__(parent, bg=parent["bg"], cursor="hand2")
        self.var = var
        self.cv = tk.Canvas(self, width=40, height=22, bg=parent["bg"], highlightthickness=0, bd=0)
        self.cv.pack(side="right")
        self.lb = tk.Label(self, text=text, bg=parent["bg"], fg=C_TEXT, font=(FONT, 10), anchor="e")
        self.lb.pack(side="right", padx=(0, 10), fill="x", expand=True)
        for w in (self, self.cv, self.lb):
            w.bind("<Button-1>", self.flip)
        var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def flip(self, _e=None):
        self.var.set(not self.var.get())

    def draw(self):
        on = self.var.get()
        c = self.cv
        c.delete("all")
        col = C_ACCENT if on else C_BORDER
        c.create_polygon([11, 1, 29, 1, 39, 1, 39, 11, 39, 21, 29, 21, 11, 21, 1, 21, 1, 11, 1, 1],
                         smooth=True, fill=col, outline=col)
        x = 29 if on else 11
        c.create_oval(x - 8, 3, x + 8, 19, fill="#ffffff", outline="#ffffff")


def field(parent, label, var, width=8, values=None, readonly=False):
    box = tk.Frame(parent, bg=parent["bg"])
    tk.Label(box, text=label, bg=parent["bg"], fg=C_MUTED, font=(FONT, 9), anchor="e").pack(fill="x", pady=(0, 4))
    border = tk.Frame(box, bg=C_BORDER, padx=1, pady=1)
    border.pack(fill="x")
    if values is None:
        e = tk.Entry(border, textvariable=var, bg=C_FIELD, fg=C_TEXT, insertbackground=C_TEXT, relief="flat",
                     justify="center", font=(FONT, 13), width=width, bd=0)
        e.pack(fill="x", ipady=7)
    else:
        e = ttk.Combobox(border, textvariable=var, values=values, width=width - 2, justify="center",
                         style="Dark.TCombobox", font=(FONT, 13),
                         state="readonly" if readonly else "normal")
        e.pack(fill="x", ipady=4)
    e.bind("<FocusIn>", lambda _e: border.config(bg=C_ACCENT))
    e.bind("<FocusOut>", lambda _e: border.config(bg=C_BORDER))
    box.input = e
    return box


def apply_theme(root):
    root.configure(bg=C_BG)
    st = ttk.Style()
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure("Dark.TCombobox", fieldbackground=C_FIELD, background=C_FIELD, foreground=C_TEXT,
                 arrowcolor=C_MUTED, bordercolor=C_FIELD, lightcolor=C_FIELD, darkcolor=C_FIELD,
                 selectbackground=C_FIELD, selectforeground=C_TEXT, borderwidth=0, padding=4)
    st.map("Dark.TCombobox", fieldbackground=[("readonly", C_FIELD)], foreground=[("readonly", C_TEXT)],
           selectbackground=[("readonly", C_FIELD)], selectforeground=[("readonly", C_TEXT)])
    root.option_add("*TCombobox*Listbox.background", C_FIELD)
    root.option_add("*TCombobox*Listbox.foreground", C_TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", C_ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
    root.option_add("*TCombobox*Listbox.font", (FONT, 11))


class SettingsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("الإعدادات")
        self.configure(bg=C_BG)
        self.resizable(False, False)
        self.transient(app.root)
        pad = tk.Frame(self, bg=C_BG, padx=20, pady=18)
        pad.pack()
        tk.Label(pad, text="⚙  الإعدادات", bg=C_BG, fg=C_TEXT, font=(FONT, 14, "bold"), anchor="e").pack(fill="x")
        tk.Label(pad, text="مسار ملف تشغيل اللعبة (PUBGMobile.exe)", bg=C_BG, fg=C_MUTED, font=(FONT, 9),
                 anchor="e").pack(fill="x", pady=(14, 4))
        self.v = tk.StringVar(value=app.cfg.get("exe") or find_game())
        row = tk.Frame(pad, bg=C_BG)
        row.pack(fill="x")
        border = tk.Frame(row, bg=C_BORDER, padx=1, pady=1)
        border.pack(side="right", fill="x", expand=True)
        e = tk.Entry(border, textvariable=self.v, bg=C_FIELD, fg=C_TEXT, insertbackground=C_TEXT, relief="flat",
                     font=(FONT, 10), width=42, bd=0)
        e.pack(fill="x", ipady=7, padx=4)
        e.bind("<FocusIn>", lambda _e: border.config(bg=C_ACCENT))
        e.bind("<FocusOut>", lambda _e: border.config(bg=C_BORDER))
        browse = RoundButton(row, "تصفّح…", self.browse, bg=C_FIELD, hover=C_BORDER, fg=C_TEXT,
                             height=36, radius=8, size=10, bold=False)
        browse.config(width=84)
        browse.pack(side="left", padx=(0, 8))
        self.hint = tk.Label(pad, text="", bg=C_BG, fg=C_MUTED, font=(FONT, 9), anchor="e")
        self.hint.pack(fill="x", pady=(6, 0))
        btns = tk.Frame(pad, bg=C_BG)
        btns.pack(fill="x", pady=(16, 0))
        save = RoundButton(btns, "حفظ", self.save, height=40, size=11)
        save.config(width=120)
        save.pack(side="right")
        reset = RoundButton(btns, "الافتراضي", self.reset, bg=C_FIELD, hover=C_BORDER, fg=C_TEXT,
                            height=40, size=10, bold=False)
        reset.config(width=110)
        reset.pack(side="right", padx=(0, 8))
        self.v.trace_add("write", lambda *_: self.check())
        self.check()
        center(self, app.root)
        self.grab_set()

    def check(self):
        ok = os.path.isfile(self.v.get().strip().strip('"'))
        self.hint.config(text="✔ الملف موجود" if ok else "✖ الملف مش موجود في المسار ده",
                         fg=C_OK if ok else C_ERR)

    def browse(self):
        p = filedialog.askopenfilename(parent=self, title="اختار PUBGMobile.exe",
                                       filetypes=[("PUBGMobile", "*.exe"), ("كل الملفات", "*.*")])
        if p:
            self.v.set(os.path.normpath(p))

    def reset(self):
        self.v.set(DEFAULT_EXE)

    def save(self):
        self.app.cfg["exe"] = self.v.get().strip().strip('"')
        save_cfg(self.app.cfg)
        self.app.set_status("اتحفظ مسار اللعبة ✔", C_OK)
        self.destroy()


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_cfg()
        if not self.cfg.get("exe"):
            self.cfg["exe"] = find_game()
        self.watching = False
        root.title("PUBG Resolution")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        apply_theme(root)

        self.v_w = tk.StringVar(value=str(self.cfg.get("w", 1024)))
        self.v_h = tk.StringVar(value=str(self.cfg.get("h", 576)))
        self.v_hz = tk.StringVar(value=str(self.cfg.get("hz", 60)))
        self.v_dpi = tk.StringVar(value=str(self.cfg.get("dpi", 240)))
        self.v_fps = tk.StringVar(value=str(self.cfg.get("fps", "60")))
        self.v_quality = tk.StringVar(value=str(self.cfg.get("display_quality", "HD")))
        self.v_kill = tk.BooleanVar(value=self.cfg.get("kill", True))
        self.v_scale = tk.BooleanVar(value=self.cfg.get("scale", True))
        self.v_restore = tk.BooleanVar(value=self.cfg.get("restore", True))
        self.v_preset = tk.StringVar(value="اختار دقة جاهزة")

        outer = tk.Frame(root, bg=C_BG, padx=22, pady=18)
        outer.pack()
        W = 330
        tk.Frame(outer, width=W, height=1, bg=C_BG).pack()

        # header
        head = tk.Frame(outer, bg=C_BG, width=W)
        head.pack(fill="x")
        gear = tk.Label(head, text="⚙", bg=C_BG, fg=C_MUTED, font=(FONT, 17), cursor="hand2")
        gear.pack(side="left")
        gear.bind("<Enter>", lambda e: gear.config(fg=C_TEXT))
        gear.bind("<Leave>", lambda e: gear.config(fg=C_MUTED))
        gear.bind("<Button-1>", lambda e: self.open_settings())
        tk.Label(head, text="PUBG Resolution", bg=C_BG, fg=C_TEXT, font=(FONT, 15, "bold"), anchor="e").pack(
            side="right")
        tk.Label(outer, text="غيّر الدقة والفريمات وافتح اللعبة بضغطة واحدة", bg=C_BG, fg=C_MUTED,
                 font=(FONT, 9), anchor="e").pack(fill="x", pady=(2, 14))

        # card: resolution
        card = tk.Frame(outer, bg=C_CARD, padx=16, pady=16, highlightbackground=C_BORDER, highlightthickness=1)
        card.pack(fill="x")
        presets = field(card, "دقة جاهزة (اختياري)", self.v_preset, width=20, values=PRESETS, readonly=True)
        presets.pack(fill="x", pady=(0, 12))
        presets.input.bind("<<ComboboxSelected>>", self.on_preset)
        grid = tk.Frame(card, bg=C_CARD)
        grid.pack(fill="x")
        for c in (0, 1):
            grid.columnconfigure(c, weight=1, uniform="a")
        field(grid, "العرض (Width)", self.v_w).grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=(0, 12))
        field(grid, "الطول (Height)", self.v_h).grid(row=0, column=0, sticky="ew", padx=(0, 8), pady=(0, 12))
        hz_box = field(grid, "الفريمات (Hz) للشاشة", self.v_hz, values=HZ_LIST, readonly=True)
        hz_box.grid(row=1, column=1, sticky="ew", padx=(8, 0))
        self.hz_combo = hz_box.input
        self.width_entry = None
        field(grid, "DPI اللعبة", self.v_dpi).grid(row=1, column=0, sticky="ew", padx=(0, 8))

        # GameLoop settings confirmed by the user's capture report
        settings_card = tk.Frame(outer, bg=C_CARD, padx=16, pady=13,
                                 highlightbackground=C_BORDER, highlightthickness=1)
        settings_card.pack(fill="x", pady=(12, 0))
        tk.Label(settings_card, text="إعدادات GameLoop / PUBG",
                 bg=C_CARD, fg=C_TEXT, font=(FONT, 11, "bold"), anchor="e").pack(fill="x")
        tk.Label(settings_card, text="القيم المتاحة هنا مؤكدة من تجربة الالتقاط الحالية",
                 bg=C_CARD, fg=C_MUTED, font=(FONT, 8), anchor="e").pack(fill="x", pady=(3, 10))
        settings_grid = tk.Frame(settings_card, bg=C_CARD)
        settings_grid.pack(fill="x")
        settings_grid.columnconfigure(0, weight=1)
        settings_grid.columnconfigure(1, weight=1)
        field(settings_grid, "FPS داخل اللعبة", self.v_fps,
              values=["Default", "30", "40", "60", "90"], readonly=True).grid(
            row=0, column=1, sticky="ew", padx=(8, 0))
        field(settings_grid, "Display Quality", self.v_quality,
              values=["Auto", "Smooth", "Balanced", "HD"], readonly=True).grid(
            row=0, column=0, sticky="ew", padx=(0, 8))
        tk.Label(settings_card,
                 text="معدل الشاشة يتحدد من أوضاع ويندوز المتاحة للدقة المختارة. Default وAuto يتركان القيمة الحالية دون تخمين.",
                 bg=C_CARD, fg=C_MUTED, font=(FONT, 8), anchor="e", wraplength=300,
                 justify="right").pack(fill="x", pady=(8, 0))

        # options
        opts = tk.Frame(outer, bg=C_BG)
        opts.pack(fill="x", pady=(14, 4))
        Toggle(opts, "اقفل GameLoop الأول لو شغال", self.v_kill).pack(fill="x", pady=4)
        Toggle(opts, "تمديد الصورة على الشاشة كلها", self.v_scale).pack(fill="x", pady=4)
        Toggle(opts, "رجّع الدقة القديمة لما اللعبة تتقفل", self.v_restore).pack(fill="x", pady=4)

        # actions
        self.btn = RoundButton(outer, "تنفيذ  ▶", self.execute, height=50, size=13)
        self.btn.pack(fill="x", pady=(12, 8))
        back = tk.Label(outer, text="رجّع الدقة الأصلية الآن", bg=C_BG, fg=C_MUTED, font=(FONT, 9, "underline"),
                        cursor="hand2")
        back.pack()
        back.bind("<Enter>", lambda e: back.config(fg=C_TEXT))
        back.bind("<Leave>", lambda e: back.config(fg=C_MUTED))
        back.bind("<Button-1>", lambda e: self.restore_now())
        self.status = tk.Label(outer, text="جاهز", bg=C_BG, fg=C_MUTED, font=(FONT, 9), wraplength=W,
                               justify="center")
        self.status.pack(pady=(10, 0))

        # القائمة لا تعرض إلا ترددات يدعمها ويندوز فعليًا للشاشة/الدقة المختارة.
        self.v_w.trace_add("write", lambda *_: self.refresh_hz_options())
        self.v_h.trace_add("write", lambda *_: self.refresh_hz_options())
        self.refresh_hz_options()
        cur = current_mode() if IS_WIN else None
        if cur:
            self.set_status("دقة الشاشة الحالية: %dx%d @ %dHz" % cur)
        center(root)

    # -- helpers
    def refresh_hz_options(self):
        """يعرض ترددات الشاشة المتاحة للدقة الحالية، ولا يخترع ترددات غير مدعومة."""
        if not IS_WIN or not hasattr(self, "hz_combo"):
            return
        try:
            w, h = int(self.v_w.get()), int(self.v_h.get())
        except (ValueError, tk.TclError):
            return
        modes = list_modes()
        exact = sorted({hz for mw, mh, hz in modes if mw == w and mh == h and hz > 0})
        if exact:
            options = [str(x) for x in exact]
        else:
            # لدقة مخصصة غير مسجلة بعد: لا نتجاوز أعلى معدل مُعلن من الشاشة.
            all_rates = [hz for _, _, hz in modes if hz > 0]
            max_rate = max(all_rates) if all_rates else 60
            options = [str(x) for x in sorted({hz for hz in all_rates if hz <= max_rate})]
        if not options:
            options = ["60"]
        self.hz_combo.configure(values=options)
        try:
            current = str(int(self.v_hz.get()))
        except (ValueError, tk.TclError):
            current = ""
        if current not in options:
            # اختر أعلى تردد متاح للدقة الحالية بدل إبقاء قيمة غير مدعومة.
            self.v_hz.set(options[-1])

    def set_status(self, t, color=C_MUTED):
        self.status.config(text=t, fg=color)
        self.root.update_idletasks()

    def open_settings(self):
        SettingsDialog(self)

    def on_preset(self, _e=None):
        try:
            w, h = self.v_preset.get().split("x")
        except ValueError:
            return
        self.v_w.set(w)
        self.v_h.set(h)

    def collect(self):
        try:
            w, h = int(self.v_w.get()), int(self.v_h.get())
            hz = int(self.v_hz.get() or 0)
            dpi_txt = self.v_dpi.get().strip()
            dpi = int(dpi_txt) if dpi_txt else None
        except ValueError:
            messagebox.showerror("خطأ", "اكتب أرقام صحيحة في العرض والطول والفريمات.")
            return None
        if not (320 <= w <= 7680 and 240 <= h <= 4320):
            messagebox.showerror("خطأ", "الدقة غريبة، راجع الأرقام.")
            return None
        available_exact = {m[2] for m in list_modes() if m[0] == w and m[1] == h}
        if available_exact and hz not in available_exact:
            messagebox.showerror("تردد غير مدعوم", "التردد %dHz غير متاح للدقة %dx%d على هذه الشاشة." % (hz, w, h))
            self.refresh_hz_options()
            return None
        exe = (self.cfg.get("exe") or "").strip().strip('"')
        if not os.path.isfile(exe):
            messagebox.showwarning("مسار اللعبة", "مسار اللعبة مش موجود:\n%s\n\nحدّده من زرار الإعدادات ⚙" % exe)
            self.open_settings()
            return None
        return w, h, hz, dpi, exe, self.v_fps.get(), self.v_quality.get()

    # -- main action
    def execute(self):
        data = self.collect()
        if not data:
            return
        w, h, hz, dpi, exe, fps, display_quality = data
        self.btn.set_enabled(False)
        try:
            self._run(w, h, hz, dpi, exe, fps, display_quality)
        finally:
            self.btn.set_enabled(True)

    def _run(self, w, h, hz, dpi, exe, fps="60", display_quality="HD"):
        cfg = self.cfg
        cfg.update(w=w, h=h, hz=hz, dpi=dpi or "", exe=exe, kill=self.v_kill.get(),
                   scale=self.v_scale.get(), restore=self.v_restore.get(),
                   fps=fps, display_quality=display_quality)

        # 1) قفل اللعبة لو شغالة
        if game_running():
            if self.v_kill.get():
                if not messagebox.askyesno("GameLoop شغال",
                                           "GameLoop/PUBG شغال دلوقتي. هقفله عشان الإعدادات تتطبق. موافق؟"):
                    return
                self.set_status("بقفل GameLoop ...")
                kill_game()
                time.sleep(3)
            else:
                messagebox.showwarning("تنبيه", "اللعبة شغالة، الإعدادات مش هتتطبق غير بعد ما تقفلها وتفتحها.")

        # 2) احفظ الدقة الأصلية (مرة واحدة)
        cur = current_mode()
        if cur and list(cur[:2]) != cfg.get("last_applied"):
            cfg["orig"] = list(cur)
        # 3) تمديد الشاشة
        if self.v_scale.get():
            self.set_status("بظبط التمديد (Scaling) ...")
            backup = cfg.setdefault("scaling_orig", {})
            n = set_scaling(3, backup)
            if n == 0:
                self.set_status("ما لقيتش إعدادات Scaling — ممكن تظبطها من لوحة نيفيديا (Full-screen).")

        # 4) دقة ويندوز + الفريمات (ولو مش موجودة بتتضاف في درايفر نيفيديا)
        nv_msg = ""
        if not any(m[0] == w and m[1] == h and (not hz or m[2] == hz) for m in list_modes()):
            self.set_status("الدقة مش موجودة، بضيفها في درايفر نيفيديا ...")
            ok, nv_msg = nv_create_custom_resolution(w, h, hz or 60)
            cfg["nv_log"] = nv_msg
            if ok:
                for _ in range(20):                      # استنى لحد ما ويندوز يشوفها
                    time.sleep(0.5)
                    if any(m[0] == w and m[1] == h for m in list_modes()):
                        break
        self.set_status("بغير دقة الشاشة إلى %dx%d @ %dHz ..." % (w, h, hz))
        if not set_mode(w, h, hz):
            avail = sorted({(a, b) for a, b, _ in list_modes()})
            near = [m for m in avail if m[0] == w or m[1] == h][:8]
            messagebox.showerror(
                "الدقة مش متاحة",
                "ويندوز رفض الدقة %dx%d.\n\n"
                "لازم تضيفها مرة واحدة من لوحة نيفيديا:\n"
                "Change resolution ← Customize ← Create Custom Resolution\n"
                "(اكتب العرض والطول والـ Refresh rate واضغط Test ثم OK)\n"
                "وبعدها هتظهر والبرنامج هيشتغل عليها عادي.\n\n"
                "دقات قريبة متاحة: %s\n\n"
                "تفاصيل محاولة الإضافة التلقائية: %s" % (w, h, near or "—", nv_msg or "—"))
            self.set_status("فشل تغيير الدقة.", C_ERR)
            save_cfg(cfg)
            return
        cfg["last_applied"] = [w, h]
        cfg.update(w=w, h=h, hz=hz, dpi=dpi or "", fps=fps, display_quality=display_quality)

        # 5) إعدادات اللعبة (المنظور جوه اللعبة)
        try:
            write_gameloop_res(w, h, dpi, fps=fps, display_quality=display_quality)
        except OSError as e:
            messagebox.showerror("خطأ", "ما قدرتش أكتب إعدادات اللعبة في الريجستري:\n%s" % e)
            return
        save_cfg(cfg)

        # 6) شغّل اللعبة
        self.set_status("بشغّل اللعبة ...")
        try:
            subprocess.Popen([exe], cwd=os.path.dirname(exe))
        except OSError as e:
            messagebox.showerror("خطأ", "ما قدرتش أشغّل اللعبة:\n%s" % e)
            return

        # 7) اختفي في شريط المهام وراقب اللعبة
        self.set_status("تم ✔  %dx%d @ %dHz | PUBG: %s FPS / %s — اللعبة بتفتح" %
                        (w, h, hz, fps, display_quality), C_OK)
        self.start_watch()
        self.root.iconify()

    # -- watching the game so we can restore the desktop resolution
    def start_watch(self):
        self.watching = True
        self.seen = False
        self.miss = 0
        self.t0 = time.time()
        self.root.after(4000, self.poll)

    def poll(self):
        if not self.watching:
            return
        running = game_running()
        if running:
            self.seen, self.miss = True, 0
        elif self.seen:
            self.miss += 1
            if self.miss >= 3:
                self.watching = False
                if self.v_restore.get():
                    self.restore_now(silent=True)
                return
        elif time.time() - self.t0 > 240:
            self.watching = False
            return
        self.root.after(3000, self.poll)

    def restore_now(self, silent=False):
        orig = self.cfg.get("orig")
        if orig:
            set_mode(orig[0], orig[1], orig[2])
        backup = self.cfg.get("scaling_orig")
        if backup:
            restore_scaling(backup)
            self.cfg["scaling_orig"] = {}
        self.cfg.pop("last_applied", None)
        save_cfg(self.cfg)
        self.watching = False
        self.set_status("اتـرجّعت الدقة الأصلية ✔" if orig else "مفيش دقة محفوظة أرجعلها.",
                        C_OK if orig else C_MUTED)
        if not silent:
            self.root.deiconify()

    def on_close(self):
        cur = current_mode()
        orig = self.cfg.get("orig")
        if cur and orig and list(cur[:2]) != orig[:2] and self.v_restore.get():
            ans = messagebox.askyesnocancel("خروج", "أرجّع دقة الشاشة الأصلية قبل ما أقفل؟")
            if ans is None:
                return
            if ans:
                self.restore_now(silent=True)
        self.root.destroy()


def _write_crash_log(exc_text):
    """يسجل أخطاء التشغيل بدل ما ملف EXE يقفل بصمت."""
    try:
        os.makedirs(CFG_DIR, exist_ok=True)
        with open(os.path.join(CFG_DIR, "error.log"), "a", encoding="utf-8") as f:
            f.write("\\n" + "=" * 70 + "\\n")
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\\n")
            f.write(exc_text + "\\n")
    except Exception:
        pass


def main():
    if not IS_WIN:
        print("البرنامج ده للويندوز بس.")
        return
    try:
        if not is_admin():
            elevate_and_exit()
        try:                               # صورة حادة على الشاشات العالية
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        root = tk.Tk()
        App(root)
        root.mainloop()
    except BaseException:
        import traceback
        details = traceback.format_exc()
        _write_crash_log(details)
        try:
            messagebox.showerror(
                "PUBG Resolution - خطأ تشغيل",
                "البرنامج واجه خطأ ومنعناه من الإغلاق بصمت.\\n"
                "تم حفظ التفاصيل في:\\n"
                + os.path.join(CFG_DIR, "error.log")
            )
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
