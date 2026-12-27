# -*- coding: utf-8 -*-
"""
أدوات الشاشة واللعبة (منقولة من برنامج PUBG Resolution):
- تغيير دقة ويندوز (وإضافتها في درايفر نيفيديا لو مش موجودة)
- تمديد الصورة على الشاشة كلها (Scaling=3)
- كتابة نفس الدقة في إعدادات GameLoop (VMResWidth / VMResHeight) => المنظور جوه اللعبة
- قفل GameLoop وتشغيله ومراقبته
مفيش أي مكتبات خارجية.
"""
import ctypes
import os
import subprocess
import sys

IS_WIN = os.name == "nt"
if IS_WIN:
    import winreg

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
    "GetDisplayId": 0xAE457190, "GetTiming": 0x175167E9,
    "Try": 0x1F7DB630, "Save": 0x49882876, "Revert": 0xCBBD40F0,
}
NV_FORMAT_UNKNOWN = 0
NV_TIMING_SIZE = 96
NV_CUSTOM_DISPLAY_SIZE = 144


def nv_create_custom_resolution(w, h, hz):
    """ينشئ ويحفظ دقة مخصصة عبر NVAPI باستخدام توقيت يحسبه تعريف NVIDIA نفسه."""
    if not IS_WIN:
        return False, "ميزة إنشاء الدقة المخصصة متاحة على Windows فقط."
    if not (320 <= int(w) <= 7680 and 240 <= int(h) <= 4320 and 30 <= int(hz or 60) <= 360):
        return False, "قيم الدقة أو معدل التحديث خارج النطاق المسموح."

    try:
        dll = ctypes.CDLL("nvapi64.dll" if ctypes.sizeof(ctypes.c_void_p) == 8 else "nvapi.dll")
    except OSError:
        return False, "لم يتم العثور على مكتبة NVIDIA NVAPI. تأكد أن تعريف NVIDIA مثبت ويعمل."

    try:
        qi = dll.nvapi_QueryInterface
        qi.restype = ctypes.c_void_p
        qi.argtypes = [ctypes.c_uint32]
        fn = {key: qi(value) for key, value in NV_IDS.items()}
        missing = [key for key, value in fn.items() if not value]
        if missing:
            return False, "تعريف NVIDIA لا يوفر واجهات NVAPI المطلوبة: " + ", ".join(missing)

        def call(name, argtypes, *args):
            return ctypes.CFUNCTYPE(ctypes.c_int, *argtypes)(fn[name])(*args)

        def error_text(code):
            buf = ctypes.create_string_buffer(64)
            try:
                call("GetErrorMessage", [ctypes.c_int, ctypes.c_void_p], int(code), buf)
                detail = buf.value.decode("ascii", "replace").strip()
            except Exception:
                detail = ""
            return ("NVAPI %d%s" % (code, (": " + detail) if detail else ""))

        rc = call("Initialize", [])
        if rc != 0:
            return False, "تعذر تهيئة NVIDIA NVAPI: " + error_text(rc)

        try:
            class DISPLAY_DEVICEW(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_uint32),
                    ("DeviceName", ctypes.c_wchar * 32),
                    ("DeviceString", ctypes.c_wchar * 128),
                    ("StateFlags", ctypes.c_uint32),
                    ("DeviceID", ctypes.c_wchar * 128),
                    ("DeviceKey", ctypes.c_wchar * 128),
                ]

            active_name = None
            index = 0
            while True:
                device = DISPLAY_DEVICEW()
                device.cb = ctypes.sizeof(DISPLAY_DEVICEW)
                if not ctypes.windll.user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
                    break
                if device.StateFlags & 0x1:
                    active_name = device.DeviceName
                    break
                index += 1

            if not active_name:
                return False, "لم يتم العثور على شاشة نشطة متصلة بتعريف NVIDIA."

            display_id = ctypes.c_uint32(0)
            rc = call("GetDisplayId", [ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint32)],
                      active_name.encode("ascii", "ignore"), ctypes.byref(display_id))
            if rc != 0 or not display_id.value:
                return False, "تعذر تحديد الشاشة داخل تعريف NVIDIA: " + error_text(rc)

            # NV_TIMING_INPUT: version, width, height, refresh-rate, flags, override-type.
            class NV_TIMING_INPUT(ctypes.Structure):
                _fields_ = [
                    ("version", ctypes.c_uint32),
                    ("width", ctypes.c_uint32),
                    ("height", ctypes.c_uint32),
                    ("rr", ctypes.c_float),
                    ("flag", ctypes.c_uint32),
                    ("type", ctypes.c_uint32),
                ]

            # NVIDIA توثق AUTO فقط كخيار مدعوم حاليًا لـ NV_TIMING_OVERRIDE.
            class NV_TIMING_INPUT(ctypes.Structure):
                _fields_ = [
                    ("version", ctypes.c_uint32),
                    ("width", ctypes.c_uint32),
                    ("height", ctypes.c_uint32),
                    ("rr", ctypes.c_float),
                    ("flag", ctypes.c_uint32),
                    ("type", ctypes.c_uint32),
                ]

            timing = ctypes.create_string_buffer(NV_TIMING_SIZE)
            timing_input = NV_TIMING_INPUT()
            timing_input.version = ctypes.sizeof(NV_TIMING_INPUT) | (1 << 16)
            timing_input.width = int(w)
            timing_input.height = int(h)
            timing_input.rr = float(hz or 60)
            timing_input.flag = 0
            timing_input.type = 0  # NV_TIMING_OVERRIDE_AUTO
            rc = call("GetTiming",
                      [ctypes.c_uint32, ctypes.POINTER(NV_TIMING_INPUT), ctypes.c_void_p],
                      display_id.value, ctypes.byref(timing_input), ctypes.byref(timing))
            if rc != 0:
                return False, "تعذر حساب توقيت الدقة بواسطة NVIDIA: " + error_text(rc)

            # NV_CUSTOM_DISPLAY layout: 44-byte header, 96-byte NV_TIMING, final flags.
            custom = ctypes.create_string_buffer(NV_CUSTOM_DISPLAY_SIZE)
            import struct
            struct.pack_into("<IIIII4fff", custom, 0,
                             NV_CUSTOM_DISPLAY_SIZE | (1 << 16),
                             int(w), int(h), 0, NV_FORMAT_UNKNOWN,
                             0.0, 0.0, 1.0, 1.0, 1.0, 1.0)
            ctypes.memmove(ctypes.addressof(custom) + 44, ctypes.addressof(timing), NV_TIMING_SIZE)

            ids = (ctypes.c_uint32 * 1)(display_id.value)
            rc = call("Try", [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p],
                      ids, 1, ctypes.byref(custom))
            if rc != 0:
                return False, "تعريف NVIDIA رفض اختبار الدقة %dx%d @ %dHz: %s" % (
                    w, h, hz or 60, error_text(rc))

            rc = call("Save", [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32],
                      ids, 1, 1, 1)
            if rc != 0:
                call("Revert", [ctypes.c_void_p, ctypes.c_uint32], ids, 1)
                return False, "تم اختبار الدقة لكن تعذر حفظها في تعريف NVIDIA: " + error_text(rc)

            # بعد الحفظ ننهي وضع الاختبار المؤقت؛ الدقة المحفوظة تظل مسجلة.
            revert_rc = call("Revert", [ctypes.c_void_p, ctypes.c_uint32], ids, 1)
            if revert_rc != 0:
                return True, "حُفظت الدقة في تعريف NVIDIA، لكن تعذر إنهاء وضع الاختبار: " + error_text(revert_rc)
            return True, "تم إنشاء وحفظ %dx%d @ %dHz في تعريف NVIDIA." % (w, h, hz or 60)
        finally:
            call("Unload", [])
    except Exception as exc:
        return False, "تعذر إنشاء الدقة عبر NVIDIA NVAPI: %s" % exc


# ----------------------------------------------------------------- registry
def write_gameloop_res(w, h):
    """بتكتب الدقة بس في GameLoop. باقي الإعدادات (DPI/FPS/الجودة) بنسيبها طبيعية."""
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "VMResWidth", 0, winreg.REG_DWORD, w)
        winreg.SetValueEx(k, "VMResHeight", 0, winreg.REG_DWORD, h)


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


# ----------------------------------------------------------------- game path
def find_game(default=r"D:\GameLoop\PUBGMobile.exe"):
    """يدوّر على اللعبة: المسار الافتراضي الأول وبعدين باقي الدرايفات."""
    if os.path.isfile(default):
        return default
    for c in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        p = c + r":\GameLoop\PUBGMobile.exe"
        if os.path.isfile(p):
            return p
    return default
