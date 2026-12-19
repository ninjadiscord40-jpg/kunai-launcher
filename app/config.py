# -*- coding: utf-8 -*-
"""إعدادات اللانشر: بتتخزن في %APPDATA%\\CyberQuzm\\config.json (جنب البرنامج مش جواه)."""
import json
import os
import sys

APP_NAME = "سايبر القزم"
APP_DIR_NAME = "CyberQuzm"

DEFAULT_GAME_EXE = r"D:\GameLoop\PUBGMobile.exe"

# الحجم اللي خطوات تسجيل الدخول مظبوطة عليه (إحداثيات الضغطات في account_tools.py).
# غيّره من الإعدادات لو الحجم اللي جربت عليه مختلف.
DEFAULT_ACCOUNT_SIZE = (1280, 720)

DEFAULTS = {
    "w": 1280,
    "h": 720,
    "hz": 60,
    "exe": "",
    "supabase_url": "",
    "anon_key": "",
    "cafe_key": "",
    "account_w": DEFAULT_ACCOUNT_SIZE[0],
    "account_h": DEFAULT_ACCOUNT_SIZE[1],
    "github_token": "",          # اختياري: للمستودع الخاص بس (Fine-grained token بصلاحية قراءة)
}


def app_dir():
    """فولدر البرنامج (جنب الـ exe أو السكريبت)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


HERE = os.path.dirname(os.path.abspath(__file__))        # فولدر الكود الشغال (اللي اتنزّل من GitHub)
BUNDLED_ASSETS = getattr(sys, "_MEIPASS", HERE)           # الملفات المدمجة جوه الـ exe (زي adb)


def resource(*parts):
    """ملف مساعد (صورة/خط/adb): جنب الـ exe، وبعدين فولدر الكود، وبعدين المدمج جوه الـ exe."""
    for base in (app_dir(), HERE, BUNDLED_ASSETS, os.path.dirname(HERE)):
        p = os.path.join(base, *parts)
        if os.path.exists(p):
            return p
    return os.path.join(HERE, *parts)


CFG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_DIR_NAME)
CFG_FILE = os.path.join(CFG_DIR, "config.json")
ERROR_FILE = os.path.join(CFG_DIR, "errors.txt")
UPDATE_DIR = os.path.join(CFG_DIR, "app")              # الكود الشغال (متنزّل من GitHub)
PENDING_DIR = os.path.join(CFG_DIR, "app_pending")     # تحديث جاهز، bootstrap بيبدّله عند الفتح
PREV_DIR = os.path.join(CFG_DIR, "app_prev")           # النسخة القديمة (للرجوع لو الجديدة بايظة)


def installed_sha():
    """آخر commit متنزّل عندنا من GitHub (فاضي لو شغّال من الملفات المحلية)."""
    try:
        with open(os.path.join(HERE, ".sha"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def mark_started():
    """النسخة المحدَّثة اشتغلت بنجاح: امسح علامة «جديدة» عشان مترجعش للقديمة."""
    try:
        os.remove(os.path.join(HERE, ".fresh"))
    except OSError:
        pass


def load_cfg(path=None):
    cfg = dict(DEFAULTS)
    try:
        with open(path or CFG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update(data)
    except Exception:
        pass
    return cfg


def save_cfg(cfg, path=None):
    try:
        target = path or CFG_FILE
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def keys_ready(cfg):
    return all(str(cfg.get(k, "")).strip() for k in ("supabase_url", "anon_key", "cafe_key"))


def write_error(where, err):
    """بيسجل الأخطاء في errors.txt ومبيرميش استثناء أبداً."""
    import time
    import traceback
    try:
        if isinstance(err, BaseException):
            detail = "".join(traceback.format_exception(type(err), err, err.__traceback__))
        else:
            detail = str(err)
        os.makedirs(CFG_DIR, exist_ok=True)
        with open(ERROR_FILE, "a", encoding="utf-8") as f:
            f.write("[%s] %s: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), where, detail.rstrip()))
    except Exception:
        pass
