# -*- coding: utf-8 -*-
# ============================================================================
# ده كود أداة نينجا القديمة (PUBG Resolution) منقوول حرفياً:
#   pubg_res_tool.pyw من أول سطر لحد آخر سطر في find_game()
# اللي اتشال بس: استيراد tkinter (سطر 16-17) و load_cfg/save_cfg (سطر 353-369)
# وكلاسات الواجهة. الأسماء والأجسام زي ما هي بالحرف.
# ============================================================================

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
