# -*- coding: utf-8 -*-
"""
ADB: تسجيل الدخول بالحساب جوه GameLoop (نفس خطوات AccPubg).

الضغطات محسوبة كنسبة من مقاس شاشة المحاكي (0.0 - 1.0)، فالخطوات شغالة على أي دقة.
لو شاشة اتغيرت في تحديث ببجي، عدّل النسب اللي تحت وبس.
"""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

from . import config
from . import taps as taps_module

PUBG_PACKAGE = "com.tencent.ig"       # اسم باقة ببجي موبايل

# ---------------------------------------------------------------- إحداثيات الضغط
TAP_SIGN_IN_GOOGLE = (0.360, 0.771)   # زر Sign in with Google في شاشة الدخول
TAP_EMAIL_FIELD    = (0.500, 0.733)   # خانة الإيميل
TAP_PASSWORD_FIELD = (0.500, 0.733)   # خانة الباسورد (نفس المكان)
TAP_NEXT_BUTTON    = (0.834, 0.980)   # زر Next
TAP_I_AGREE        = (0.824, 0.568)   # زر I agree
TAP_ACCEPT         = (0.919, 0.921)   # زر ACCEPT

SWIPE_START = (0.500, 0.750)          # سحبة لفوق عشان يظهر I agree
SWIPE_END   = (0.500, 0.250)
SWIPE_MS    = 400

PAGE_LOAD_WAIT  = 4                   # ثواني استنى صفحة تحمّل
TYPE_DELAY      = 1.0                 # ثواني بعد ما نلمس الخانة قبل الكتابة
STEP_DELAY      = 2                   # وقفة قصيرة بعد أي خطوة
GAME_SCREEN_TIMEOUT = 90              # أقصى استنى لشاشة اللعبة
STEP_TIMEOUT = 30                     # أقصى استنى لحد ما الشاشة تتغير بعد أي خطوة
POLL_SECONDS = 1                      # كل قد إيه بنبص على الشاشة
KEYBOARD_TIMEOUT = 15                 # أقصى استنى لظهور الكيبورد

ADB_PORTS = (5555, 5554, 5556, 5557, 5558, 5565, 5575, 7555, 62001)

_adb_lock = threading.Lock()
_adb_path = None
device = None                         # بيتلقط أوتوماتيك


# ---------------------------------------------------------------- مسار adb
def set_adb_path(path):
    """للتجربة: نحدد مسار adb بنفسنا."""
    global _adb_path
    _adb_path = path


def adb_path():
    """بيدور على adb.exe جنب البرنامج، وبعدين جوه فولدر tools، وبعدين المدمج في الـ exe."""
    global _adb_path
    if _adb_path:
        return _adb_path
    candidates = [
        os.path.join(config.app_dir(), "tools", "adb.exe"),
        os.path.join(config.app_dir(), "adb.exe"),
        os.path.join(config.bundle_dir(), "tools", "adb.exe"),
        os.path.join(config.bundle_dir(), "adb.exe"),
    ]
    for path in candidates:
        if os.path.exists(path):
            _adb_path = path
            return _adb_path
    _adb_path = candidates[0]
    return _adb_path


# ---------------------------------------------------------------- تشغيل أوامر
def run(cmd, timeout=30, log=print):
    """بيشغل أمر ويرجع (نجح؟, الخرج). مبيرميش استثناء أبداً."""
    try:
        flags = 0x08000000 if sys.platform == "win32" else 0   # من غير نافذة سودة
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           errors="ignore", creationflags=flags)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode == 0, out.strip()
    except FileNotFoundError:
        msg = "adb.exe مش موجود في: %s" % cmd[0]
        config.write_error("adb/run", msg)
        log(msg)
        return False, msg
    except Exception as e:
        config.write_error("adb/run", e)
        return False, str(e)


def _online_devices():
    ok, out = run([adb_path(), "devices"], timeout=20)
    devs = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devs.append(parts[0])
    return devs, out


def ensure_device(log=print):
    """بيلاقي المحاكي لوحده (emulator-5554 أو عن طريق adb connect)."""
    global device
    with _adb_lock:
        if device:
            devs, _ = _online_devices()
            if device in devs:
                return True
            device = None
        run([adb_path(), "start-server"], timeout=20)
        devs, out = _online_devices()
        report = ["adb devices -> %s" % out]
        if not devs:
            for port in ADB_PORTS:
                run([adb_path(), "connect", "127.0.0.1:%d" % port], timeout=8)
                devs, out = _online_devices()
                report.append("adb connect %d -> %s" % (port, out))
                if devs:
                    break
        if not devs:
            config.write_error("adb/detect", " | ".join(report))
            log("ADB مش شايف المحاكي - التفاصيل في settings\\errors.txt")
            return False
        device = "emulator-5554" if "emulator-5554" in devs else devs[0]
        log("لقيت المحاكي: %s" % device)
        return True


def adb(args, timeout=30, log=print):
    """أمر adb واحد على المحاكي."""
    if not ensure_device(log):
        return False, "no device"
    return run([adb_path(), "-s", device] + list(args), timeout=timeout, log=log)


# ---------------------------------------------------------------- الشاشة والكتابة
def screen_size(log=print):
    """مقاس شاشة المحاكي الحقيقي (عرض, طول) أو None."""
    ok, out = adb(["shell", "wm", "size"], log=log)
    matches = re.findall(r"(\d+)\s*x\s*(\d+)", out or "")
    if not ok or not matches:
        config.write_error("adb/wm-size", out)
        return None
    w, h = matches[-1]
    return int(w), int(h)


def emulator_size(log=print, timeout=10):
    """مقاس شاشة المحاكي من غير لفة على كل البورتات: ("ok", (عرض, طول)) أو حالة.

    "no_device" = adb شغال بس مش شايف محاكي، "unknown" = شايفه ومقدرتش أقرا المقاس.
    """
    devs, _out = _online_devices()
    if not devs:
        return "no_device", None
    serial = "emulator-5554" if "emulator-5554" in devs else devs[0]
    ok, out = run([adb_path(), "-s", serial, "shell", "wm", "size"], timeout=timeout)
    matches = re.findall(r"(\d+)\s*x\s*(\d+)", out or "")
    if not ok or not matches:
        config.write_error("adb/wm-size", out)
        return "unknown", None
    w, h = matches[-1]
    return "ok", (int(w), int(h))


def px(frac, size):
    """بيحول نسبة (0..1) لبكسل حقيقي."""
    return int(round(frac[0] * size[0])), int(round(frac[1] * size[1]))


def tap(frac, size, log=print):
    x, y = px(frac, size)
    return adb(["shell", "input", "tap", str(x), str(y)], log=log)


def swipe(start, end, size, duration_ms=SWIPE_MS, log=print):
    x1, y1 = px(start, size)
    x2, y2 = px(end, size)
    return adb(["shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2),
                str(duration_ms)], log=log)


def escape_text(text):
    """بيهرب النص لأمر `adb shell input text` (المسافة بتبقى %s)."""
    out = []
    for ch in text:
        if ch == " ":
            out.append("%s")
        elif ch.isalnum() or ch in "@._-+=:,/":
            out.append(ch)
        else:
            out.append("\\" + ch)
    return "".join(out)


def type_text(text, log=print):
    return adb(["shell", "input", "text", escape_text(text)], log=log)


def launch_pubg(log=print):
    """بيفتح ببجي من غير ما يقفل المحاكي."""
    adb(["shell", "monkey", "-p", PUBG_PACKAGE, "1"], log=log)
    log("ببجي بتفتح")


# ---------------------------------------------------------------- الشاشة
def _run_bytes(cmd, timeout=25):
    """أمر بيرجع بايتس (زي screencap)."""
    try:
        flags = 0x08000000 if sys.platform == "win32" else 0
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)
        return p.returncode == 0, p.stdout or b""
    except Exception:
        return False, b""


def current_focus(log=print):
    """سطر mCurrentFocus من dumpsys window (مين النافذة اللي قدام)."""
    ok, out = adb(["shell", "dumpsys", "window"], log=log)
    for line in (out or "").splitlines():
        if "mCurrentFocus" in line:
            return line.strip()
    return ""


def resumed_activity(log=print):
    """mResumedActivity - طريقة تانية نعرف بيها إن اللعبة قدام."""
    ok, out = adb(["shell", "dumpsys", "activity", "activities"], log=log)
    for line in (out or "").splitlines():
        if "mResumedActivity" in line:
            return line.strip()
    return ""


def game_in_front(log=print):
    """اللعبة قدام؟ (بالبصمة على النافذة الحالية أو النشاط الحالي)."""
    if PUBG_PACKAGE in current_focus(log).lower():
        return True
    return PUBG_PACKAGE in resumed_activity(log).lower()


def wait_game_screen(log=print, timeout=GAME_SCREEN_TIMEOUT, should_stop=lambda: False):
    """بستنى لحد ما اللعبة تبقى هي اللي قدام قبل أي دوسة."""
    log("بستنى شاشة اللعبة ...")
    end = time.time() + timeout
    while time.time() < end:
        if should_stop():
            return False
        if game_in_front(log):
            log("شاشة اللعبة جاهزة: %s" % current_focus(log))
            return True
        time.sleep(2)
    log("الشاشة ما جاهزش في %d ثانية - مش بدوس أي حاجة" % timeout)
    return False


SCREEN_PNG = "/sdcard/_kunai_screen.png"     # ملف الصورة على المحاكي


def screen_file(log=print):
    """مسار ملف صورة محلي في التمب (نفس الملف بيتكتب عليه كل مرة)."""
    return os.path.join(tempfile.gettempdir(), "kunai_screen.png")


def screenshot(path=None, log=print):
    """صورة الشاشة عن طريق ملف: screencap على الجهاز، وبعدها pull لملف محلي.

    المسار ده مضمون على ويندوز - مفيش بايتس بتمشي في pipe (exec-out كان بيقطعها).
    بيرجع (نجح؟, الحجم بالبايت) ويسجل سطر واحد بالحجم أو بسبب الفشل.
    """
    path = path or screen_file()
    if not device and not ensure_device(log):
        log("صورة الشاشة فشلت: adb مش شايف المحاكي")
        return False, 0
    ok, out = run([adb_path(), "-s", device, "shell", "screencap", "-p", SCREEN_PNG],
                  timeout=20)
    if not ok:
        log("صورة الشاشة فشلت: %s" % (out or "screencap رجع خطأ"))
        return False, 0
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
    ok, out = run([adb_path(), "-s", device, "pull", SCREEN_PNG, path], timeout=25)
    size = 0
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    if not ok or size <= 0:
        log("صورة الشاشة فشلت: %s" % (out.strip() or "الملف فاضي (0 بايت)"))
        return False, 0
    log("صورة الشاشة: %d بايت" % size)
    return True, size


def screen_hash(log=print):
    """بصمة الشاشة من الملف المحلي - للمقارنة: الشاشة اتغيرت ولا لأ."""
    path = screen_file()
    ok, _size = screenshot(path, log)
    if not ok:
        return ""
    try:
        with open(path, "rb") as handle:
            return hashlib.md5(handle.read()).hexdigest()
    except OSError as exc:
        config.write_error("adb/screen-hash", exc)
        return ""


def screen_state(log=print):
    """حالتين للشاشة: البصمة + النافذة/النشاط اللي قدام (إشارة مش بتعتمد على الصورة)."""
    return {
        "hash": screen_hash(log),
        "focus": current_focus(lambda *_a, **_k: None),
        "activity": resumed_activity(lambda *_a, **_k: None),
    }


def _changed_signals(before, now):
    """أي إشارة اتغيرت؟ (hash / focus / activity) - بس لو الاتنين معروفين."""
    fired = []
    if before.get("hash") and now.get("hash") and before["hash"] != now["hash"]:
        fired.append("hash")
    if before.get("focus") and now.get("focus") and before["focus"] != now["focus"]:
        fired.append("focus")
    if (before.get("activity") and now.get("activity")
            and before["activity"] != now["activity"]):
        fired.append("activity")
    return "+".join(fired)


def wait_screen_change(before, log=print, timeout=STEP_TIMEOUT, should_stop=lambda: False):
    """بستنى الشاشة تتغير: بالصورة أو بالنافذة/النشاط. بترجع اسم الإشارة أو ""."""
    end = time.time() + timeout
    while time.time() < end:
        if should_stop():
            return ""
        time.sleep(POLL_SECONDS)
        fired = _changed_signals(before, screen_state(log))
        if fired:
            return fired
    return ""


def save_screen(path, log=print):
    """بيحفظ صورة الشاشة في مسار (عن طريق ملف، مش pipe). بيرجع المسار أو نص فاضي."""
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
    except OSError:
        return ""
    ok, _size = screenshot(path, log)
    return path if ok else ""


def keyboard_shown(log=print):
    """الكيبورد ظاهر؟ (بعد ما ندوس على خانة كتابة)."""
    ok, out = adb(["shell", "dumpsys", "input_method"], log=log)
    return "mInputShown=true" in (out or "").replace(" ", "")


def wait_keyboard(log=print, timeout=KEYBOARD_TIMEOUT):
    end = time.time() + timeout
    while time.time() < end:
        if keyboard_shown(log):
            return True
        time.sleep(POLL_SECONDS)
    return False


# ---------------------------------------------------------------- تسجيل الدخول
def _point(taps, name, size):
    """(اسم, بكسل) لنقطة من ملف الدوسات."""
    fraction = taps.get(name)
    if not fraction:
        return None
    return px(fraction, size)


def _tap_step(taps, name, size, log):
    """دوسة واحدة. بترجع (x, y) أو None."""
    point = _point(taps, name, size)
    if not point:
        log("خطوة ناقصة في taps.json: %s" % name)
        return None
    tap(taps[name], size, log)
    return point


def _type_step(taps, field, value, next_name, size, log, label):
    """دوس على خانة، استنى الكيبورد، اكتب، وبعدين Next."""
    point = _tap_step(taps, field, size, log)
    if not point:
        return None, ""
    if not wait_keyboard(log):
        return point, "الكيبورد ما ظهريش"
    type_text(value, log)
    time.sleep(1)
    if keyboard_shown(log):
        adb(["shell", "input", "keyevent", "4"], log=log)   # BACK بيقفل الكيبورد
        time.sleep(1)
    _tap_step(taps, next_name, size, log)
    return point, ""


def sign_in(email, password, log=print, should_stop=lambda: False):
    """بيسجل الدخول خطوة خطوة: كل خطوة بتستنى الشاشة تتغير قبل اللي بعدها.

    بيرجع True لو كل الخطوات عدت، و False لو وقف في النص (وبيحفظ صورة للشاشة).
    """
    size = screen_size(log)
    if not size:
        return False
    log("مقاس شاشة المحاكي %dx%d" % size)
    taps = taps_module.load_taps(log)

    launch_pubg(log)
    if not wait_game_screen(log, should_stop=should_stop):
        return False

    # التلات خطوات بس (بطلب منه): جوجل، الإيميل، الباسورد.
    # agree/accept/swipe لسه موجودين في taps.json لو احتاجهم بعدين، بس مش بيتنفذوا.
    steps = [
        ("tap", "google_button", "Sign in with Google"),
        ("type", "email_field", "next_button"),
        ("type", "password_field", "next_button"),
    ]

    for index, (kind, name, label) in enumerate(steps, start=1):
        if should_stop():
            return False
        before = screen_state(log)
        detail = ""
        point = None
        if kind == "tap":
            point = _tap_step(taps, name, size, log)
            detail = "تاب على %s (%d, %d)" % (name, point[0], point[1]) if point else ""
        elif kind == "type":
            value = email if name == "email_field" else password
            who = ("كتبت الإيميل: %s" % email) if name == "email_field" else "كتبت الباسورد"
            point, note = _type_step(taps, name, value, "next_button", size, log, who)
            if point is None:
                log("خطوة %d: %s مش موجود في taps.json - وقفت هنا" % (index, name))
                return False
            detail = "تاب على %s (%d, %d)، %s" % (name, point[0], point[1], who)
            if note:
                detail += "، %s" % note
        else:
            start_point = _point(taps, "swipe_start", size)
            end_point = _point(taps, "swipe_end", size)
            swipe(taps["swipe_start"], taps["swipe_end"], size, log=log)
            detail = "سحبة من (%d, %d) لـ (%d, %d)" % (start_point + end_point)

        changed = wait_screen_change(before, log, should_stop=should_stop)
        if changed:
            log("خطوة %d: %s - الشاشة اتغيرت (%s)" % (index, detail, changed))
        else:
            log("خطوة %d: %s - الشاشة ما اتغيرتش بعد %d ثانية (البصمة والنافذة زي "
                "ما هما) - وقفت هنا" % (index, detail, STEP_TIMEOUT))
            path = save_screen(os.path.join(config.settings_dir(),
                                            "fail_step_%d.png" % index), log)
            if path:
                log("صورة الفشل: %s" % path)
            return False

    log("خلصت الخطوات التلاتة - الإيميل والباسورد اتكتبوا، والباقي على اللعبة")
    return True


# ---------------------------------------------------------------- المحاكي
def emulator_booted():
    """True لو المحاكي ظاهر في adb وخلّص تشغيل أندرويد."""
    if not ensure_device(lambda *_: None):
        return False
    ok, out = run([adb_path(), "-s", device, "shell", "getprop", "sys.boot_completed"],
                  timeout=15)
    return ok and out.strip() == "1"


def wait_for_emulator(timeout=180, log=print, should_stop=lambda: False):
    """بيستنى المحاكي يجهز. بيرجع True لو جهز في الوقت."""
    end = time.time() + timeout
    while time.time() < end:
        if should_stop():
            return False
        if emulator_booted():
            return True
        time.sleep(3)
    log("المحاكي ما جهزش في الوقت المحدد")
    return False
