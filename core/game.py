# -*- coding: utf-8 -*-
"""
مسار اللعبة وتشغيلها (مش جزء من شغل المنظور).

كشف المسار من ريجستري Tencent والأماكن المعتادة، والتشغيل من نفس المكان.
شغل الشاشة والمنظور كله في core/pubg_res.py (كود أداة نينجا القديمة).
"""

import os
import shutil
import subprocess
import sys
import time

IS_WIN = os.name == "nt"

if IS_WIN:
    import winreg


# ================================================================ مسار اللعبة
DEFAULT_GAME = r"D:\GameLoop\PUBGMobile.exe"
GAME_EXE = "PUBGMobile.exe"
EMULATOR_EXE = "GameLoop.exe"

# مفاتيح Tencent اللي GameLoop بيسجل فيها مكان التثبيت
REG_INSTALL_KEYS = (
    (r"HKCU", r"Software\Tencent\MobileGamePC"),
    (r"HKLM", r"SOFTWARE\Tencent\MobileGamePC"),
    (r"HKLM", r"SOFTWARE\WOW6432Node\Tencent\MobileGamePC"),
)

STANDARD_DIRS = (
    r"C:\Program Files\Tencent\GameLoop",
    r"C:\Program Files (x86)\Tencent\GameLoop",
    r"C:\GameLoop",
    r"D:\GameLoop",
)


def _registry_dirs():
    """أي مسار تثبيت مسجل في الريجستري (قيمة نصية لفولدر أو لملف exe)."""
    dirs = []
    if not IS_WIN:
        return dirs
    roots = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    for hive, path in REG_INSTALL_KEYS:
        try:
            with winreg.OpenKey(roots[hive], path) as key:
                index = 0
                while index < 64:
                    try:
                        _name, value, _kind = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    index += 1
                    if not isinstance(value, str) or not value.strip():
                        continue
                    text = value.strip().strip('"')
                    if os.path.isdir(text):
                        dirs.append(text)
                    elif text.lower().endswith(".exe") and os.path.isfile(text):
                        dirs.append(os.path.dirname(text))
        except OSError:
            continue
    return dirs


def candidate_dirs():
    """الريجستري الأول، وبعدين الأماكن المعتادة على كل درايف."""
    dirs = list(_registry_dirs()) + list(STANDARD_DIRS)
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        dirs.append("%s:\GameLoop" % letter)
        dirs.append("%s:\Program Files\Tencent\GameLoop" % letter)
    return dirs


def detect_game():
    """(المسار, المصدر) — بيدور على PUBGMobile.exe في الريجستري والأماكن المعتادة."""
    for folder in candidate_dirs():
        exe = os.path.join(folder, GAME_EXE)
        if os.path.isfile(exe):
            return exe, folder
    for folder in candidate_dirs():
        if not os.path.isfile(os.path.join(folder, EMULATOR_EXE)):
            continue
        base_depth = folder.rstrip("\\").count(os.sep)
        for root, subdirs, files in os.walk(folder):
            if GAME_EXE in files:
                return os.path.join(root, GAME_EXE), root
            if root.count(os.sep) - base_depth >= 2:
                subdirs[:] = []
    return "", ""


# ---------------------------------------------------------------- المحاكي نفسه
# ده اللي بيشغّل اللعبة فعلاً على أجهزة السايبر (زي ملف الباتش اللي بيستخدموه).
ANDROID_EMULATOR = "AndroidEmulatorEn.exe"
EMULATOR_ARGS = ("-vm", "100")
HIGH_PRIORITY_CLASS = 0x00000080

# ترتيب البحث بالحرف زي ملف الباتش
FIXED_EMULATOR_PATHS = (
    "D:\\Games\\PUBG New\\TxGameAssistant\\ui\\" + ANDROID_EMULATOR,
    "C:\\Program Files\\TxGameAssistant\\ui\\" + ANDROID_EMULATOR,
)
DRIVE_EMULATOR_PATHS = (
    os.path.join("GameLoop", "TxGameAssistant", "ui", ANDROID_EMULATOR),
    os.path.join("GameLoop", "ui", ANDROID_EMULATOR),
    os.path.join("Program Files (x86)", "TxGameAssistant", "ui", ANDROID_EMULATOR),
    os.path.join("TxGameAssistant", "ui", ANDROID_EMULATOR),
)


def drive_roots():
    """جذور الدرايفات الموجودة فعلاً (C:\\ D:\\ ...)."""
    roots = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        root = "%s:\\" % letter
        try:
            if os.path.isdir(root):
                roots.append(root)
        except OSError:
            continue
    return roots


def _deep_search(deadline_seconds=20):
    """آخر حل زي الباتش: بحث في كل درايف. محدود بالوقت عشان البرنامج ما يعلّقش."""
    end = time.time() + deadline_seconds
    for root in drive_roots():
        try:
            for current, _folders, files in os.walk(root):
                if time.time() > end:
                    return "", ""
                for name in files:
                    if name.lower() == ANDROID_EMULATOR.lower():
                        return os.path.join(current, name), "بحث في الدرايف %s" % root[:2]
        except OSError:
            continue
    return "", ""


def find_emulator(fast_only=True):
    """(المسار, قاعدة الاختيار) لمشغّل المحاكي، بترتيب ملف الباتش بالحرف."""
    for path in FIXED_EMULATOR_PATHS:
        if os.path.isfile(path):
            return path, "مسار ثابت: %s" % path
    for root in drive_roots():
        for relative in DRIVE_EMULATOR_PATHS:
            path = os.path.join(root, relative)
            if os.path.isfile(path):
                return path, "قاعدة الدرايف %s: %s" % (root[:2], relative)
    if fast_only or sys.platform != "win32":
        return "", ""
    return _deep_search()


def launcher_candidates(folder):
    """مشغّل GameLoop أو PUBG.bat اللي ممكن يبقوا بدل PUBGMobile.exe."""
    return [
        os.path.join(folder, "TxGameAssistant", "AppMarket", "AppMarket.exe"),
        os.path.join(folder, "TxGameAssistant", "AppMarket.exe"),
        os.path.join(folder, "AppMarket", "AppMarket.exe"),
        os.path.join(folder, "AppMarket.exe"),
        os.path.join(folder, "PUBG.bat"),
    ]


def detect_launcher():
    """(المسار, السبب) لأول مشغّل موجود، لو PUBGMobile.exe مش موجود أصلاً.

    على أجهزة كتير فولدر GameLoop فيه TxGameAssistant و PUBG.bat بس،
    فبنقبل اللي موجود بدل ما نقول المسار غلط.
    """
    for folder in candidate_dirs():
        for path in launcher_candidates(folder):
            if not os.path.isfile(path):
                continue
            if path.lower().endswith(".bat"):
                return path, "مفيش PUBGMobile.exe - لقيت PUBG.bat في %s" % folder
            return path, "مفيش PUBGMobile.exe - لقيت مشغّل GameLoop في %s" % path
    return "", ""


def resolve(settings, deep=False):
    """(المسار, السبب): المحفوظ يدوي، وإلا المحاكي بترتيب الباتش، وإلا الباقي."""
    exe = str(settings.get("game_path") or "").strip().strip('"')
    if exe and os.path.isfile(exe):
        return exe, "من الإعدادات"
    found, rule = find_emulator(fast_only=not deep)
    if found:
        return found, rule
    old_game, _where = detect_game()
    if old_game:
        return old_game, "اتلقى تلقائي (PUBGMobile.exe)"
    launcher, why = detect_launcher()
    if launcher:
        return launcher, why
    return exe or DEFAULT_GAME, "مش موجود"


def find_game(default=None):
    default = default or DEFAULT_GAME
    if os.path.isfile(default):
        return default
    found, _where = detect_game()
    return found or default


def game_path(settings):
    """المسار المحفوظ لو موجود، وإلا اللي اتلقى تلقائي، وإلا مشغّل GameLoop، وإلا الافتراضي."""
    return resolve(settings)[0]


# ---------------------------------------------------------------- قبل التشغيل
# نفس قائمة ملف الباتش بتاع السايبر: العمليات اللي لازم تتقفل قبل تشغيل المحاكي.
KILL_BEFORE_LAUNCH = (
    "AndroidEmulatorEn.exe", "AndroidEmulator.exe", "AndroidEmulatorEx.exe",
    "aow_exe.exe", "AppMarket.exe", "QMEmulatorService.exe",
    "TxGameAssistant.exe", "Tensafe.exe", "syzs_dl_mgr.exe", "adb.exe",
)
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _run_hidden(cmd, timeout=20):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, errors="ignore",
                                timeout=timeout, creationflags=NO_WINDOW)
        return result.returncode == 0, (result.stdout or "") + (result.stderr or "")
    except Exception:
        return False, ""


TENCENT_REG_PATH = r"Software\Tencent\MobileGamePC"
ADB_DISABLE_VALUE = "AdbDisable"


def enable_adb_in_gameloop(log=print):
    """GameLoop بيقفل adb بقيمة AdbDisable=1 في الريجستري.

    بنقراها قبل تشغيل المحاكي (هو بيقراها وقت البوت)، ولو كانت مش صفر بنكتب 0.
    لو المفتاح أو القيمة مش موجودين: مبنعملش حاجة ومبننشئش المفتاح، وبنقولها في السجل.
    """
    if sys.platform != "win32":
        return False
    try:
        import winreg
    except ImportError:
        return False
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, TENCENT_REG_PATH, 0,
                             winreg.KEY_READ | winreg.KEY_SET_VALUE)
    except OSError:
        log("مفيش مفتاح GameLoop في الريجستري - سيبته زي ما هو")
        return False
    try:
        try:
            value, _kind = winreg.QueryValueEx(key, ADB_DISABLE_VALUE)
        except OSError:
            log("AdbDisable مش موجود في ريجستري GameLoop - سيبته زي ما هو")
            return False
        try:
            disabled = int(value) != 0
        except (TypeError, ValueError):
            disabled = bool(value)
        if not disabled:
            return False
        try:
            winreg.SetValueEx(key, ADB_DISABLE_VALUE, 0, winreg.REG_DWORD, 0)
        except OSError:
            log("مقدرتش أفتح adb في ريجستري GameLoop", "err")
            return False
        log("adb كان مقفول في GameLoop - فتحته", "ok")
        return True
    finally:
        try:
            winreg.CloseKey(key)
        except Exception:
            pass


def kill_old_processes(log=print):
    """بيقفل العمليات اللي الباتش بيقفلها. بيرجع اللي كان شغال فعلاً."""
    killed = []
    for name in KILL_BEFORE_LAUNCH:
        ok, _out = _run_hidden(["taskkill", "/F", "/T", "/IM", name])
        if ok:
            killed.append(name)
    if killed:
        log("قفلت العمليات القديمة: %s" % ", ".join(killed))
    else:
        log("مفيش عمليات قديمة شغالة")
    return killed


def kill_adb_server(log=print):
    """سيرفر adb قديم ممكن يكون ماسك 5037 ومش شايف المحاكي."""
    try:
        from . import adb as adb_module
        binary = adb_module.adb_path()
        if binary and os.path.isfile(binary):
            adb_module.run([binary, "kill-server"], timeout=15)
            log("قفلت سيرفر adb القديم")
    except Exception:
        pass


def clear_temp(log=print):
    """تفريغ %temp% و C:\Windows\Temp زي الباتش.

    لو البرنامج نفسه مبني بـ PyInstaller (frozen)، بنسيب %temp% بالكامل:
    الـ exe بيفك نفسه في %temp%\_MEIxxxx، ومسح الفولدر ده وقت التشغيل بيكسر
    البرنامج (FileNotFoundError على base_library.zip أول استيراد متأخر).
    ولو حد شغّل PUBG.bat بتاع السايبر والبرنامج مفتوح، هو اللي بيمسحه من بره.
    """
    frozen = bool(getattr(sys, "frozen", False))
    folders = []
    if frozen:
        log("مش بنضف التمب عشان البرنامج نفسه شغال منها")
    else:
        folders.append(os.environ.get("TEMP") or os.environ.get("TMP"))
    folders.append(r"C:\Windows\Temp")
    removed = 0
    for folder in folders:
        if not folder or not os.path.isdir(folder):
            continue
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name.upper().startswith("_MEI"):
                continue                      # فولدر فك ضغط برنامج PyInstaller شغال
            path = os.path.join(folder, name)
            try:
                if os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    os.remove(path)
                removed += 1
            except OSError:
                continue
    log("نضفت التمب (تمسح %d عنصر)" % removed)
    return removed


def prelaunch(log=print, wait=1.0):
    """ترتيب الباتش قبل تشغيل المحاكي: قفل العمليات، سيرفر adb، استنى، نضّف التمب."""
    killed = kill_old_processes(log)
    kill_adb_server(log)
    try:
        time.sleep(wait)
    except Exception:
        pass
    clear_temp(log)
    return killed


def launch_game(exe, args=None, clean=False, log=print):
    """بيشغّل اللعبة. المحاكي بياخد -vm 100 وبأولوية عالية زي ملف الباتش."""
    note = ""
    if not exe or not os.path.isfile(exe):
        found, rule = find_emulator(fast_only=False)      # آخر حل: بحث في الدرايفات
        if not found:
            return False, "مسار اللعبة مش موجود: %s" % (exe or "(فاضي)")
        exe, note = found, " (اتلقى بالبحث: %s)" % rule
    name = os.path.basename(exe)
    folder = os.path.dirname(exe)
    try:
        if exe.lower().endswith((".bat", ".cmd")):
            subprocess.Popen(["cmd", "/c", exe], cwd=folder)
            return True, "بشغّل %s%s" % (name, note)
        if name.lower() == ANDROID_EMULATOR.lower():
            enable_adb_in_gameloop(log)      # قبل أي قفل وتشغيل: المحاكي بيقراها وقت البوت
            if clean:
                prelaunch(log)
            command = [exe] + list(args or EMULATOR_ARGS)
            flags = HIGH_PRIORITY_CLASS if sys.platform == "win32" else 0
            process = subprocess.Popen(command, cwd=folder, creationflags=flags)
            return True, ("بشغّل المحاكي بأولوية عالية: %s %s (pid %s)%s"
                          % (name, " ".join(command[1:]), process.pid, note))
        subprocess.Popen([exe], cwd=folder)
        if name.lower() == "appmarket.exe":
            return True, "بشغّل مشغّل GameLoop (%s) - دوس PLAY جوه%s" % (name, note)
        return True, "اللعبة بتفتح%s" % note
    except OSError as e:
        return False, "ما قدرتش أشغل اللعبة: %s" % e
