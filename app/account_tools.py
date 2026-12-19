# -*- coding: utf-8 -*-
"""
أدوات الحسابات (منقولة من برنامج مبدّل الحسابات):
- Supabase: حجز حساب / نبضة heartbeat / تحرير الحساب  (من غير مكتبة supabase، urllib بس)
- ADB: تسجيل دخول ببجي بالحساب جوه GameLoop بإحداثيات كسرية
"""
import json
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from config import resource, write_error

STATION = socket.gethostname()   # اسم الجهاز اللي بيتسجل في القاعدة

ADB_DEVICE = None                # بيتلقط أوتوماتيك
ADB_PATH = resource("tools", "adb.exe")
AUTO_SWITCH_IN_GAMELOOP = True   # شغّل تسجيل الدخول أوتوماتيك بعد حجز الحساب

PUBG_PACKAGE = "com.tencent.ig"   # PUBG Mobile package name

# --- Tap positions as FRACTIONS of the Android screen (x, y) ---
# (0.0, 0.0) = top-left corner, (1.0, 1.0) = bottom-right corner.
# Measured from the real screenshots, so they work on any resolution:
# the script reads the real size with `adb shell wm size` and multiplies.
TAP_SIGN_IN_GOOGLE = (0.360, 0.771)   # "Sign in with Google" button on the PUBG login screen
TAP_EMAIL_FIELD    = (0.500, 0.733)   # "Email or phone" field in the Google dialog
TAP_PASSWORD_FIELD = (0.500, 0.733)   # password field (same place as the email field)
TAP_NEXT_BUTTON    = (0.834, 0.980)   # "Next" button (bottom right of the dialog)
TAP_I_AGREE        = (0.824, 0.568)   # "I agree" button on the Terms of Service page
TAP_ACCEPT         = (0.919, 0.921)   # "ACCEPT" button on the Google Services page

# One downward swipe (finger moves up) to reveal the "I agree" button
SWIPE_START = (0.500, 0.750)
SWIPE_END   = (0.500, 0.250)
SWIPE_MS    = 400                      # swipe duration in milliseconds

PAGE_LOAD_WAIT = 4      # seconds to wait for a page to load
TYPE_DELAY = 1.0        # seconds to wait after tapping a field, before typing
STEP_DELAY = 2          # short pause after a tap or a typed text
PUBG_START_WAIT = 8     # seconds to wait after launching PUBG before the first tap


def run(cmd, timeout=30, log=print):
    """Run a command, return (ok, output). Never raises."""
    try:
        flags = 0x08000000 if sys.platform == "win32" else 0   # no black console flash
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           creationflags=flags)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode == 0, out.strip()
    except FileNotFoundError:
        msg = f"adb.exe مش موجود في: {cmd[0]} - حطو جنب البرنامج مع AdbWinApi.dll و AdbWinUsbApi.dll"
        write_error("adb/run", msg)
        log(msg)
        return False, msg
    except Exception as e:
        write_error("adb/run", e)
        return False, str(e)


_dev_lock = threading.Lock()
ADB_PORTS = (5555, 5554, 5556, 5557, 5558, 5565, 5575, 7555, 62001)   # common emulator adb ports


def _online_devices():
    """Return the serials that adb reports as 'device' (ready)."""
    ok, out = run([ADB_PATH, "devices"], timeout=20)
    devs = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devs.append(parts[0])
    return devs, out


def ensure_device(log=print):
    """Find the emulator automatically (emulator-5554, or via adb connect on common ports)."""
    global ADB_DEVICE
    with _dev_lock:
        if ADB_DEVICE:
            devs, _ = _online_devices()
            if ADB_DEVICE in devs:
                return True
            ADB_DEVICE = None                      # it went away: look again
        run([ADB_PATH, "start-server"], timeout=20)
        devs, out = _online_devices()
        report = [f"adb devices -> {out}"]
        if not devs:
            for port in ADB_PORTS:
                ok, o = run([ADB_PATH, "connect", f"127.0.0.1:{port}"], timeout=8)
                report.append(f"adb connect {port} -> {o}")
                devs, out = _online_devices()
                if devs:
                    break
        if not devs:
            write_error("adb/detect", " | ".join(report))
            log("ADB مش شايف المحاكي - التفاصيل في switcher_errors.txt")
            return False
        ADB_DEVICE = "emulator-5554" if "emulator-5554" in devs else devs[0]
        log(f"لقيت المحاكي: {ADB_DEVICE}")
        return True


def adb(args, timeout=30, log=print):
    """Run one adb command against the emulator (found automatically)."""
    if not ensure_device(log):
        return False, "no device"
    return run([ADB_PATH, "-s", ADB_DEVICE] + args, timeout=timeout, log=log)


def get_screen_size(log=print):
    """Ask the emulator for its real resolution. Returns (width, height) or None."""
    ok, out = adb(["shell", "wm", "size"], log=log)
    # Output looks like "Physical size: 1280x720" (and maybe an "Override size" line).
    # If there is an override line, that one is the real size, so take the last match.
    matches = re.findall(r"(\d+)\s*x\s*(\d+)", out or "")
    if not ok or not matches:
        write_error("adb/wm-size", out)
        if out != "no device":
            log(f"مقدرتش أعرف مقاس الشاشة: {out}")
        return None
    w, h = matches[-1]
    return int(w), int(h)


def px(frac, size):
    """Turn a fraction pair (fx, fy) into real pixels using the screen size."""
    return int(round(frac[0] * size[0])), int(round(frac[1] * size[1]))


def adb_tap(frac, size, log=print):
    """Tap the screen at a fractional position."""
    x, y = px(frac, size)
    adb(["shell", "input", "tap", str(x), str(y)], log=log)


def adb_swipe(start, end, size, duration_ms=SWIPE_MS, log=print):
    """Swipe between two fractional positions."""
    x1, y1 = px(start, size)
    x2, y2 = px(end, size)
    adb(["shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms)], log=log)


def escape_input_text(s):
    """Escape text for `adb shell input text`.

    The text goes through the Android shell, so shell-special characters need
    a backslash. A space becomes %s (the way `input text` writes a space).
    """
    out = []
    for ch in s:
        if ch == " ":
            out.append("%s")
        elif ch.isalnum() or ch in "@._-+=:,/":
            out.append(ch)
        else:
            out.append("\\" + ch)   # & < > ' " ( ) ; | $ ` * ? ~ # ! % etc.
    return "".join(out)


def adb_type(text, log=print):
    """Type text into the currently focused field."""
    adb(["shell", "input", "text", escape_input_text(text)], log=log)


def launch_pubg(log=print):
    """Launch PUBG Mobile (no taskkill - the emulator stays as it is)."""
    adb(["shell", "monkey", "-p", PUBG_PACKAGE, "1"], log=log)
    log("ببجي بتفتح")


def switch_gameloop_account(email, password, log=print):
    """Sign in to PUBG with the claimed Google account, step by step.

    Best effort: if a step fails we log it and keep going, because screens
    can change between updates. Every boot is clean (CCBoot), so there is
    never an old Google account to remove.
    """
    if not AUTO_SWITCH_IN_GAMELOOP:
        return
    try:
        # Check the emulator is reachable and read its real resolution once
        size = get_screen_size(log)
        if not size:
            return
        log(f"مقاس الشاشة {size[0]}x{size[1]}")

        # 0. Open PUBG and wait for the login screen
        launch_pubg(log)
        time.sleep(PUBG_START_WAIT)

        # 1. Tap "Sign in with Google"
        adb_tap(TAP_SIGN_IN_GOOGLE, size, log)
        time.sleep(PAGE_LOAD_WAIT)            # Google dialog loads slowly

        # 2. Email: tap the field, type, tap Next
        adb_tap(TAP_EMAIL_FIELD, size, log)
        time.sleep(TYPE_DELAY)
        adb_type(email, log)
        time.sleep(STEP_DELAY)
        adb_tap(TAP_NEXT_BUTTON, size, log)
        time.sleep(PAGE_LOAD_WAIT)            # wait for the password page

        # 3. Password: same layout, same positions
        adb_tap(TAP_PASSWORD_FIELD, size, log)
        time.sleep(TYPE_DELAY)
        adb_type(password, log)
        time.sleep(STEP_DELAY)
        adb_tap(TAP_NEXT_BUTTON, size, log)
        time.sleep(PAGE_LOAD_WAIT + 1)        # Terms page takes a bit longer

        # 4. Terms of Service: one swipe down so "I agree" is visible, then tap it
        adb_swipe(SWIPE_START, SWIPE_END, size, log=log)
        time.sleep(STEP_DELAY)
        adb_tap(TAP_I_AGREE, size, log)
        time.sleep(PAGE_LOAD_WAIT)            # Google Services page loads

        # 5. Google Services: tap ACCEPT
        adb_tap(TAP_ACCEPT, size, log)
        time.sleep(STEP_DELAY)

        log("خلصت خطوات تسجيل الدخول. لو شاشة وقفت في النص، ظبّط الإحداثيات فوق في الملف")
    except Exception as e:
        log(f"حصلت مشكلة في الأوتوميشن: {e}")


# ============================================================
# إضافات اللانشر
# ============================================================

def emulator_booted():
    """True لو المحاكي ظاهر في adb وخلّص تشغيل أندرويد."""
    if not ensure_device(lambda *_: None):
        return False
    ok, out = run([ADB_PATH, "-s", ADB_DEVICE, "shell", "getprop", "sys.boot_completed"], timeout=15)
    return ok and out.strip() == "1"


def wait_for_emulator(timeout=150, log=print, should_stop=lambda: False):
    """يستنى المحاكي لحد ما يبقى جاهز. بيرجع True لو جهز في الوقت."""
    end = time.time() + timeout
    while time.time() < end:
        if should_stop():
            return False
        if emulator_booted():
            return True
        time.sleep(3)
    log("المحاكي ما جهزش في الوقت المحدد")
    return False


# ============================================================
# Supabase (REST بدل مكتبة supabase)
# ============================================================

class SupabaseError(Exception):
    pass


class Supabase:
    def __init__(self, url, anon_key, cafe_key):
        self.base = url.strip().rstrip("/")
        self.anon = anon_key.strip()
        self.cafe = cafe_key.strip()

    def _rpc(self, fn, payload, timeout=15):
        if not self.base.startswith("http"):
            raise SupabaseError("رابط Supabase غلط")
        headers = {"apikey": self.anon, "Content-Type": "application/json"}
        if self.anon.startswith("eyJ"):                 # مفاتيح JWT القديمة بس
            headers["Authorization"] = "Bearer " + self.anon
        req = urllib.request.Request(
            "%s/rest/v1/rpc/%s" % (self.base, fn),
            data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace").strip()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                msg = json.loads(body).get("message") or body
            except Exception:
                msg = body or str(e)
            raise SupabaseError(msg)
        except (urllib.error.URLError, socket.timeout, OSError) as e:
            raise SupabaseError("مفيش اتصال بالإنترنت أو الرابط غلط (%s)" % getattr(e, "reason", e))
        return json.loads(raw) if raw else None

    def claim_account(self, station):
        """بيرجع dict الحساب، أو None لو المخزن فاضي."""
        rows = self._rpc("claim_account", {"p_station": station, "p_key": self.cafe}) or []
        if isinstance(rows, dict):
            rows = [rows]
        return rows[0] if rows else None

    def heartbeat(self, account_id, station):
        """False لو الحساب مبقاش بتاع الجهاز ده."""
        return self._rpc("heartbeat", {"p_id": account_id, "p_station": station,
                                       "p_key": self.cafe}) is True

    def release_account(self, account_id, station):
        self._rpc("release_account", {"p_id": account_id, "p_station": station, "p_key": self.cafe})

    def test(self):
        """بيتأكد إن الرابط والمفاتيح شغالين من غير ما يحجز حساب."""
        self._rpc("heartbeat", {"p_id": 0, "p_station": "key-test", "p_key": self.cafe})
        return True
