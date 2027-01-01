# -*- coding: utf-8 -*-
"""
تهيئة اتصال adb بالمحاكي قبل «فتح حساب».

adb.py نفسه ما اتغيرش. الملف ده بيعمل الخطوات اللي قبله:
1. adb بتاع GameLoop الأول لو موجود (اختلاف نسخ adb هو أشهر سبب لقائمة أجهزة فاضية).
2. بنسأل adb devices مرة، ولو مفيش جهاز بنستنى: كل 3 ثواني سؤال + connect على
   5555 و 5554، لحد 120 ثانية. المحاكي هو اللي بيفتح سيرفر adb بتاعه، فمبنعملش
   سيرفر منافس ومبنلمسش السيرفر بتاعه.
3. بنقبل الجهاز بس لما adb devices يقول حالته device.
4. السجل سطر كل 15 ثانية فيه آخر محاولة connect ونتيجة adb devices.
"""

import os
import time

from . import adb, game

# نفس قائمة السويتشر القديم اللي بيشتغل على المحطات
ADB_PORTS = (5555, 5554, 5556, 5557, 5558, 5565, 5575, 7555, 62001)
WAIT_SECONDS = 120
QUIET = lambda *_a, **_k: None


# ---------------------------------------------------------------- adb بتاع GameLoop
def _walk_for_adb(root, max_depth=3):
    """بيلاقي adb.exe تحت فولدر بعدد مستويات محدود."""
    try:
        base_depth = root.rstrip("\\").count(os.sep)
        for current, folders, files in os.walk(root):
            if current.count(os.sep) - base_depth > max_depth:
                folders[:] = []
                continue
            for name in files:
                if name.lower() == "adb.exe":
                    return os.path.join(current, name)
    except OSError:
        pass
    return ""


def find_gameloop_adb(settings):
    """adb.exe اللي جوه تثبيت GameLoop (TxGameAssistant غالباً)، أو نص فاضي."""
    roots = []
    try:
        exe = game.game_path(settings)
    except Exception:
        exe = ""
    if exe:
        folder = os.path.dirname(exe)
        roots.append(folder)
        roots.append(os.path.dirname(folder))
    try:
        roots.extend(game.candidate_dirs())
    except Exception:
        pass
    seen = set()
    for root in roots:
        if not root or root in seen:
            continue
        seen.add(root)
        if not os.path.isdir(root):
            continue
        found = _walk_for_adb(root)
        if found:
            return found
    return ""


def current_binary(settings, log=print):
    """adb اللي البرنامج ثبته عند البدء لو موجود، وإلا بنختار من الأول.

    التثبيت ده اللي بيمنع إن نداء يشتغل بـ tools\\adb.exe ونداء تاني بـ adb بتاع
    GameLoop: النسختين بيقفلوا سيرفر بعض ("adb server is out of date. killing").
    """
    pinned = adb.pinned_path()
    if pinned and os.path.isfile(pinned):
        return pinned, "adb المثبّت في البرنامج"
    return choose_adb(settings, log)


def choose_adb(settings, log=print):
    """(المسار, مصدره) - adb بتاع GameLoop الأول، وإلا adb بتاع البرنامج."""
    game_adb = find_gameloop_adb(settings)
    if game_adb:
        return game_adb, "adb بتاع GameLoop"
    ours = adb.adb_path()
    if ours and os.path.isfile(ours):
        return ours, "adb بتاع البرنامج"
    return "", ""


# ---------------------------------------------------------------- المحاكي والبورتات
def _devices(binary):
    return adb.run([binary, "devices"], timeout=20)


def has_device(out):
    """True لو فيه سطر جهاز بحالة device في خرج adb devices."""
    for line in (out or "").splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            return True
    return False


# ---------------------------------------------------------------- التسلسل
def _connect(binary, port, log):
    ok, out = adb.run([binary, "connect", "127.0.0.1:%d" % port], timeout=10)
    text = " ".join((out or "").split()) or "(بدون خرج)"
    ok, devices = _devices(binary)
    found = has_device(devices)
    log("adb connect %d: %s%s" % (port, text, " - ظهر الجهاز" if found else ""),
        "ok" if found else "info")
    return found


def _raw(devices):
    return " | ".join(line.strip() for line in (devices or "").splitlines() if line.strip())


def device_serial(devices):
    """أول جهاز حالته device، و emulator-5554 لو موجود (زي السويتشر القديم)."""
    serials = []
    for line in (devices or "").splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            serials.append(parts[0])
    if not serials:
        return ""
    return "emulator-5554" if "emulator-5554" in serials else serials[0]


def _connect(binary, port):
    """محاولة connect واحدة. الهدف بيتكتب مرة واحدة: host:port."""
    target = "127.0.0.1:%d" % int(port)
    ok, out = adb.run([binary, "connect", target], timeout=10)
    return target, " ".join((out or "").split())


def _answered(reply):
    """البورت رد؟ (connect نجح) - مش بنعتبره جهاز، ده بس مؤشر في السطر."""
    text = (reply or "").lower()
    if not text or "cannot" in text or "unable" in text or "failed" in text:
        return False
    return "connected" in text or "already" in text


def wait_for_device(binary, log, seconds=WAIT_SECONDS):
    """لفات على بورتات adb المعتادة لحد ما جهاز يظهر، بميزانية 120 ثانية.

    كل لفة: connect لكل بورت بالترتيب، وبعد كل واحد بنقرا adb devices.
    بنقبل الجهاز بس لما حالته device. سطر واحد لكل لفة فيه البورتات اللي ردت.
    """
    start = time.time()
    end = start + seconds
    rounds = 0
    log("بدور على المحاكي على البورتات %s (لحد %d ثانية) ..."
        % (", ".join(str(port) for port in ADB_PORTS), seconds))
    while time.time() < end:
        rounds += 1
        answered = []
        devices = ""
        for port in ADB_PORTS:
            if time.time() > end:
                break
            _target, reply = _connect(binary, port)
            if _answered(reply):
                answered.append(port)
            ok, devices = _devices(binary)
            serial = device_serial(devices)
            if serial:
                log("المحاكي ظهر في adb: %s (بورت %d)" % (serial, port), "ok")
                return True
        log("لفة %d (%ds/%ds): بورتات ردت: %s | adb devices: %s"
            % (rounds, int(time.time() - start), seconds,
               ", ".join(str(port) for port in answered) or "مفيش",
               _raw(devices) or "(فاضي)"))
    log("adb مش شايف المحاكي بعد %d ثانية" % seconds, "err")
    return False


def ensure_connected(settings, log=print):
    """توصيل adb بالمحاكي بهدوء: AdbDisable=0 + start-server + لفة connect واحدة.

    مش بيعمل حاجة من اللي بيعملها prepare: مفيش قتل عمليات ومفيش تنضيف تمب.
    ده اللي بيخلي البوابة تقدر تقرا مقاس المحاكي من غير ما تلمس حاجة.
    """
    binary, _source = current_binary(settings, QUIET)
    if not binary:
        return False
    adb.set_adb_path(binary)
    try:
        game.enable_adb_in_gameloop(QUIET)     # المحاكي بيقراها وهو بوت
    except Exception:
        pass
    adb.run([binary, "start-server"], timeout=20, log=QUIET)
    ok, devices = _devices(binary)
    if device_serial(devices):
        return True
    for port in ADB_PORTS:
        _target, reply = _connect(binary, port)
        ok, devices = _devices(binary)
        if device_serial(devices):
            return True
    return False


def prepare(settings, log=print, wait_seconds=WAIT_SECONDS):
    """بيجهّز adb للمحاكي. بيرجع True لو فيه جهاز ظاهر في الآخر."""
    binary, source = current_binary(settings, log)
    if not binary:
        log("مفيش adb.exe - حطه في فولدر tools جانب البرنامج", "err")
        return False
    adb.set_adb_path(binary)
    log("%s: %s" % (source, binary))

    adb.run([binary, "start-server"], timeout=25, log=QUIET)
    ok, devices = _devices(binary)
    log("adb devices: %s" % (_raw(devices) or "(فاضي)"))
    serial = device_serial(devices)
    if serial:
        log("المحاكي ظاهر في adb: %s" % serial, "ok")
        return True
    return wait_for_device(binary, log, wait_seconds)
