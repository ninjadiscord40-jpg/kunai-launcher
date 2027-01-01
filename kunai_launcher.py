# -*- coding: utf-8 -*-
"""
كوناي لانشر - الواجهة بس.

كل المنطق في فولدر core. الملف ده شكله فقط: ألوان، خطوط، أماكن العناصر.
كل زرار هنا بينادي نفس الدالة اللي كانت في النسخة القديمة - مفيش أي منطق تشغيل جوه الملف.

الصور (اختيارية، في فولدر assets جنب الـ exe):
  assets\\background.png   خلفية النافذة
  assets\\splash.gif       صورة شاشة التحميل
  assets\\icon.ico         أيقونة البرنامج
لو الملفات مش موجودة، البرنامج بيشتغل بشكل داكن نضيف من غير أي صورة.
"""

import ctypes
import faulthandler
import os
import queue
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core import adb, adb_boot, config, game, pubg_res
from core import taps as taps_module
from core.engine import Engine

APP_TITLE = "Kunai Launcher"
WINDOW_W, WINDOW_H = 1100, 640
BOX_X, BOX_Y, BOX_W, BOX_H = 330, 96, 440, 476      # الصندوق اللي في نص الشاشة
TOAST_OK_MS = 3500                   # بابل «الحساب جاهز» بتختفي بعدها
SPLASH_MS = 3000                      # مدة شاشة التحميل بالظبط
SPLASH_W, SPLASH_H = 640, 360
GATE_POLL_MS = 2500                   # كل قد إيه بنسأل: اللعبة شغالة وبالمنظور الأساسي؟
EMU_SIZE_TTL = 5.0                    # كاش مقاس المحاكي (ثواني) عشان مش نسأل adb كل تكة
GATE_LOG_EVERY_S = 60                 # سطر البوابة يتكتب في السجل أول ما يتغير وبعدها كل دقيقة
ADB_CONNECT_EVERY_S = 20              # لو adb مش شايف المحاكي: نحاول نوصله كل 20 ثانية (في الخلفية)
BOOT_WAIT_S = 180                     # بعد تشغيل المحاكي: بنستنى adb لحد 3 دقايق
BOOT_LINE = "المحاكي بيقلع... استنى"   # السطر اللي تحت الزرار وقت الانتظار
ADB_RETRY_LOG_EVERY_S = 60            # سطر واحد كل دقيقة عن محاولات adb الفاشلة
BOOT_RETRY_COOLDOWN_S = 60            # بين حلقة انتظار وحلقة: دقيقة
WATCHDOG_STALL_S = 5.0                # لو الواجهة ما دقّتش 5 ثواني وجوب شغال، نسجل سطر

# ------------------------------------------------------------------ نوافذ ويندوز
HOTKEY_ID = 1
HOTKEY_TEXT = "Ctrl+Alt+K"
GAME_PROCESS_NAMES = ("AndroidEmulatorEn.exe", "aow_exe.exe",
                      "AndroidEmulator.exe", "AndroidEmulatorEx.exe")
GAME_WINDOW_WORDS = ("gameloop", "androidemulator", "aow_exe", "pubg", "腾讯", "手游助手")
BROWSER_HINTS = ("chrome", "msedge", "firefox", "brave", "opera", "vivaldi",
                 "iexplore", "safari", "browser")


def title_looks_like_game(title):
    """عنوان نافذة اللعبة؟ المتصفح مستبعد: «AccPubg - Google Chrome» مش لعبة."""
    text = (title or "").lower()
    if not text:
        return False
    if any(hint in text for hint in BROWSER_HINTS):
        return False
    return any(word in text for word in GAME_WINDOW_WORDS)


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MSG(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint),
                ("wParam", ctypes.c_size_t), ("lParam", ctypes.c_ssize_t),
                ("time", ctypes.c_uint32), ("pt", _POINT)]


# ------------------------------------------------------------------ الألوان
BG = "#0a0d13"
PANEL = "#121722"
PANEL_2 = "#171d29"
FIELD = "#0d1119"
BORDER = "#242c3b"
TEXT = "#e9edf6"
MUTED = "#7c869c"
ACCENT = "#ff7a1a"
ACCENT_HI = "#ff9442"
ACCENT_DIM = "#5a3214"
GHOST = "#1b2130"
GHOST_HI = "#232b3d"
OK = "#3ddc97"
ERR = "#ff6b6b"
# مكتبات الشبكة اللي PyInstaller ممكن يفوّتها لو كانت مستوردة جوه دالة
NET_MODULES = ("urllib.request", "urllib.error", "http.client", "ssl", "socket",
               "json", "base64", "email", "email.utils", "email.parser")

ADB_FILES = "adb.exe و AdbWinApi.dll و AdbWinUsbApi.dll"
ADB_MISSING_LOG = "adb مش موجود - حط %s في فولدر tools جانب البرنامج" % ADB_FILES
ADB_MISSING_SHORT = "مش جاهز: adb مش موجود في فولدر tools جانب البرنامج"

FONT = "Segoe UI"          # الخط الافتراضي
UI_FONT = FONT             # الخط المستخدم فعلاً (بيتغير عند التشغيل لو فيه Cairo)


# ------------------------------------------------------------------ الملفات
def assets_dir():
    """فولدر assets: جنب الـ exe، وإلا جنب ملفات البرنامج، وإلا في المشروع (أب فولدر الـ exe)."""
    bases = []
    for base in (config.app_dir(), config.bundle_dir()):
        try:
            if base and base not in bases:
                bases.append(base)
        except Exception:
            continue
    try:
        parent = os.path.dirname(config.app_dir())
        if parent and parent not in bases:
            bases.append(parent)          # لو الـ exe في dist والصور في فولدر المشروع
    except Exception:
        pass
    for base in bases:
        try:
            path = os.path.join(base, "assets")
            if os.path.isdir(path):
                return path
        except Exception:
            continue
    try:
        return os.path.join(config.app_dir(), "assets")
    except Exception:
        return "assets"


IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif")


def asset_bases():
    """الأماكن اللي بندور فيها عن assets بالترتيب: جنب الـ exe الأول."""
    bases = []
    for base in (config.app_dir(), config.bundle_dir()):
        try:
            if base and base not in bases:
                bases.append(base)
        except Exception:
            continue
    try:
        parent = os.path.dirname(config.app_dir())
        if parent and parent not in bases:
            bases.append(parent)
    except Exception:
        pass
    return bases


def asset_candidates(name):
    """كل الملفات المحتملة للاسم ده، جنب الـ exe الأول وبعدها المدمج في الـ exe.

    بنجرب نفس الامتداد الأول وبعدها امتدادات الصور التانية، عشان لو الصورة
    اتحفظت jpg أو الاسم بقى background.png.png تاني مش نفضل على القديمة.
    """
    stem, ext = os.path.splitext(name or "")
    exts = [ext] + [item for item in IMAGE_EXTS if item.lower() != (ext or "").lower()]
    found = []
    for base in asset_bases():
        folder = os.path.join(base, "assets")
        for item in exts:
            path = os.path.join(folder, (stem or name) + item)
            try:
                if os.path.isfile(path) and path not in found:
                    found.append(path)
            except OSError:
                continue
    return found


def asset(name):
    """مسار الملف لو موجود، وإلا نص فاضي."""
    try:
        found = asset_candidates(name)
        return found[0] if found else ""
    except Exception:
        return ""


# ------------------------------------------------------------------ أدوات لون
def _mix(color_a, color_b, t):
    """لون بين اتنين بالنسب - للخلفية المتدرجة لما مفيش صورة."""
    a = [int(color_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(color_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def fit_scale(src_w, src_h, max_w, max_h):
    """أصغر (zoom, subsample) صحيحين بتخلّي الصورة كلها جوه النافذة.

    بيرجع (a, b) يعني zoom(a).subsample(b)، أو None لو مفيش نسبة بتدخل.
    بيرجع أكبر صورة بتدخل، وعند التساوي بيختار أصغر أرقام.
    """
    if src_w <= 0 or src_h <= 0:
        return None
    best = None
    for a in range(1, 9):
        for b in range(1, 9):
            width, height = src_w * a // b, src_h * a // b
            if width <= 0 or height <= 0 or width > max_w or height > max_h:
                continue
            score = (width * height, -(a + b))
            if best is None or score > best[0]:
                best = (score, (a, b))
    return best[1] if best else None


FR_PRIVATE = 0x10                      # الخط للبرنامج بس: من غير تثبيت ومن غير أدمن


def fonts_dir():
    """فولدر الخطوط اللي بيحط فيه نينجا ملفات TTF/OTF."""
    try:
        return os.path.join(assets_dir(), "fonts")
    except Exception:
        return ""


def font_file_count(folder):
    """عدد ملفات TTF/OTF في الفولدر (صفر لو مفيش فولدر)."""
    try:
        return len([name for name in os.listdir(folder)
                    if name.lower().endswith((".ttf", ".otf"))])
    except OSError:
        return 0


def register_private_fonts():
    """يسجّل خطوط assets\\fonts للبرنامج بس. بيرجع مسارات الملفات اللي اتسجلت."""
    folder = fonts_dir()
    if not folder:
        return []
    try:
        names = sorted(name for name in os.listdir(folder)
                       if name.lower().endswith((".ttf", ".otf")))
    except OSError:
        return []
    if not names or sys.platform != "win32":
        return []
    try:
        gdi = ctypes.windll.gdi32
        gdi.AddFontResourceExW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
        gdi.AddFontResourceExW.restype = ctypes.c_int
    except Exception:
        return []
    loaded = []
    for name in names:
        path = os.path.join(folder, name)
        try:
            if gdi.AddFontResourceExW(path, FR_PRIVATE, 0):
                loaded.append(path)
        except Exception:
            continue
    return loaded


def unregister_private_fonts(paths):
    """بيشيل الخطوط المسجلة قبل القفل (مش لازم، بس نضيف)."""
    if not paths or sys.platform != "win32":
        return
    try:
        gdi = ctypes.windll.gdi32
        gdi.RemoveFontResourceExW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
        gdi.RemoveFontResourceExW.restype = ctypes.c_int
        for path in paths:
            gdi.RemoveFontResourceExW(path, FR_PRIVATE, 0)
    except Exception:
        pass


def pick_ui_font(root, loaded):
    """(اسم العائلة, المصدر) - Cairo لو موجودة فعلاً في العائلات، وإلا الخط الحالي."""
    families = set()
    try:
        import tkinter.font as tkfont
        families = set(tkfont.families(root))
    except Exception:
        families = set()
    for name in ("Cairo", "Cairo SemiBold"):
        if name in families:
            return name, ("assets\\fonts" if loaded else "system")
    return FONT, "system"


def network_modules_ok():
    """بيرجع ليستة المكتبات الناقصة (فاضية يعني تمام)."""
    missing = []
    for name in NET_MODULES:
        try:
            __import__(name)
        except Exception as exc:
            missing.append("%s (%s)" % (name, exc))
    return missing


def round_corners(win, radius=16):
    """زوايا ناعمة على ويندوز (Win11 DWM، وإلا منطقة مستديرة)."""
    try:
        if sys.platform != "win32":
            return
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        try:
            pref = ctypes.c_int(2)          # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        except Exception:
            pass
        width, height = win.winfo_width(), win.winfo_height()
        if width > 10 and height > 10:
            rgn = ctypes.windll.gdi32.CreateRoundRectRgn(
                0, 0, width + 1, height + 1, radius * 2, radius * 2)
            ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:
        pass


def center_on(win, width, height, parent=None):
    """بيحط النافذة في نص الشاشة، أو في نص النافذة الأب."""
    try:
        if parent is not None and parent.winfo_exists():
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
        else:
            x = (win.winfo_screenwidth() - width) // 2
            y = (win.winfo_screenheight() - height) // 2
        win.geometry("%dx%d+%d+%d" % (width, height, max(x, 0), max(y, 0)))
    except Exception:
        win.geometry("%dx%d" % (width, height))


# ------------------------------------------------------------------ الأزرار
class UiButton(tk.Button):
    """زرار بألوان ثابتة وتأثير Hover وحالة مقفولة واضحة."""

    STYLES = {
        "primary": dict(bg=ACCENT, fg="#ffffff", hover=ACCENT_HI, off=ACCENT_DIM),
        "secondary": dict(bg=GHOST, fg=TEXT, hover=GHOST_HI, off="#111620"),
        "ghost": dict(bg=PANEL, fg=MUTED, hover=GHOST, off="#0e131b"),
    }

    def __init__(self, master, text, command=None, kind="secondary", size=10, **kw):
        style = dict(self.STYLES.get(kind, self.STYLES["secondary"]))
        super().__init__(master, text=text, command=command, bd=0, relief="flat",
                         bg=style["bg"], fg=style["fg"], activebackground=style["hover"],
                         activeforeground=style["fg"], disabledforeground=MUTED,
                         font=(UI_FONT, size, "bold"), cursor="hand2",
                         highlightthickness=0, padx=16, pady=9, **kw)
        self._style = style
        self._enabled = True
        self.bind("<Enter>", lambda e: self._paint(self._style["hover"]))
        self.bind("<Leave>", lambda e: self._paint(self._style["bg"]))
        self.bind("<ButtonRelease-1>", lambda e: self._paint(self._style["hover"]))

    def _paint(self, color):
        if not self._enabled:
            return
        try:
            self.config(bg=color)
        except Exception:
            pass

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        try:
            self.config(state="normal" if enabled else "disabled",
                        bg=self._style["bg"] if enabled else self._style["off"],
                        cursor="hand2" if enabled else "arrow")
        except Exception:
            pass


class IconButton(tk.Canvas):
    """أيقونة مرسومة بالخطوط (إخفاء / إعدادات / إغلاق) بتأثير Hover."""

    def __init__(self, master, kind, command, size=30, danger=False):
        super().__init__(master, width=size, height=size, bg=PANEL, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.kind = kind
        self.command = command
        self.size = size
        self.danger = danger
        self._hover = False
        self.active = False
        self._draw()
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: self.command())

    def _color(self):
        if self._hover:
            return ERR if self.danger else ACCENT_HI
        if self.active:
            return ACCENT
        return MUTED

    def set_active(self, value):
        """حالة مفعّلة (زي الدبوس): الأيقونة بتفضل بلون الأكسنت."""
        self.active = bool(value)
        self._draw()

    def _draw(self):
        try:
            self.delete("icon")
        except Exception:
            pass
        c = self._color()
        s = self.size
        mid = s // 2
        try:
            if self.kind == "minimize":
                self.create_line(9, mid + 2, s - 9, mid + 2, fill=c, width=2, tags="icon")
            elif self.kind == "close":
                self.create_line(10, 10, s - 10, s - 10, fill=c, width=2, tags="icon")
                self.create_line(s - 10, 10, 10, s - 10, fill=c, width=2, tags="icon")
            elif self.kind == "log":
                self.create_rectangle(8, 9, s - 8, s - 9, outline=c, width=2, tags="icon")
                self.create_line(11, mid - 2, 14, mid + 1, fill=c, width=2, tags="icon")
                self.create_line(14, mid + 1, 11, mid + 4, fill=c, width=2, tags="icon")
                self.create_line(16, mid + 4, s - 11, mid + 4, fill=c, width=2, tags="icon")
            elif self.kind == "pin":
                self.create_oval(mid - 5, 7, mid + 5, 15, outline=c, width=2, tags="icon")
                self.create_line(mid, 15, mid, 23, fill=c, width=2, tags="icon")
            elif self.kind == "settings":
                for offset, knob in ((8, -4), (0, 3), (-8, -1)):
                    y = mid + offset
                    self.create_line(8, y, s - 8, y, fill=c, width=2, tags="icon")
                    self.create_oval(mid + knob - 3, y - 3, mid + knob + 3, y + 3,
                                     outline=c, width=2, tags="icon")
        except Exception:
            pass

    def _enter(self, _event=None):
        self._hover = True
        try:
            self.config(bg=GHOST)
        except Exception:
            pass
        self._draw()

    def _leave(self, _event=None):
        self._hover = False
        try:
            self.config(bg=PANEL)
        except Exception:
            pass
        self._draw()


class Card(tk.Frame):
    """كارت داكن بعنوان صغير فوق."""

    def __init__(self, master, title="", **kw):
        super().__init__(master, bg=PANEL, highlightbackground=BORDER, highlightthickness=1,
                         bd=0, **kw)
        if title:
            tk.Label(self, text=title, bg=PANEL, fg=MUTED, font=(UI_FONT, 8, "bold"),
                     anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        self.body = tk.Frame(self, bg=PANEL)
        self.body.pack(fill="both", expand=True, padx=14, pady=(8, 12))


def dark_entry(master, var, width=6, size=15, justify="center"):
    """خانة إدخال داكنة واضحة."""
    return tk.Entry(master, textvariable=var, width=width, justify=justify,
                    bg=FIELD, fg=TEXT, insertbackground=TEXT, relief="flat", bd=0,
                    highlightthickness=1, highlightbackground=BORDER,
                    highlightcolor=ACCENT, font=(UI_FONT, size, "bold"))


def field_block(master, caption, var, width=6):
    """عنوان صغير + خانة كبيرة تحته."""
    block = tk.Frame(master, bg=PANEL)
    tk.Label(block, text=caption, bg=PANEL, fg=MUTED, font=(UI_FONT, 8, "bold"),
             anchor="w").pack(fill="x", pady=(0, 4))
    entry = dark_entry(block, var, width=width)
    entry.pack(fill="x", ipady=7)
    return block, entry


def round_rect(canvas, x, y, w, h, r, **kw):
    """مستطيل بزوايا مدورة مرسوم على الكانفاس (الصورة بتبان حوالين الزوايا)."""
    x2, y2 = x + w, y + h
    points = (x + r, y, x + r, y, x2 - r, y, x2 - r, y, x2, y, x2, y + r, x2, y + r,
              x2, y2 - r, x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2, x + r, y2, x + r, y2,
              x, y2, x, y2 - r, x, y2 - r, x, y + r, x, y + r, x, y)
    return canvas.create_polygon(points, smooth=True, **kw)


class CanvasButton:
    """زرار مدور مرسوم على الكانفاس، بنفس أوامر UiButton (config / set_enabled)."""

    STYLES = {
        "primary": dict(bg=ACCENT, fg="#140a02", hover=ACCENT_HI, off=ACCENT_DIM, line=ACCENT),
        "secondary": dict(bg=GHOST, fg=TEXT, hover=GHOST_HI, off="#151a25", line="#3a455c"),
    }
    _count = 0

    def __init__(self, canvas, text, command, x, y, w, h, kind="secondary", size=12):
        CanvasButton._count += 1
        tag = "cbtn%d" % CanvasButton._count
        self.canvas, self.command = canvas, command
        self.style = self.STYLES[kind]
        self.kw = {"text": text, "state": "normal"}
        self.shape = round_rect(canvas, x, y, w, h, 14, fill=self.style["bg"],
                                outline=self.style["line"], tags=tag)
        self.label = canvas.create_text(x + w // 2, y + h // 2, text=text, tags=tag,
                                        fill=self.style["fg"], font=(UI_FONT, size, "bold"))
        canvas.tag_bind(tag, "<Enter>", lambda e: self._hover(True))
        canvas.tag_bind(tag, "<Leave>", lambda e: self._hover(False))
        canvas.tag_bind(tag, "<ButtonRelease-1>", lambda e: self.invoke())

    def invoke(self):
        if self.kw["state"] == "normal":
            self.command()

    def _hover(self, inside):
        if self.kw["state"] != "normal":
            return
        self.canvas.itemconfig(self.shape, fill=self.style["hover" if inside else "bg"])
        self.canvas.config(cursor="hand2" if inside else "")

    def config(self, text=None, **_kw):
        if text is not None:
            self.kw["text"] = text
            self.canvas.itemconfig(self.label, text=text)

    def set_enabled(self, enabled):
        self.kw["state"] = "normal" if enabled else "disabled"
        self.canvas.itemconfig(self.shape, fill=self.style["bg" if enabled else "off"],
                               outline=self.style["line"] if enabled else BORDER)
        self.canvas.itemconfig(self.label, fill=self.style["fg"] if enabled else MUTED)


class Toast:
    """بابل فوق في نص الشاشة (فوق GameLoop) من غير ما تسحب الفوكس من اللعبة."""

    COLORS = {"wait": ACCENT, "ok": OK, "error": ERR}

    def __init__(self, root, on_click):
        self.root, self.on_click = root, on_click
        self.win = None
        self.state, self.text = "", ""
        self._generation = 0

    def show(self, state, text):
        self.close()
        self.state, self.text = state, text
        color = self.COLORS.get(state, ACCENT)
        width, height = 560, 64 if len(text) < 60 else 92
        win = self.win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.configure(bg=color)
        inner = tk.Frame(win, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=2, pady=2)
        bar = tk.Frame(inner, bg=color, width=6)
        bar.pack(side="right", fill="y")
        label = tk.Label(inner, text=text, bg=PANEL, fg=TEXT, wraplength=width - 60,
                         justify="center", font=(UI_FONT, 11, "bold"))
        label.pack(fill="both", expand=True, padx=16)
        for widget in (inner, label):
            widget.bind("<Button-1>", lambda e: self._clicked())
        x = max((win.winfo_screenwidth() - width) // 2, 0)
        win.geometry("%dx%d+%d+%d" % (width, height, x, 16))
        self._no_focus(win)
        win.deiconify()
        win.attributes("-topmost", True)
        round_corners(win, 14)
        if state == "ok":
            generation = self._generation
            self.root.after(TOAST_OK_MS,
                            lambda: generation == self._generation and self.close())

    def _no_focus(self, win):
        if sys.platform != "win32":
            return
        try:
            win.update_idletasks()
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
            style = user32.GetWindowLongW(hwnd, -20)
            # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x00000080)
        except Exception:
            pass

    def _clicked(self):
        state = self.state
        self.close()
        if state == "error":
            self.on_click()

    def close(self):
        self._generation += 1
        self.state, self.text = "", ""
        win, self.win = self.win, None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass


class App:
    def __init__(self, root, font_files=None):
        global UI_FONT
        self.root = root
        self.font_files = list(font_files or [])
        self.font_family, self.font_source = pick_ui_font(root, self.font_files)
        UI_FONT = self.font_family          # لازم قبل بناء أي زرار أو ليبل
        try:                                 # الخط بمقاس ثابت حتى لو ويندوز مكبّر 125%
            root.tk.call("tk", "scaling", 96 / 72.0)
        except Exception:
            pass
        self.events = queue.Queue()          # من الـ threads للواجهة
        self.engine = Engine(log=self.log_threadsafe,
                             ask=self.ask_threadsafe,
                             on_state=self.state_threadsafe,
                             confirm=self.confirm_threadsafe,
                             on_status=self.status_threadsafe,
                             on_progress=self.progress_threadsafe)
        self.debug = "--debug" in sys.argv
        self.account = None
        self.busy = False
        self.settings_win = None
        self.accounts_win = None
        self._emu_cache = None
        self.picker = None
        self.picker_rows = None
        self._last_error = ""
        self.toast = Toast(root, self.open_error_details)
        self._gate_line = None
        self._gate_logged_at = 0.0
        self._adb_connect_at = 0.0
        self._adb_connecting = False
        self._heartbeat = time.time()
        self._watchdog_warned = False
        self._watchdog_stop = threading.Event()
        self.splash = None
        self.bg_photo = None
        self._gate_state = None
        self._gate_polling = False
        self.pinned = False
        self._hotkey_stop = None
        self._hotkey_ok = False
        self._hotkey_thread_id = None
        self.adb_preparing = False

        # adb: بتاع GameLoop الأول لو موجود، وإلا بتاعنا - وبيتثبت هنا مرة واحدة
        self.adb_binary, self.adb_source = adb_boot.choose_adb(
            self.engine.settings, lambda *_a, **_k: None)
        if self.adb_binary:
            adb.set_adb_path(self.adb_binary)     # مفيش نسختين adb بعد كده
        self._adb_checked_at = time.time()
        self._boot_until = 0.0                    # المحاكي بيقلع لحد الوقت ده
        self._boot_job = None
        self._boot_next_try = 0.0
        self._adb_log_at = 0.0

        # المقاس الطبيعي: اللي البرنامج سجله قبل أي تغيير، مش الخانات اللي فوق
        self.natural_captured = self.capture_natural_size()

        root.title(APP_TITLE)
        root.configure(bg=BORDER)
        try:
            root.overrideredirect(True)          # من غير شريط عنوان ويندوز
        except Exception:
            pass
        center_on(root, WINDOW_W, WINDOW_H)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.apply_icon()
        self.build_main()
        self.apply_taskbar()               # زرار في شريط المهام من أول لحظة
        self.start_hotkey()                # Ctrl+Alt+K يطلّع اللانشر فوق اللعبة
        self.start_watchdog()              # لو الواجهة وقفت، نسجل سطر بدل ما تفضل ساكتة
        self.root.after(100, self.pump)
        self.refresh_header()
        self.log_font_choice()
        self.log_natural_size()
        self.log_adb_state()
        self.log_paths()
        self.log_assets()
        self.log_network_state()
        self.log_taps_path()

        # النافذة جاهزة ورا شاشة التحميل، وشاشة التحميل 3 ثواني بالظبط
        try:
            root.withdraw()
            self.show_splash()
        except Exception:
            self.finish_splash()

    def adb_ready(self):
        """adb.exe موجود فعلاً؟ (تنفيذ والعب مش محتاجينه، فتح الحساب بس).

        فحص ملف على المسار اللي اخترناه - مش بحث في الديسك كل مرة.
        لو مش موجود، بندور تاني كل 30 ثانية (ممكن يكون حطه والبرنامج فاتح).
        """
        try:
            if self.adb_binary and os.path.isfile(self.adb_binary):
                return True
            if time.time() - self._adb_checked_at > 30:
                self._adb_checked_at = time.time()
                binary, source = adb_boot.choose_adb(self.engine.settings,
                                                     lambda *_a, **_k: None)
                if binary:
                    self.adb_binary, self.adb_source = binary, source
                    adb.set_adb_path(binary)
                    return True
        except Exception:
            pass
        return False

    def log_taps_path(self):
        """سطر واحد: ملف أرقام الدوسات اللي بيتعدل من غير بناء."""
        try:
            taps_module.load_taps(lambda *_a, **_k: None)
            self.log("أرقام الدوسات: %s" % taps_module.taps_path())
            self.log("زرار فتح حساب: بيفتح قائمة الحسابات")
        except Exception:
            pass

    def save_screen_shot(self):
        """زرار صورة الشاشة: بيحفظ صورة المحاكي في settings\\screen.png."""
        path = os.path.join(config.settings_dir(), "screen.png")

        def job():
            saved = adb.save_screen(path, self.log_threadsafe)
            if not saved:
                self.log_threadsafe("مقدرتش أجيب صورة الشاشة - المحاكي مش متصل", "err")
                return
            size = adb.screen_size(self.log_threadsafe)
            self.log_threadsafe("صورة الشاشة: %s (%s)"
                                % (saved, "%dx%d" % size if size else "المقاس مش معروف"))

        threading.Thread(target=job, daemon=True).start()

    def log_network_state(self):
        """فحص مرة واحدة: لو مكتبة شبكة مش متضمنة في الـ exe، نعرف من أول تشغيل."""
        missing = network_modules_ok()
        if missing:
            self.log("مكتبات الشبكة ناقصة: %s" % ", ".join(missing), "err")
        else:
            self.log("مكتبات الشبكة: تمام")

    def log_paths(self):
        """سطر واحد: ملفات البرنامج كلها جنبه، مش جوه فولدر مؤقت."""
        try:
            self.log("المسارات: البرنامج %s | الإعدادات %s"
                     % (config.app_dir(), config.settings_dir()))
        except Exception:
            pass

    def log_adb_state(self):
        """سطر واحد عن adb: اللي اتختار، أو إنه ناقص (والباقي بيشتغل عادي)."""
        self.adb_ok = self.adb_ready()
        if self.adb_ok:
            self.log("adb: %s (%s)" % (self.adb_binary, self.adb_source))
            return
        self.log(ADB_MISSING_LOG, "err")
        try:
            self.status_label.config(text=ADB_MISSING_LOG, fg=ERR)
        except Exception:
            pass

    def capture_natural_size(self):
        """لو مفيش مقاس طبيعي متسجل: نسجله من الشاشة دلوقتي.

        ده نفس اللي المحرك بيعمله أول مرة قبل ما يغيّر الدقة، وبيراعي إن المحطة
        ممكن تكون جديدة وعمرها ما طبقت منظور. الخانات التلاتة (العرض/الطول/الفريمات)
        مش بتدخل في الحساب هنا خالص.
        """
        settings = self.engine.settings
        try:
            if settings.get("base_width") and settings.get("base_height"):
                return False
        except Exception:
            pass
        try:
            mode = pubg_res.current_mode()
        except Exception:
            mode = None
        if not mode:
            return False
        try:
            settings["base_width"] = int(mode[0])
            settings["base_height"] = int(mode[1])
            settings["base_hz"] = int(mode[2]) if len(mode) > 2 else 0
            self.engine.save()
            return True
        except Exception:
            return False

    def log_natural_size(self):
        """سطر: المقاس الطبيعي اللي البوابة بتقارن بيه."""
        settings = self.engine.settings
        width = settings.get("base_width") or 0
        height = settings.get("base_height") or 0
        if width and height:
            self.log("المقاس الطبيعي: %dx%d%s"
                     % (width, height, " (اتقرأ من الشاشة)" if self.natural_captured else ""))
        else:
            self.log("المقاس الطبيعي مش معروف - مقدرتش أقرا دقة الشاشة", "err")

    def log_assets(self):
        """سطر واحد: الخلفية وشاشة التحميل جايين من أنهي ملف بالظبط (أو ليه ما اتحملوش)."""
        path = getattr(self, "_bg_path", "")
        error = getattr(self, "_bg_error", "")
        others = getattr(self, "_bg_others", [])
        if error:
            self.log("الخلفية ما اتقريتش (%s) - استخدمت التدرج" % error, "err")
        elif path:
            line = "الخلفية: %s" % path
            if others:
                line += " (وموجود كمان: %s)" % ", ".join(others)
            self.log(line)
        else:
            self.log("الخلفية: مفيش assets\\background.png - استخدمت التدرج")
        splash = asset("splash.gif")
        self.log("شاشة التحميل: %s" % (splash or "مفيش - بتفتح على طول"))

    def log_font_choice(self):
        """سطر واحد: الخط المستخدم وجاي من فين."""
        folder = fonts_dir()
        if self.font_source.startswith("assets"):
            self.log("الخط المستخدم: %s - من assets\\fonts (%d ملف)"
                     % (self.font_family, len(self.font_files)))
        elif not os.path.isdir(folder):
            self.log("الخط المستخدم: %s - من النظام (مفيش فولدر assets\\fonts)"
                     % self.font_family)
        elif font_file_count(folder):
            self.log("الخط المستخدم: %s - من النظام (فيه خطوط في assets\\fonts بس مش ظاهرة)"
                     % self.font_family)
        else:
            self.log("الخط المستخدم: %s - من النظام (فولدر assets\\fonts فاضي)"
                     % self.font_family)

    def unload_fonts(self):
        try:
            unregister_private_fonts(getattr(self, "font_files", []))
        finally:
            self.font_files = []

    # ================================================================ الأيقونة
    def apply_icon(self):
        path = asset("icon.ico")
        if not path:
            return
        try:
            self.root.iconbitmap(path)
        except Exception:
            pass

    # ================================================================ شاشة التحميل
    def show_splash(self):
        """شاشة تحميل مستقلة فيها GIF، 3 ثواني، وبعدها الواجهة.

        مقاس النافذة = مقاس الـ GIF نفسه بالظبط (من غير قص ولا تمديد)،
        ومن غير أي كلام أو شريط تقدم فوق الصورة.
        """
        frames = self._load_gif(asset("splash.gif"))
        if frames:
            try:
                width, height = frames[0].width(), frames[0].height()
            except Exception:
                width, height = SPLASH_W, SPLASH_H
        else:
            width, height = SPLASH_W, SPLASH_H

        win = tk.Toplevel(self.root)
        self.splash = win
        win.overrideredirect(True)
        win.configure(bg=BG)
        center_on(win, width, height)

        canvas = tk.Canvas(win, width=width, height=height, bg=BG, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True)
        self._splash_canvas = canvas
        self._splash_frames = frames
        self._splash_item = None

        if frames:
            self._splash_item = canvas.create_image(width // 2, height // 2, image=frames[0])
            self._animate_splash(0)
        else:
            canvas.create_text(width // 2, height // 2 - 26, text="KUNAI",
                               fill=TEXT, font=(UI_FONT, 30, "bold"))
            canvas.create_text(width // 2, height // 2 + 12, text="LAUNCHER",
                               fill=ACCENT, font=(UI_FONT, 11, "bold"))
            canvas.create_text(width // 2, height - 26, text="جاري التحميل ...",
                               fill=MUTED, font=(UI_FONT, 9))
            self._splash_bar = canvas.create_rectangle(60, height - 44, 62, height - 40,
                                                       fill=ACCENT, outline="")
            self._splash_started = 0
            win.after(60, self._splash_progress)

        win.after(SPLASH_MS, self.finish_splash)
        round_corners(win, 14)
        self._fade(win, 0.0, 0.08)                     # دخلة ناعمة
        win.after(SPLASH_MS - 360, lambda: self._fade(win, 1.0, -0.09))   # وخروج ناعم
        if frames:
            line = canvas.create_rectangle(0, height - 3, 0, height, fill=ACCENT, outline="")
            self._splash_line(win, canvas, line, width, height, time.time())

    def _fade(self, win, alpha, step):
        try:
            if not win.winfo_exists():
                return
            alpha = min(1.0, max(0.0, alpha + step))
            win.attributes("-alpha", alpha)
            if 0.0 < alpha < 1.0:
                win.after(30, self._fade, win, alpha, step)
        except Exception:
            pass

    def _splash_line(self, win, canvas, line, width, height, started):
        try:
            if self.splash is not win:
                return
            ratio = min(1.0, (time.time() - started) * 1000.0 / SPLASH_MS)
            canvas.coords(line, 0, height - 3, int(width * ratio), height)
            if ratio < 1.0:
                win.after(40, self._splash_line, win, canvas, line, width, height, started)
        except Exception:
            pass

    def _load_gif(self, path):
        """كل فريمات الـ GIF. لو مفيش ملف، بيرجع ليستة فاضية."""
        if not path:
            return []
        frames = []
        try:
            index = 0
            while index < 600:
                frames.append(tk.PhotoImage(file=path, format="gif -index %d" % index))
                index += 1
        except Exception:
            pass
        return frames

    def _animate_splash(self, index):
        if not self.splash or not self._splash_frames:
            return
        try:
            frame = self._splash_frames[index % len(self._splash_frames)]
            self._splash_canvas.itemconfig(self._splash_item, image=frame)
            self.splash.after(90, self._animate_splash, index + 1)
        except Exception:
            pass

    def _splash_progress(self):
        if not self.splash:
            return
        try:
            self._splash_started += 60
            ratio = min(1.0, self._splash_started / float(SPLASH_MS))
            width = self.splash.winfo_width() or SPLASH_W
            height = self.splash.winfo_height() or SPLASH_H
            x = 60 + int((width - 120) * ratio)
            self._splash_canvas.coords(self._splash_bar, 60, height - 44, max(x, 62),
                                       height - 40)
            if ratio < 1.0:
                self.splash.after(60, self._splash_progress)
        except Exception:
            pass

    def finish_splash(self):
        """بعد 3 ثواني: اقفل شاشة التحميل واعرض الواجهة."""
        win, self.splash = self.splash, None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        try:
            self.root.deiconify()
            self.root.lift()
            round_corners(self.root, 16)
            self.apply_taskbar()           # الزر بيفضل موجود بعد الزرع كمان
        except Exception:
            pass
        self.refresh_account_gate()
        if not self._gate_polling:
            self._gate_polling = True
            try:
                self.root.after(GATE_POLL_MS, self._gate_tick)
            except Exception:
                self._gate_polling = False

    # ================================================================ الواجهة
    def build_main(self):
        shell = tk.Frame(self.root, bg=BORDER)
        shell.pack(fill="both", expand=True)
        inner = tk.Frame(shell, bg=BG)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        self.canvas = tk.Canvas(inner, width=WINDOW_W - 2, height=WINDOW_H - 2, bg=BG,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.paint_background()

        self.build_titlebar()
        self.build_left()
        self.build_right()

    def paint_background(self):
        """الصورة كلها مصغّرة على قد النافذة (من غير قص ولا تمديد)، وإلا تدرج داكن.

        tkinter ما بيعرفش يصغّر، فبنستخدم zoom/subsample بأرقام صحيحة:
        1200x720 ← 900x540 = zoom(3).subsample(4) مثلاً.
        """
        photo = None
        found = []
        try:
            found = asset_candidates("background.png")
        except Exception:
            found = []
        path = found[0] if found else ""
        self._bg_path = path
        self._bg_others = found[1:]
        self._bg_error = ""
        if path:
            try:
                photo = tk.PhotoImage(file=path)
            except Exception as exc:
                photo = None
                self._bg_error = "%s: %s" % (path, exc)
                config.write_error("ui/background", exc)
        if photo is not None:
            self._bg_layers = [photo]          # لازم نمسك الأصل وإلا بيتشال من الذاكرة
            pair = fit_scale(photo.width(), photo.height(), WINDOW_W, WINDOW_H)
            scaled = photo
            if pair:
                zoom, subsample = pair
                try:
                    if zoom > 1:
                        scaled = scaled.zoom(zoom)
                        self._bg_layers.append(scaled)
                    if subsample > 1:
                        scaled = scaled.subsample(subsample)
                        self._bg_layers.append(scaled)
                except Exception:
                    scaled = photo
            self.bg_photo = scaled
            self.canvas.create_image(WINDOW_W // 2, WINDOW_H // 2, image=scaled)
        else:
            top, bottom = "#0d121c", "#070a10"
            steps = 48
            for i in range(steps):
                y1 = int(WINDOW_H * i / steps)
                y2 = int(WINDOW_H * (i + 1) / steps) + 1
                self.canvas.create_rectangle(0, y1, WINDOW_W, y2,
                                             fill=_mix(top, bottom, i / float(steps)),
                                             outline="")

    def build_titlebar(self):
        bar = tk.Frame(self.canvas, bg=PANEL, height=44)
        bar.place(x=0, y=0, width=WINDOW_W - 2, height=44)
        bar.pack_propagate(False)
        self.titlebar = bar

        right = tk.Frame(bar, bg=PANEL)
        right.pack(side="right", padx=(0, 8))
        IconButton(right, "close", self.on_close, danger=True).pack(side="right")
        IconButton(right, "settings", self.open_settings).pack(side="right", padx=2)
        self.pin_btn = IconButton(right, "pin", self.toggle_pin)
        self.pin_btn.pack(side="right", padx=2)
        IconButton(right, "log", self.toggle_log).pack(side="right", padx=2)
        IconButton(right, "minimize", self.on_hide).pack(side="right", padx=2)

        left = tk.Frame(bar, bg=PANEL)
        left.pack(side="left", padx=16)
        brand = tk.Label(left, text="KUNAI", bg=PANEL, fg=TEXT, font=(UI_FONT, 13, "bold"))
        brand.pack(side="left")
        sub = tk.Label(left, text="LAUNCHER", bg=PANEL, fg=ACCENT,
                       font=(UI_FONT, 9, "bold"))
        sub.pack(side="left", padx=(6, 0))

        # تحريك النافذة من الشريط العلوي بس (مش من أي حتة في البرنامج)
        for widget in (bar, left, brand, sub):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)

    def _drag_start(self, event, win=None):
        """بداية السحب. Tk بيبعت event بس، فـ win اختياري (افتراضي: النافذة الرئيسية)."""
        target = win if win is not None else self.root
        try:
            target._drag_offset = (event.x_root - target.winfo_rootx(),
                                   event.y_root - target.winfo_rooty())
        except Exception:
            pass

    def _drag_move(self, event, win=None):
        """السحب نفسه: نفس الدالة للنافذة الرئيسية وللإعدادات."""
        target = win if win is not None else self.root
        try:
            dx, dy = getattr(target, "_drag_offset", (0, 0))
            target.geometry("+%d+%d" % (event.x_root - dx, event.y_root - dy))
        except Exception:
            pass

    def build_left(self):
        """الصندوق اللي في النص: الحجم، وتحته «العب» و«فتح حساب»."""
        canvas = self.canvas
        round_rect(canvas, BOX_X, BOX_Y, BOX_W, BOX_H, 24, fill=PANEL, outline=BORDER)
        x, inner_w, middle = BOX_X + 24, BOX_W - 48, BOX_X + BOX_W // 2
        canvas.create_text(middle, BOX_Y + 28, text="حجم الشاشة", fill=TEXT,
                           font=(UI_FONT, 13, "bold"))

        # ---------------- العرض والطول والفريمات + تنفيذ
        self.w_var = tk.StringVar(value=str(self.engine.settings.get("width", 1280)))
        self.h_var = tk.StringVar(value=str(self.engine.settings.get("height", 720)))
        self.fps_var = tk.StringVar(value=str(self.engine.settings.get("fps", 60)))
        cell = (inner_w - 24) // 3
        for index, (caption, var) in enumerate((("العرض", self.w_var),
                                                ("الطول", self.h_var),
                                                ("الفريمات", self.fps_var))):
            left = x + index * (cell + 12)
            canvas.create_text(left + cell // 2, BOX_Y + 62, text=caption, fill=MUTED,
                               font=(UI_FONT, 9, "bold"))
            round_rect(canvas, left, BOX_Y + 78, cell, 52, 12, fill=FIELD, outline=BORDER)
            entry = dark_entry(canvas, var, width=4, size=17)
            entry.config(highlightthickness=0)
            entry.place(x=left + 8, y=BOX_Y + 84, width=cell - 16, height=40)

        self.apply_btn = CanvasButton(canvas, "تنفيذ", self.on_apply, x, BOX_Y + 142,
                                      inner_w, 40, size=11)
        # ---------------- العب
        self.launch_btn = CanvasButton(canvas, "العب", self.on_launch_game, x, BOX_Y + 206,
                                       inner_w, 66, kind="primary", size=18)
        # ---------------- فتح حساب (مقفول لحد ما اللعبة تشتغل بالمنظور الأساسي)
        self.open_btn = CanvasButton(canvas, "فتح حساب", self.on_open_account, x,
                                     BOX_Y + 284, inner_w, 52, size=13)
        self.open_btn.set_enabled(False)

        self.account_label = tk.Label(canvas, text="مفيش حساب مفتوح", bg=PANEL, fg=MUTED,
                                      font=(UI_FONT, 9), anchor="e")
        self.account_label.place(x=x + 136, y=BOX_Y + 350, width=inner_w - 136, height=34)
        self.close_btn = CanvasButton(canvas, "إغلاق الحساب", self.on_close_account, x,
                                      BOX_Y + 350, 124, 34, size=9)
        self.close_btn.set_enabled(False)

        self.gate_label = tk.Label(canvas, text="", bg=PANEL, fg=MUTED, font=(UI_FONT, 8))
        self.gate_label.place(x=x, y=BOX_Y + 394, width=inner_w, height=20)
        self.status_label = tk.Label(canvas, text="", bg=PANEL, fg=TEXT, font=(UI_FONT, 9),
                                     justify="center", wraplength=inner_w - 8)
        self.status_label.place(x=x, y=BOX_Y + 416, width=inner_w, height=50)

        self.refresh_account_gate()

    def build_right(self):
        # سجل بيتفتح ويقفل من أيقونة في الشريط العلوي (مقفول في الأول عشان الصورة تبان)
        self.log_card = Card(self.canvas, "LOG")
        wrap = tk.Frame(self.log_card.body, bg=PANEL)
        wrap.pack(fill="both", expand=True)
        self.log_box = tk.Text(wrap, height=10, wrap="word", state="disabled", bg=FIELD,
                               fg=TEXT, insertbackground=TEXT, relief="flat", bd=0,
                               highlightthickness=1, highlightbackground=BORDER,
                               font=(UI_FONT, 9), padx=10, pady=8, spacing1=2, spacing3=2)
        scroll = tk.Scrollbar(wrap, command=self.log_box.yview, bg=PANEL_2,
                              troughcolor=PANEL, activebackground=MUTED, bd=0,
                              highlightthickness=0, width=10, relief="flat")
        self.log_box.config(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y", padx=(4, 0))
        self.log_box.pack(side="left", fill="both", expand=True)
        self.log_visible = False

        # ---------------- شريط سفلي: مسار اللعبة + إرجاع المنظور
        footer = tk.Frame(self.canvas, bg=BG)
        footer.place(x=0, y=WINDOW_H - 46, width=WINDOW_W - 2, height=44)
        self.canvas.create_line(0, WINDOW_H - 47, WINDOW_W, WINDOW_H - 47, fill=BORDER)

        self.restore_btn = UiButton(footer, "إرجاع المنظور", self.on_restore, kind="ghost",
                                    size=9)
        self.restore_btn.pack(side="right", padx=(8, 16), pady=6)
        self.hotkey_label = tk.Label(footer, text="%s فوق اللعبة" % HOTKEY_TEXT, bg=BG,
                                     fg=MUTED, font=(UI_FONT, 8), anchor="e")
        self.hotkey_label.pack(side="right", padx=(8, 4))
        self.path_label = tk.Label(footer, text="-", bg=BG, fg=MUTED, font=(UI_FONT, 8),
                                   anchor="w")
        self.path_label.pack(side="left", padx=18, fill="x", expand=True)

    def toggle_log(self):
        """فتح/قفل لوحة السجل فوق النص الفني."""
        if self.log_visible:
            self.log_card.place_forget()
            self.log_visible = False
            return
        self.log_card.place(x=WINDOW_W - 472, y=56, width=450, height=WINDOW_H - 110)
        self.log_visible = True
        try:
            self.log_card.lift()
            self.log_box.see("end")
        except Exception:
            pass

    def refresh_header(self):
        self.path_label.config(text=game.game_path(self.engine.settings) or "-")

    # ================================================================ الحالة
    def set_busy(self, busy):
        self.busy = busy
        self.apply_btn.set_enabled(not busy)
        self.launch_btn.set_enabled(not busy)
        try:
            self.root.config(cursor="watch" if busy else "")
        except Exception:
            pass
        self.refresh_account_gate()

    def refresh_account_gate(self):
        """«فتح حساب» بيتفتح بس لما اللعبة شغالة والمنظور الأساسي مطبق.

        بيستخدم نفس اللي البرنامج بيعرفه أصلاً: pubg_res.game_running() (اللي المحرك
        بيستخدمها) و pubg_res.current_mode() مقارنة بالمنظور الأساسي المحفوظ.
        مفيش أي نظام تحقق جديد، ومنطق فتح الحساب نفسه ما اتلمسش.
        """
        try:
            enabled, hint = self.account_gate()
        except Exception:
            enabled, hint = False, ""
        self.apply_gate(enabled, hint)

    def apply_gate(self, enabled, hint):
        """تطبيق نتيجة البوابة على الزرار (في الواجهة بس) + سطر السبب في السجل."""
        self._gate_state = enabled
        blocked = bool(self.busy or self.adb_preparing)
        self.open_btn.set_enabled(enabled and not blocked)
        text = hint or ""
        if enabled and blocked:
            text = "جاهز - بس فيه عملية شغالة دلوقتي"
        try:
            self.gate_label.config(text=text, fg=OK if enabled else MUTED)
        except Exception:
            pass
        self.log_gate_line(text, enabled)

    def log_gate_line(self, hint, enabled):
        """سطر البوابة في السجل: أول ما يتغير، وبعدين مرة كل دقيقة (مش كل 2.5 ثانية)."""
        text = hint or ""
        now = time.time()
        if text == self._gate_line and now - self._gate_logged_at < GATE_LOG_EVERY_S:
            return
        self._gate_line = text
        self._gate_logged_at = now
        try:
            self.log(text, "ok" if enabled else "info")
        except Exception:
            pass

    def account_gate(self):
        """(يتاح؟, السطر اللي بيتكتب تحت الزرار) - قراءة فقط من الحاجات الموجودة.

        المقاس اللي بنقارن بيه هو المقاس الطبيعي المحفوظ (base_width/base_height)
        اللي البرنامج بيسجله قبل أي تغيير، مش العرض/الطول اللي في الخانات.
        المقارنة على العرض والطول بس، والفريمات مش شرط.
        """
        if not self.adb_ready():
            return False, ADB_MISSING_SHORT
        if self.account:
            return False, "مش جاهز: فيه حساب مفتوح - اقفله الأول"
        settings = self.engine.settings
        try:
            base_w = int(settings.get("base_width") or 0)
            base_h = int(settings.get("base_height") or 0)
        except (TypeError, ValueError):
            base_w = base_h = 0
        if not base_w or not base_h:
            return False, "مش جاهز: المقاس الطبيعي مش متسجل - الإعدادات ← اقرأ من الشاشة"
        try:
            running = pubg_res.game_running()
        except Exception:
            running = False
        if not running:
            if self.booting():
                return False, BOOT_LINE
            return False, "مش جاهز: المحاكي مش شغال"
        try:
            mode = pubg_res.current_mode()
        except Exception:
            mode = None
        if not mode:
            return False, "مش جاهز: مقدرتش أقرا دقة سطح المكتب"
        if (int(mode[0]), int(mode[1])) != (base_w, base_h):
            return False, ("مش جاهز: سطح المكتب %dx%d - لازم %dx%d"
                           % (mode[0], mode[1], base_w, base_h))
        status, emu = self.emulator_mode()
        if status == "no_device":
            if self.booting():
                return False, BOOT_LINE       # المحاكي لسه بيقلع: استنى بدل ما نقول مش شايفه
            if self.start_boot_watch_if_due():
                # اللعبة مفتوحة (من هنا أو بإيده) وadb لسه ما شافهاش: بنستنى لوحدنا
                return False, BOOT_LINE
            self.request_adb_connect()        # نحاول نوصله في الخلفية (مش بنفتح البوابة)
            return False, "مش جاهز: adb مش شايف المحاكي"
        if status != "ok" or not emu:
            return False, "مش جاهز: مقدرتش أقرا مقاس المحاكي"
        if (int(emu[0]), int(emu[1])) != (base_w, base_h):
            # مقاس المحاكي مش زي المقاس الطبيعي: البوابة بتفتح برضه (الدوسات بالنسب)،
            # بس السطر بيقول المقاسين عشان لو الضغطات راحت بعيد يبقى السبب واضح.
            return True, ("جاهز: المحاكي %dx%d (المقاس الطبيعي %dx%d)"
                          % (emu[0], emu[1], base_w, base_h))
        return True, "جاهز: سطح المكتب والمحاكي %dx%d" % (base_w, base_h)

    def request_adb_connect(self):
        """محاولة توصيل adb بالمحاكي في الخلفية - مرة كل 20 ثانية، من غير قتل ولا تنضيف.

        البوابة نفسها ما بتتفتحش من ده: ده بس بيخلي الفحص يقدر يشوف المحاكي.
        """
        if self.booting():
            return                            # حلقة انتظار الإقلاع شغالة بدلنا
        now = time.time()
        if self._adb_connecting or now - self._adb_connect_at < ADB_CONNECT_EVERY_S:
            return
        self._adb_connect_at = now
        self._adb_connecting = True

        def work():
            try:
                ok = adb_boot.ensure_connected(self.engine.settings,
                                               lambda *_a, **_k: None)
                if not ok:
                    self._log_adb_retry()
                if ok:
                    self._emu_cache = None
                    self.events.put(("log", "adb بقى شايف المحاكي - البوابة هتقرا المقاس", "ok"))
                    try:
                        enabled, hint = self.account_gate()
                    except Exception:
                        enabled, hint = False, ""
                    self.events.put(("gate", enabled, hint))
            except Exception as exc:
                config.write_error("ui/adb-connect", exc)
            finally:
                self._adb_connecting = False

        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception as exc:
            self._adb_connecting = False
            config.write_error("ui/adb-connect-start", exc)

    # ---------------------------------------------------------------- إقلاع المحاكي
    def booting(self):
        """المحاكي بيتقلع دلوقتي؟ (بعد «العب»/«تنفيذ» بنستنى adb بدل ما نقول مش شايفه)."""
        return time.time() < self._boot_until

    def _log_adb_retry(self):
        """سطر واحد كل دقيقة: adb لسه مش شايف المحاكي (مش كل 20 ثانية)."""
        now = time.time()
        if now - self._adb_log_at < ADB_RETRY_LOG_EVERY_S:
            return
        self._adb_log_at = now
        self.events.put(("log", "adb لسه مش شايف المحاكي - بحاول تاني لوحده كل 20 ثانية",
                         "info"))

    def start_boot_watch_if_due(self):
        """نبدأ حلقة انتظار adb لو مفيش واحدة شغالة (سواء اللعبة اتفتحت من هنا أو بإيده)."""
        if self._boot_job is not None or self.adb_preparing:
            return False
        if time.time() < self._boot_next_try:
            return False
        self._boot_next_try = time.time() + BOOT_RETRY_COOLDOWN_S
        self._start_boot_watch()
        return True

    def _start_boot_watch(self):
        """بعد تشغيل المحاكي: نستنى adb يشوفه (لحد 3 دقايق) والسطر يقول «بيقلع... استنى».

        من غير ده، السطر كان بيفضل «adb مش شايف المحاكي» طول ما المحاكي بيقلع،
        والمستخدم كان بيقفل اللعبة من التاسك مانجر ويشغّل adb بإيده عشان الزرار يفتح.
        """
        self._boot_until = time.time() + BOOT_WAIT_S
        if self._boot_job is not None or self.adb_preparing:
            return

        def work():
            try:
                ok = adb_boot.prepare(self.engine.settings, self.log_threadsafe,
                                      wait_seconds=BOOT_WAIT_S)
                if ok:
                    self._emu_cache = None
                    self.log_threadsafe("المحاكي جاهز على adb", "ok")
                else:
                    self.log_threadsafe("adb مش شايف المحاكي بعد %d ثانية - شغّل ببجي من "
                                        "«العب» تاني أو بص على settings\\errors.txt"
                                        % BOOT_WAIT_S, "err")
            except Exception as exc:
                config.write_error("ui/boot-watch", exc)
            finally:
                self._boot_until = 0.0
                self._boot_job = None
                try:
                    enabled, hint = self.account_gate()
                except Exception:
                    enabled, hint = False, ""
                self.events.put(("gate", enabled, hint))

        try:
            self._boot_job = threading.Thread(target=work, daemon=True)
            self._boot_job.start()
        except Exception as exc:
            self._boot_job = None
            config.write_error("ui/boot-watch-start", exc)

    def emulator_mode(self):
        """("حالة", (عرض, طول)) لمقاس المحاكي من adb، بكاش 5 ثواني.

        الحالة: "ok" / "no_device" (adb مش شايف محاكي) / "unknown" (شايفه ومقدرتش أقرا).
        """
        now = time.time()
        cached = self._emu_cache
        if cached and now - cached[0] < EMU_SIZE_TTL:
            return cached[1], cached[2]
        try:
            status, size = adb.emulator_size(lambda *_a, **_k: None)
        except Exception as exc:
            config.write_error("ui/emu-size", exc)
            status, size = "unknown", None
        self._emu_cache = (now, status, size)
        return status, size

    def _gate_tick(self):
        """كل شوية: نتأكد إن اللعبة شغالة بالمنظور الأساسي (في thread، مش في الواجهة)."""
        try:
            if not self.splash and not self.busy:
                threading.Thread(target=self._gate_worker, daemon=True).start()
        except Exception:
            pass
        try:
            self.root.after(GATE_POLL_MS, self._gate_tick)
        except Exception:
            pass

    def _gate_worker(self):
        try:
            enabled, hint = self.account_gate()
        except Exception:
            return
        self.events.put(("gate", enabled, hint))

    # ================================================================ نوافذ ويندوز
    def hwnd(self, widget=None):
        """مقبض النافذة الحقيقي (Tk بيلف حواليه)."""
        try:
            user32 = ctypes.windll.user32
            target = widget if widget is not None else self.root
            return user32.GetParent(target.winfo_id()) or target.winfo_id()
        except Exception:
            return None

    def apply_taskbar(self):
        """زرار البرنامج في شريط المهام من أول ما يفتح (مش وقت الإخفاء بس)."""
        if sys.platform != "win32":
            return
        hwnd = self.hwnd()
        if not hwnd:
            return
        try:
            user32 = ctypes.windll.user32
            GWL_EXSTYLE, WS_EX_APPWINDOW, WS_EX_TOOLWINDOW = -20, 0x00040000, 0x00000080
            SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_FRAMECHANGED = 0x1, 0x2, 0x4, 0x20
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE,
                                  (style | WS_EX_APPWINDOW) & ~WS_EX_TOOLWINDOW)
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                                SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_FRAMECHANGED)
        except Exception:
            pass

    def game_pids(self):
        """{pid: اسم العملية} للمحاكي أو اللعبة اللي جواه."""
        pids = {}
        try:
            ok, out = adb.run(["tasklist", "/FO", "CSV", "/NH"], timeout=15)
        except Exception:
            return pids
        wanted = {name.lower() for name in GAME_PROCESS_NAMES}
        for line in (out or "").splitlines():
            parts = [part.strip().strip('"') for part in line.split(",")]
            if len(parts) < 2 or not parts[1].isdigit():
                continue
            if parts[0].lower() in wanted:
                pids[int(parts[1])] = parts[0]
        return pids

    def window_for_pids(self, pids):
        """(مقبض, عنوان, pid) لأكبر نافذة ظاهرة بتاعة أي عملية من دول."""
        if not pids or sys.platform != "win32":
            return None, "", 0
        try:
            user32 = ctypes.windll.user32
            found = []
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

            def callback(hwnd, _lparam):
                try:
                    if not user32.IsWindowVisible(hwnd):
                        return True
                    pid = ctypes.c_ulong(0)
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    if pid.value not in pids:
                        return True
                    length = user32.GetWindowTextLengthW(hwnd)
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buffer, length + 1)
                    rect = _RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    area = (rect.right - rect.left) * (rect.bottom - rect.top)
                    if area > 0:
                        found.append((area, hwnd, buffer.value, pid.value))
                except Exception:
                    pass
                return True

            user32.EnumWindows(WNDENUMPROC(callback), 0)
            if not found:
                return None, "", 0
            found.sort(key=lambda row: row[0], reverse=True)
            return found[0][1], found[0][2], found[0][3]
        except Exception:
            return None, "", 0

    def window_by_title(self):
        """آخر حل: بالعنوان، والمتصفحات مستبعدة."""
        if sys.platform != "win32":
            return None, ""
        try:
            user32 = ctypes.windll.user32
            found = []
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

            def callback(hwnd, _lparam):
                try:
                    if not user32.IsWindowVisible(hwnd):
                        return True
                    length = user32.GetWindowTextLengthW(hwnd)
                    if not length:
                        return True
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buffer, length + 1)
                    if not title_looks_like_game(buffer.value):
                        return True
                    rect = _RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    area = (rect.right - rect.left) * (rect.bottom - rect.top)
                    found.append((area, hwnd, buffer.value))
                except Exception:
                    pass
                return True

            user32.EnumWindows(WNDENUMPROC(callback), 0)
            if not found:
                return None, ""
            found.sort(key=lambda row: row[0], reverse=True)
            return found[0][1], found[0][2]
        except Exception:
            return None, ""

    def raise_window(self, hwnd):
        try:
            user32 = ctypes.windll.user32
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
            return True
        except Exception:
            return False

    def bring_game_forward(self):
        """يقلب على المحاكي/اللعبة المفتوحة (بالعملية الأول، وبالعنوان كآخر حل)."""
        pids = self.game_pids()
        hwnd, _title, pid = self.window_for_pids(pids)
        if hwnd:
            self.raise_window(hwnd)
            self.log("قلبت على اللعبة: %s (pid %d)" % (pids.get(pid, "؟"), pid))
            return True
        hwnd, title = self.window_by_title()
        if hwnd:
            self.raise_window(hwnd)
            self.log("قلبت على اللعبة بالنافذة: %s" % title)
            return True
        self.log("مقدرتش ألاقي نافذة اللعبة - بكمّل عادي.")
        return False

    # ================================================================ الهوتكي والدبوس
    def start_hotkey(self):
        """Ctrl+Alt+K: RegisterHotKey في thread لوحده عشان مفيش حاجة تاخد الرسالة."""
        if sys.platform != "win32":
            return
        self._hotkey_stop = threading.Event()
        stop = self._hotkey_stop

        def loop():
            try:
                user32 = ctypes.windll.user32
                kernel32 = ctypes.windll.kernel32
                MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
                VK_K, WM_HOTKEY, WM_QUIT = 0x4B, 0x0312, 0x12
                self._hotkey_thread_id = kernel32.GetCurrentThreadId()
                if not user32.RegisterHotKey(None, HOTKEY_ID,
                                             MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_K):
                    self.events.put(("log", "مقدرتش أسجل %s - ممكن برنامج تاني واخده."
                                     % HOTKEY_TEXT, "err"))
                    return
                self._hotkey_ok = True
                message = _MSG()
                while not stop.is_set():
                    got = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                    if got in (0, -1):
                        break
                    if message.message == WM_HOTKEY:
                        self.events.put(("hotkey",))
                user32.UnregisterHotKey(None, HOTKEY_ID)
                self._hotkey_ok = False
            except Exception as exc:
                config.write_error("ui/hotkey", exc)

        threading.Thread(target=loop, daemon=True).start()

    def stop_hotkey(self):
        """قبل القفل: نفك التسجيل ونقفل الـ thread."""
        try:
            if self._hotkey_stop is not None:
                self._hotkey_stop.set()
            if sys.platform == "win32" and self._hotkey_thread_id:
                ctypes.windll.user32.PostThreadMessageW(self._hotkey_thread_id, 0x12, 0, 0)
        except Exception:
            pass

    def show_above_game(self):
        """Ctrl+Alt+K: يطلّع اللانشر فوق اللعبة."""
        try:
            self.root.deiconify()
        except Exception:
            pass
        hwnd = self.hwnd()
        if hwnd:
            try:
                user32 = ctypes.windll.user32
                SW_RESTORE, HWND_TOPMOST = 9, -1
                SWP_NOSIZE, SWP_NOMOVE, SWP_SHOWWINDOW = 0x1, 0x2, 0x40
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                    SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW)
                user32.SetForegroundWindow(hwnd)
                user32.BringWindowToTop(hwnd)
            except Exception:
                pass
            if not self.pinned:
                try:
                    self.root.after(1200, self.drop_temporary_topmost)
                except Exception:
                    pass
        try:
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass

    def drop_temporary_topmost(self):
        """بعد ثانية: نشيل topmost المؤقت (لو مش مثبت بالدبوس). النافذة تفضل فوق اللعبة."""
        if self.pinned:
            return
        hwnd = self.hwnd()
        if not hwnd:
            return
        try:
            user32 = ctypes.windll.user32
            HWND_NOTOPMOST = -2
            SWP_NOSIZE, SWP_NOMOVE = 0x1, 0x2
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE)
            self.root.attributes("-topmost", False)
        except Exception:
            pass

    def toggle_pin(self):
        """الدبوس: اللانشر يفضل فوق اللعبة وهو شغال."""
        self.pinned = not self.pinned
        self.apply_pin()

    def apply_pin(self):
        try:
            self.pin_btn.set_active(self.pinned)
        except Exception:
            pass
        try:
            self.root.attributes("-topmost", self.pinned)
        except Exception:
            pass
        hwnd = self.hwnd()
        if hwnd:
            try:
                user32 = ctypes.windll.user32
                HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
                SWP_NOSIZE, SWP_NOMOVE = 0x1, 0x2
                user32.SetWindowPos(hwnd, HWND_TOPMOST if self.pinned else HWND_NOTOPMOST,
                                    0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE)
            except Exception:
                pass
        self.log("اللانشر اتثبت فوق اللعبة" if self.pinned else "اللانشر رجع عادي")

    # ================================================================ أحداث الأزرار
    def on_hide(self):
        """«إخفاء»: تصغير عادي. البرنامج دايماً في شريط المهام، فبيرجع من هناك."""
        try:
            hwnd = self.hwnd()
            if hwnd and ctypes.windll.user32.ShowWindow(hwnd, 6):      # SW_MINIMIZE
                return
            self.root.iconify()
        except Exception:
            try:
                self.root.iconify()
            except Exception:
                pass

    def on_launch_game(self):
        if self.engine.launch_game():
            self._start_boot_watch()          # المحاكي بيقلع: السطر بيقول استنى

    def on_apply(self):
        if self.engine.apply_perspective(self.w_var.get(), self.h_var.get(),
                                         self.fps_var.get()):
            self._start_boot_watch()          # «تنفيذ» بيعيد تشغيل المحاكي برضه

    def on_open_account(self):
        """«فتح حساب»: بيفتح قائمة الحسابات، والحجز بيحصل لما يدوس «افتح»."""
        try:
            if not self.adb_ready():
                self.log(ADB_MISSING_LOG, "err")
                try:
                    self.status_label.config(text=ADB_MISSING_LOG, fg=ERR)
                except Exception:
                    pass
                return
            if self.adb_preparing or self.account:
                return
            self.show_picker()
        except Exception as exc:
            config.write_error("ui/open-account", exc)
            try:
                self.log("مشكلة في زرار فتح حساب: %s" % exc, "err")
            except Exception:
                pass

    # ---------------------------------------------------------------- اختيار الحساب
    def show_picker(self):
        self.close_picker()
        box = self.picker = tk.Frame(self.canvas, bg=PANEL, highlightbackground=ACCENT,
                                     highlightthickness=2, bd=0)
        box.place(x=BOX_X - 20, y=BOX_Y - 16, width=BOX_W + 40, height=BOX_H + 32)
        head = tk.Frame(box, bg=PANEL)
        head.pack(fill="x", padx=18, pady=(14, 8))
        UiButton(head, "إغلاق", self.close_picker, kind="ghost", size=9).pack(side="left")
        UiButton(head, "تحديث", self.load_picker, kind="ghost", size=9
                 ).pack(side="left", padx=6)
        tk.Label(head, text="اختار حساب", bg=PANEL, fg=TEXT,
                 font=(UI_FONT, 14, "bold")).pack(side="right")

        area = tk.Frame(box, bg=PANEL)
        area.pack(fill="both", expand=True, padx=12, pady=(0, 14))
        view = tk.Canvas(area, bg=PANEL, highlightthickness=0, bd=0)
        scroll = tk.Scrollbar(area, command=view.yview, width=10, bd=0, relief="flat",
                              bg=PANEL_2, troughcolor=PANEL)
        view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        view.pack(side="left", fill="both", expand=True)
        rows = tk.Frame(view, bg=PANEL)
        window = view.create_window(0, 0, window=rows, anchor="nw")
        rows.bind("<Configure>", lambda e: view.configure(scrollregion=view.bbox("all")))
        view.bind("<Configure>", lambda e: view.itemconfig(window, width=e.width))

        def wheel(event):
            if rows.winfo_reqheight() > view.winfo_height():
                view.yview_scroll(-1 if event.delta > 0 else 1, "units")

        box.bind("<Enter>", lambda e: view.bind_all("<MouseWheel>", wheel))
        box.bind("<Leave>", lambda e: view.unbind_all("<MouseWheel>"))
        self.picker_rows = rows
        self.load_picker()

    def close_picker(self):
        box, self.picker = self.picker, None
        if box is not None:
            try:
                self.root.unbind_all("<MouseWheel>")
            except Exception:
                pass
            box.destroy()

    def _picker_message(self, text, color=MUTED):
        for child in list(self.picker_rows.winfo_children()):
            child.destroy()
        tk.Label(self.picker_rows, text=text, bg=PANEL, fg=color, font=(UI_FONT, 10),
                 wraplength=BOX_W - 40, justify="center").pack(fill="x", pady=40)

    def load_picker(self):
        box = self.picker
        if box is None:
            return
        self._picker_message("بجيب الحسابات ...")

        def work():
            try:
                rows, error = self.engine.client().list_accounts(), ""
            except Exception as exc:
                config.write_error("ui/picker", exc)
                rows, error = [], str(exc)
            self.events.put(("call", lambda: self.fill_picker(box, rows, error)))

        threading.Thread(target=work, daemon=True).start()

    def fill_picker(self, box, rows, error=""):
        """صف لكل حساب: اليوزر، وجنبه «افتح» أو اسم الجهاز اللي فاتحه."""
        if box is not self.picker:
            return                                # القائمة اتقفلت أو اتفتحت من جديد
        if error:
            self._picker_message(error, ERR)
            return
        if not rows:
            self._picker_message("مفيش حسابات متسجلة - ضيفها من الإعدادات")
            return
        for child in list(self.picker_rows.winfo_children()):
            child.destroy()
        mine = config.station_name()
        for row in rows:
            line = tk.Frame(self.picker_rows, bg=GHOST)
            line.pack(fill="x", pady=3, padx=(0, 6))
            station = row.get("station") or ""
            busy = row.get("status") == "in_use" and station != mine
            if busy:
                tk.Label(line, text=station or "مفتوح", bg=FIELD, fg=MUTED, width=10,
                         font=(UI_FONT, 10, "bold")).pack(side="left", padx=8, pady=8, ipady=4)
            else:
                UiButton(line, "افتح", lambda i=row.get("id"): self.pick_account(i),
                         kind="primary", size=9).pack(side="left", padx=8, pady=8)
            tk.Label(line, text=row.get("email", ""), bg=GHOST, fg=MUTED if busy else TEXT,
                     font=(UI_FONT, 11, "bold"), anchor="e").pack(
                         side="right", fill="x", expand=True, padx=14)

    def pick_account(self, account_id):
        if self.adb_preparing or self.account or self.busy:
            return
        enabled, hint = self.account_gate()
        self.close_picker()
        if not enabled:                           # الحالة اتغيرت والقائمة مفتوحة
            self.apply_gate(enabled, hint)
            return
        self.start_open_account(account_id)

    # ---------------------------------------------------------------- البابل
    def show_progress(self, state, text):
        """state: wait / ok / error. في الخطأ بنزود آخر سطر خطأ من السجل."""
        if state == "wait":
            self._last_error = ""
        elif state == "error" and self._last_error and self._last_error not in text:
            text = "%s\n%s" % (text, self._last_error[:160])
        try:
            self.toast.show(state, text)
        except Exception as exc:
            config.write_error("ui/toast", exc)

    def open_error_details(self):
        self.show_above_game()
        if not self.log_visible:
            self.toggle_log()

    def start_open_account(self, account_id=None):
        """بعد ما اختار الحساب: يقلب على اللعبة ويجهّز adb وينادي المحرك."""
        try:
            self.log("ماشي، ببدأ تسجيل الدخول")
            self.adb_preparing = True
            self.refresh_account_gate()
            self.bring_game_forward()
            self.show_progress("wait", "استنى الحساب بيتفتح ...")
            threading.Thread(target=self._prepare_adb_then_open, args=(account_id,),
                             daemon=True).start()
        except Exception as exc:
            self.adb_preparing = False
            config.write_error("ui/open-account-start", exc)
            try:
                self.log("مشكلة في بدء تسجيل الدخول: %s" % exc, "err")
            except Exception:
                pass

    def _prepare_adb_then_open(self, account_id=None):
        """بيجهّز adb (GameLoop الأول + سيرفر نضيف + بورتات) وبعدين ينادي المحرك."""
        ok = False
        try:
            ok = adb_boot.prepare(self.engine.settings, self.log_threadsafe)
        except Exception as exc:
            config.write_error("ui/adb-boot", exc)
            self.log_threadsafe("مشكلة في تجهيز adb: %s" % exc, "err")
        finally:
            self.adb_preparing = False
            self._emu_cache = None          # adb اتظبط - نقرا المقاس من جديد
            try:
                enabled, hint = self.account_gate()
            except Exception:
                enabled, hint = False, ""
            self.events.put(("gate", enabled, hint))
        if not ok:
            self.status_threadsafe("adb مش شايف المحاكي - التفاصيل في السجل")
            self.events.put(("progress", "error",
                             "الحساب ما اتفتحش: adb مش شايف المحاكي - دوس هنا للتفاصيل"))
            return
        self.engine.open_account(account_id)

    def on_close_account(self):
        self.engine.close_account()

    def on_restore(self):
        self.engine.restore_screen()

    def on_close(self):
        """قبل ما يقفل: يرجّع الحساب والشاشة، من غير ما النافذة تعلّق."""
        self.root.withdraw()
        threading.Thread(target=self._shutdown, daemon=True).start()

    def _shutdown(self):
        try:
            self.stop_hotkey()
        except Exception:
            pass
        try:
            self.engine.shutdown()
        finally:
            self.unload_fonts()
            self.events.put(("call", self.root.destroy))

    # ================================================================ السجل
    def log(self, text, kind="info"):
        prefix = {"ok": "[تمام] ", "err": "[خطأ] "}.get(kind, "")
        if self.debug:
            print(prefix + text, flush=True)
        if kind == "err":
            self._last_error = text
        self.log_box.config(state="normal")
        self.log_box.insert("end", prefix + text + "\n",
                            kind if kind in ("ok", "err") else "info")
        self.log_box.see("end")
        self.log_box.config(state="disabled")

    def log_threadsafe(self, text, kind="info"):
        self.events.put(("log", text, kind))

    def state_threadsafe(self, account, busy):
        self.events.put(("state", account, busy))

    def progress_threadsafe(self, state, text):
        self.events.put(("progress", state, text))

    def status_threadsafe(self, text):
        """سطر نتيجة قصير جنب النتيجة (من thread)."""
        self.events.put(("status", text))

    def confirm_threadsafe(self, seconds):
        """سؤال «الدقة اشتغلت؟» من thread: بيتعرض في الواجهة والـ thread بيستنى."""
        done = threading.Event()
        answer = {"value": False}
        self.events.put(("confirm", seconds, done, answer))
        done.wait(seconds + 10)
        return answer["value"]

    # ================================================================ حارس الواجهة
    def start_watchdog(self):
        """thread بيتأكد إن الـ pump عمال يدق - لو وقف، بيسجل سطر في errors.txt والسجل."""
        def loop():
            while not self._watchdog_stop.is_set():
                time.sleep(1.0)
                try:
                    self._watchdog_check()
                except Exception:
                    pass

        try:
            threading.Thread(target=loop, daemon=True).start()
        except Exception as exc:
            config.write_error("ui/watchdog-start", exc)

    def _watchdog_check(self):
        """بترجع True لو الواجهة واقفة (وبتسجل مرة واحدة للسكة الواحدة)."""
        gap = time.time() - self._heartbeat
        busy = bool(self.busy or self.adb_preparing)
        if gap > WATCHDOG_STALL_S and busy:
            if not self._watchdog_warned:
                self._watchdog_warned = True
                config.write_error("ui/watchdog", "الواجهة واقفة من %.1f ثانية" % gap)
                self.events.put(("log", "الواجهة واقفة - فيه حاجة عمالة تمنعها", "err"))
            return True
        self._watchdog_warned = False
        return False

    def show_confirm(self, seconds, done, answer):
        """نافذة صغيرة بعدّاد: لو مردش في الوقت، الدقة بترجع لوحدها."""
        win = tk.Toplevel(self.root)
        win.title("تأكيد الدقة")
        win.configure(bg=BORDER)
        try:
            win.overrideredirect(True)
            win.attributes("-topmost", True)
        except Exception:
            pass
        center_on(win, 420, 190, self.root)

        frame = tk.Frame(win, bg=PANEL)
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        text = "الدقة دي اشتغلت؟ هترجع لوحدها بعد %d ثانية"
        label = tk.Label(frame, justify="right", wraplength=370, text=text % seconds,
                         bg=PANEL, fg=TEXT, font=(UI_FONT, 10))
        label.pack(fill="both", expand=True, padx=18, pady=(20, 6))

        state = {"left": int(seconds)}

        def finish(value):
            if done.is_set():
                return
            answer["value"] = bool(value)
            done.set()
            try:
                win.destroy()
            except Exception:
                pass

        row = tk.Frame(frame, bg=PANEL)
        row.pack(fill="x", padx=18, pady=(0, 16))
        UiButton(row, "اشتغلت، سيبها", lambda: finish(True), kind="primary", size=9
                 ).pack(side="right")
        UiButton(row, "رجّع القديمة", lambda: finish(False), kind="secondary", size=9
                 ).pack(side="right", padx=8)

        def tick():
            state["left"] -= 1
            if state["left"] <= 0:
                finish(False)
                return
            label.config(text=text % state["left"])
            win.after(1000, tick)

        win.after(1000, tick)
        round_corners(win, 12)
        try:
            win.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        except Exception:
            pass

    def ask_threadsafe(self, title, body):
        """سؤال من thread: بيتنفذ في الواجهة والـ thread بيستنى الرد."""
        done = threading.Event()
        answer = {"value": False}
        self.events.put(("ask", title, body, done, answer))
        done.wait()
        return answer["value"]

    def pump(self):
        """بيقرا الأحداث اللي جاية من الـ threads وينفذها في الواجهة."""
        self._heartbeat = time.time()          # دقة الحارس: الواجهة عايشة
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == "progress":
                self.show_progress(event[1], event[2])
                continue
            if kind == "log":
                self.log(event[1], event[2])
            elif kind == "state":
                self.on_state(event[1], event[2])
            elif kind == "status":
                self.status_label.config(text=event[1], fg=TEXT)
            elif kind == "gate":
                self.apply_gate(event[1], event[2])
            elif kind == "hotkey":
                self.show_above_game()
            elif kind == "ask":
                _, title, body, done, answer = event
                answer["value"] = messagebox.askyesno(title, body)
                done.set()
            elif kind == "confirm":
                _, seconds, done, answer = event
                self.show_confirm(seconds, done, answer)
            elif kind == "call":
                event[1]()                       # دالة تتنفذ في الواجهة
        self.root.after(100, self.pump)

    def on_state(self, account, busy):
        self.account = account
        self.busy = busy
        if account:
            self.account_label.config(text="الحساب: %s" % account.get("email", ""), fg=OK)
        else:
            self.account_label.config(text="مفيش حساب مفتوح", fg=MUTED)
        self.close_btn.set_enabled(bool(account) and not busy)
        self.set_busy(busy)

    # ================================================================ الإعدادات
    def open_settings(self):
        if self.settings_win and self.settings_win.winfo_exists():
            self.raise_settings()
            return

        win = tk.Toplevel(self.root)
        self.settings_win = win
        win.title("الإعدادات")
        win.configure(bg=BORDER)
        try:
            win.overrideredirect(True)
            win.transient(self.root)
            win.attributes("-topmost", True)
        except Exception:
            pass
        self.bind_owner(win)                  # مملوكة للرئيسية على ويندوز
        center_on(win, 640, 620, self.root)

        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=1, pady=1)

        # شريط علوي للسحب + إغلاق
        bar = tk.Frame(frame, bg=PANEL, height=44)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        settings_title = tk.Label(bar, text="الإعدادات", bg=PANEL, fg=TEXT,
                                  font=(UI_FONT, 11, "bold"))
        settings_title.pack(side="right", padx=16)
        IconButton(bar, "close", self.close_settings, danger=True).pack(side="left", padx=(8, 0))
        for widget in (bar, settings_title):
            widget.bind("<ButtonPress-1>", lambda e: self._drag_start(e, win))
            widget.bind("<B1-Motion>", lambda e: self._drag_move(e, win))

        outer = tk.Frame(frame, bg=BG)
        outer.pack(fill="both", expand=True, padx=16, pady=(4, 16))

        # ---------------- مسار اللعبة
        path_card = Card(outer, "GAME")
        path_card.pack(fill="x", pady=(0, 10))
        self.game_var = tk.StringVar(value=self.engine.settings.get("game_path", ""))
        dark_entry(path_card.body, self.game_var, width=10, size=9, justify="right"
                   ).pack(side="right", fill="x", expand=True, ipady=5)
        UiButton(path_card.body, "تصفح", self.browse_game, kind="secondary", size=9
                 ).pack(side="right", padx=(8, 0))
        self.clean_var = tk.BooleanVar(
            value=bool(self.engine.settings.get("clean_before_launch", True)))
        self.clean_check = tk.Checkbutton(
            path_card.body, text="قبل تشغيل المحاكي: اقفل العمليات القديمة ونضّف التمب",
            variable=self.clean_var, bg=PANEL, fg=TEXT, activebackground=PANEL,
            activeforeground=TEXT, selectcolor=FIELD, font=(UI_FONT, 9),
            highlightthickness=0, bd=0, anchor="e", justify="right", wraplength=560)
        self.clean_check.pack(fill="x", pady=(8, 0))

        shot_row = tk.Frame(path_card.body, bg=PANEL)
        shot_row.pack(fill="x", pady=(6, 0))
        UiButton(shot_row, "صورة الشاشة", self.save_screen_shot, kind="ghost", size=9
                 ).pack(side="right")
        tk.Label(shot_row, text="بتتحفظ في settings\\screen.png", bg=PANEL, fg=MUTED,
                 font=(UI_FONT, 8)).pack(side="right", padx=8)

        # ---------------- المنظور الأساسي
        base_card = Card(outer, "BASE PERSPECTIVE - دقة الشاشة الطبيعية")
        base_card.pack(fill="x", pady=(0, 10))
        self.base_w = tk.StringVar(value=str(self.engine.settings.get("base_width", 0)))
        self.base_h = tk.StringVar(value=str(self.engine.settings.get("base_height", 0)))
        self.base_hz = tk.StringVar(value=str(self.engine.settings.get("base_hz", 0)))
        row = tk.Frame(base_card.body, bg=PANEL)
        row.pack(fill="x")
        for index, (caption, var) in enumerate((("WIDTH", self.base_w),
                                                ("HEIGHT", self.base_h),
                                                ("HZ", self.base_hz))):
            block, _entry = field_block(row, caption, var, width=4)
            block.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 10, 0))
            row.grid_columnconfigure(index, weight=1)
        UiButton(base_card.body, "اقرأ من الشاشة", self.read_current_mode, kind="secondary",
                 size=9).pack(anchor="e", pady=(10, 0))

        UiButton(outer, "حفظ", self.save_settings, kind="primary", size=10
                 ).pack(fill="x", pady=(0, 12), ipady=4)

        # ---------------- الحسابات ورا المفتاح
        acc_card = Card(outer, "ACCOUNTS")
        acc_card.pack(fill="both", expand=True)
        key_row = tk.Frame(acc_card.body, bg=PANEL)
        key_row.pack(fill="x")
        self.key_var = tk.StringVar()
        self.key_entry = dark_entry(key_row, self.key_var, width=14, size=9, justify="right")
        try:
            self.key_entry.config(show="*")
        except Exception:
            pass
        self.key_entry.pack(side="right", fill="x", expand=True, ipady=5)
        UiButton(key_row, "فتح", self.unlock_accounts, kind="secondary", size=9
                 ).pack(side="right", padx=(8, 0))
        tk.Label(key_row, text="المفتاح", bg=PANEL, fg=MUTED, font=(UI_FONT, 9)
                 ).pack(side="right", padx=(0, 8))

        self.accounts_frame = tk.Frame(acc_card.body, bg=PANEL)   # بيتعرض بعد المفتاح
        self.build_accounts_section(self.accounts_frame)

        # الارتفاع على قد المحتوى: لو الخط أطول (Cairo) النافذة بتكبر لوحدها
        try:
            win.update_idletasks()
            wanted = max(620, win.winfo_reqheight())
            limit = max(480, win.winfo_screenheight() - 80)
            center_on(win, 640, min(wanted, limit), self.root)
        except Exception:
            pass
        round_corners(win, 16)
        try:
            win.bind("<Escape>", lambda e: self.close_settings())
            win.bind("<FocusIn>", self._settings_focus)
        except Exception:
            pass
        # بعد ما اتزرعت: ترفع نفسها فوق الرئيسية، وتقفل التركيز عليها (زي نافذة منبثقة)
        self.raise_settings()
        try:
            win.grab_set()
        except Exception:
            pass
        try:
            win.after(120, self._settle_settings)
        except Exception:
            pass

    def bind_owner(self, win):
        """على ويندوز: نافذة الإعدادات مملوكة للرئيسية، فتفضل فوقها في ترتيب النوافذ."""
        if sys.platform != "win32":
            return
        try:
            user32 = ctypes.windll.user32
            child = user32.GetParent(win.winfo_id()) or win.winfo_id()
            owner = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            setter = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
            setter(child, -8, owner)          # GWLP_HWNDPARENT
        except Exception:
            pass

    def raise_settings(self, focus=True):
        """ترفع نافذة الإعدادات فوق الرئيسية (Tk + ويندوز).

        -topmost لوحدها مش كفاية على ويندوز لو اتظبطت قبل ما النافذة تتزرع،
        فبنعيدها هنا بعد الزرع، ومعاها SetWindowPos(HWND_TOPMOST).
        """
        win = self.settings_win
        if not win:
            return
        try:
            if not win.winfo_exists():
                return
        except Exception:
            return
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        try:
            win.lift()
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                user32 = ctypes.windll.user32
                hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
                HWND_TOPMOST = -1
                SWP_NOSIZE, SWP_NOMOVE, SWP_SHOWWINDOW = 0x1, 0x2, 0x40
                user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                    SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW)
            except Exception:
                pass
        if focus:
            try:
                win.focus_force()
            except Exception:
                pass

    def _settle_settings(self):
        """بعد ما النافذة تستقر على الشاشة: رفع + قفل التركيز عليها."""
        self.raise_settings(focus=False)
        try:
            if self.settings_win:
                self.settings_win.grab_set()
        except Exception:
            pass

    def _settings_focus(self, _event=None):
        """لو النافذة رجعت لها الأولوية، ترجع ترفع نفسها (من غير ما تاخد التركيز تاني)."""
        self.raise_settings(focus=False)

    def close_settings(self):
        """قفل الإعدادات: نفك الـ grab ونشيل topmost، والرئيسية ترجع عادي."""
        win, self.settings_win = self.settings_win, None
        if not win:
            return
        try:
            win.grab_release()
        except Exception:
            pass
        try:
            win.attributes("-topmost", False)
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass

    def browse_game(self):
        path = filedialog.askopenfilename(title="اختار PUBGMobile.exe",
                                          filetypes=[("Executable", "*.exe"), ("الكل", "*.*")])
        if path:
            self.game_var.set(path)

    def read_current_mode(self):
        mode = pubg_res.current_mode()
        if not mode:
            messagebox.showwarning("مش متاح", "مقدرتش أقرا دقة الشاشة.", parent=self.settings_win)
            return
        self.base_w.set(str(mode[0]))
        self.base_h.set(str(mode[1]))
        self.base_hz.set(str(mode[2]))

    def save_settings(self):
        s = self.engine.settings
        s["game_path"] = self.game_var.get().strip().strip('"')
        for key, var in (("base_width", self.base_w), ("base_height", self.base_h),
                         ("base_hz", self.base_hz)):
            try:
                s[key] = int(var.get() or 0)
            except ValueError:
                s[key] = 0
        try:
            s["clean_before_launch"] = bool(self.clean_var.get())
        except Exception:
            pass
        self.engine.save()
        self.refresh_header()
        self.refresh_account_gate()
        messagebox.showinfo("اتحفظ", "الإعدادات اتحفظت.", parent=self.settings_win)

    # ================================================================ الحسابات
    def unlock_accounts(self):
        if not config.key_ok(self.key_var.get()):
            messagebox.showerror("مفتاح غلط", "المفتاح مش صح. المفتاح في key.txt جنب البرنامج.",
                                 parent=self.settings_win)
            return
        self.accounts_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.refresh_accounts()

    def build_accounts_section(self, frame):
        try:
            style = ttk.Style()
            style.configure("Kunai.Treeview", background=FIELD, fieldbackground=FIELD,
                            foreground=TEXT, rowheight=26, borderwidth=0,
                            font=(UI_FONT, 9))
            style.configure("Kunai.Treeview.Heading", background=PANEL_2, foreground=MUTED,
                            borderwidth=0, font=(UI_FONT, 8, "bold"))
            style.map("Kunai.Treeview", background=[("selected", ACCENT_DIM)],
                      foreground=[("selected", TEXT)])
            tree_style = "Kunai.Treeview"
        except Exception:
            tree_style = "Treeview"

        columns = ("email", "status", "station")
        self.tree = ttk.Treeview(frame, columns=columns, show="headings", height=6,
                                 style=tree_style)
        for column, title, width in (("email", "الإيميل", 200), ("status", "الحالة", 90),
                                     ("station", "المحطة", 90)):
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width, anchor="e")
        self.tree.pack(fill="both", expand=True)

        buttons = tk.Frame(frame, bg=PANEL)
        buttons.pack(fill="x", pady=6)
        UiButton(buttons, "تحديث", self.refresh_accounts, kind="secondary", size=9
                 ).pack(side="right")
        UiButton(buttons, "حذف", self.delete_account, kind="ghost", size=9
                 ).pack(side="right", padx=8)

        add_row = tk.Frame(frame, bg=PANEL)
        add_row.pack(fill="x")
        self.new_email = tk.StringVar()
        self.new_pass = tk.StringVar()
        UiButton(add_row, "إضافة", self.add_account, kind="secondary", size=9
                 ).pack(side="right", padx=(8, 0))
        self.new_pass_entry = dark_entry(add_row, self.new_pass, width=8, size=9,
                                         justify="right")
        try:
            self.new_pass_entry.config(show="*")
        except Exception:
            pass
        self.new_pass_entry.pack(side="right", fill="x", expand=True, ipady=4, padx=(8, 0))
        dark_entry(add_row, self.new_email, width=10, size=9, justify="right"
                   ).pack(side="right", fill="x", expand=True, ipady=4)

        self.accounts_note = tk.Label(frame, text="", bg=PANEL, fg=MUTED, font=(UI_FONT, 8),
                                      anchor="e")
        self.accounts_note.pack(fill="x", pady=(6, 0))

    def refresh_accounts(self):
        """بيقرا الحسابات من القاعدة: فاضي ولا مفتوح على محطة إيه."""
        self.tree.delete(*self.tree.get_children())
        ready, reason = config.keys_ready()
        if not ready:
            self.accounts_note.config(text=reason)
            for row in config.load_accounts():
                self.tree.insert("", "end", values=(row["email"], "غير معروف", ""))
            return
        try:
            rows = self.engine.client().list_accounts()
        except Exception as e:
            self.accounts_note.config(text="مش قادر أقرا من القاعدة: %s" % e)
            for row in config.load_accounts():
                self.tree.insert("", "end", values=(row["email"], "غير معروف", ""))
            return
        self.accounts_note.config(text="%d حساب" % len(rows))
        for row in rows:
            state = "فاضي" if row.get("status") == "available" else "مفتوح"
            self.tree.insert("", "end", iid=str(row.get("id")),
                             values=(row.get("email", ""), state, row.get("station") or ""))

    def selected_account_id(self):
        selection = self.tree.selection()
        return selection[0] if selection else None

    def add_account(self):
        email = self.new_email.get().strip()
        password = self.new_pass.get().strip()
        if not email or not password:
            messagebox.showwarning("ناقص", "اكتب الإيميل والباسورد.", parent=self.settings_win)
            return
        config.upsert_local_account(email, password)      # نسخة محلية دايماً
        ready, reason = config.keys_ready()
        if not ready:
            self.accounts_note.config(text="اتحفظ محلي بس: " + reason)
        else:
            try:
                self.engine.client().add_account(email, password)
                self.accounts_note.config(text="اتضاف في القاعدة ✔")
            except Exception as e:
                self.accounts_note.config(text="اتحفظ محلي، لكن القاعدة رفضت: %s" % e)
        self.new_email.set("")
        self.new_pass.set("")
        self.refresh_accounts()

    def delete_account(self):
        account_id = self.selected_account_id()
        if not account_id:
            messagebox.showwarning("اختار حساب", "اختار حساب من القائمة الأول.",
                                   parent=self.settings_win)
            return
        if not messagebox.askyesno("حذف", "أحذف الحساب ده من القاعدة؟", parent=self.settings_win):
            return
        try:
            self.engine.client().delete_account(int(account_id))
        except Exception as e:
            messagebox.showerror("مش قادر أحذف",
                                 "مقدرتش أحذف الحساب من القاعدة (delete_account).\n%s" % e,
                                 parent=self.settings_win)
        self.refresh_accounts()


def install_crash_handlers(app):
    """أي استثناء أو كراش native بيتكتب في ملف، والبرنامج بيفضل شغال."""
    config.ensure_dirs()
    crash_file = os.path.join(config.settings_dir(), "crash.txt")
    try:
        handle = open(crash_file, "a", buffering=1, encoding="utf-8")
        faulthandler.enable(handle, all_threads=True)   # بيمسك الكراش اللي جوه الدرايفر كمان
    except Exception:
        pass

    def report(exc_type, exc, tb):
        config.write_error("uncaught", exc if exc is not None else exc_type)
        # نفس الـ traceback كامل في crash.txt كمان (مش بس في errors.txt)
        try:
            text = "".join(traceback.format_exception(exc_type, exc, tb))
            with open(crash_file, "a", encoding="utf-8") as handle:
                handle.write("[%s] uncaught\n%s\n"
                             % (time.strftime("%Y-%m-%d %H:%M:%S"), text.rstrip()))
        except Exception:
            pass
        where = "?"
        try:
            frames = traceback.extract_tb(tb) if tb is not None else []
            if frames:
                last = frames[-1]
                where = "%s (%s:%d)" % (last.name, os.path.basename(last.filename or "?"),
                                        last.lineno or 0)
        except Exception:
            pass
        text = " ".join(str(exc).split()) if exc is not None else ""
        name = getattr(exc_type, "__name__", "خطأ")
        try:
            app.log("خطأ غير متوقع: %s: %s - في %s"
                    % (name, text or "(بدون رسالة)", where), "err")
        except Exception:
            pass

    sys.excepthook = report
    if hasattr(threading, "excepthook"):
        threading.excepthook = lambda args: report(args.exc_type, args.exc_value,
                                                   args.exc_traceback)
    app.root.report_callback_exception = report


def main():
    debug = "--debug" in sys.argv
    if sys.platform == "win32":
        try:                                     # وضوح الخطوط على شاشات 4K
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        if debug:
            try:                                 # كونسول نشوف فيه اللوج والكراش
                ctypes.windll.kernel32.AllocConsole()
                sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
                sys.stderr = sys.stdout
            except Exception:
                pass
    config.ensure_dirs()
    fresh_key = not os.path.exists(config.key_path())
    config.read_key()
    font_files = register_private_fonts()      # قبل Tk عشان العائلات تتقري صح
    root = tk.Tk()
    app = App(root, font_files=font_files)
    install_crash_handlers(app)
    for tag, color in (("ok", OK), ("err", ERR), ("info", TEXT)):
        try:
            app.log_box.tag_config(tag, foreground=color)
        except Exception:
            pass
    if fresh_key:
        app.log("اتعمل key.txt بمفتاح %s — غيّره من الملف لو حابب." % config.read_key())
    if pubg_res.is_admin():
        app.log("التشغيل كأدمن: أيوه")
    else:
        app.log("التشغيل كأدمن: لأ — تمديد الصورة (Scaling) محتاج أدمن، "
                "الدقة المخصصة بتتحاول عادي.")
    root.mainloop()


if __name__ == "__main__":
    main()
