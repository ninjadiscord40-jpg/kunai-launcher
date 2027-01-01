# -*- coding: utf-8 -*-
"""
إعدادات اللانشر: مكان الملفات + المفاتيح اللي فوق.

كل حاجة جنب الـ exe:
  key.txt                     المفتاح اللي بيفتح صفحة الحسابات
  settings\\settings.json       مسار اللعبة + المنظور الأساسي + العرض والطول والفريمات
  settings\\accounts.json       الحسابات المضافة بإيد (يوزر وباسورد)
  settings\\errors.txt          أي خطأ بيتسجل هنا

المفاتيح اللي تحت بتاعة Supabase، وبتستخدم لحاجة واحدة بس:
نعرف الحساب فاضي ولا مفتوح على محطة إيه. الباقي كله محلي.
"""

import json
import os
import socket
import sys
import time
import traceback

# ================== المفاتيح: بدّلها هنا ==================
SUPABASE_URL = "https://YOUR-PROJECT-REF.supabase.co"          # مثال: https://xxxxxxxx.supabase.co
SUPABASE_ANON_KEY = "YOUR-SUPABASE-ANON-KEY"     # المفتاح العام (anon)
CAFE_KEY = "YOUR-CAFE-KEY"              # نفس كلمة السر اللي في جدول pubg_settings
# ==========================================================

# المفتاح الافتراضي اللي بيتكتب في key.txt أول مرة. غيّره من الملف نفسه.
DEFAULT_KEY = "KUNAI-2026"

DEFAULT_SETTINGS = {
    "game_path": "",        # مسار PUBGMobile.exe
    "base_width": 0,        # المنظور الأساسي (دقة الشاشة الطبيعية)
    "base_height": 0,
    "base_hz": 0,
    "width": 1280,          # الخانات التلاتة
    "height": 720,
    "fps": 60,
    "quality": "HD",        # جودة GameLoop: HD / Smooth / Balanced
    "clean_before_launch": True,   # قبل تشغيل المحاكي: نقفل العمليات القديمة وننضف التمب
    "last_screen": None,    # الدقة الأصلية قبل التغيير (للرجوع)
    "scaling_backup": {},   # إعدادات التمديد الأصلية (للرجوع)
}


# ------------------------------------------------------------------ المسارات
def app_dir():
    """فولدر البرنامج: جنب الـ exe لو مبني، أو فولدر الكود لو شغال من الملفات."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def bundle_dir():
    """الملفات المدمجة جوه الـ exe (زي adb) لو الـ exe onefile."""
    return getattr(sys, "_MEIPASS", app_dir())


def settings_dir():
    return os.path.join(app_dir(), "settings")


def settings_path():
    return os.path.join(settings_dir(), "settings.json")


def accounts_path():
    return os.path.join(settings_dir(), "accounts.json")


def key_path():
    return os.path.join(app_dir(), "key.txt")


def error_path():
    return os.path.join(settings_dir(), "errors.txt")


def ensure_dirs():
    try:
        os.makedirs(settings_dir(), exist_ok=True)
    except OSError:
        pass


# ------------------------------------------------------------------ settings.json
def load_settings(path=None):
    """بيقرا settings.json ويدمج الافتراضي، وبيرجع dict دايماً."""
    data = dict(DEFAULT_SETTINGS)
    try:
        with open(path or settings_path(), "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            data.update(loaded)
    except Exception:
        pass
    return data


def save_settings(data, path=None):
    """بيحفظ settings.json. بيرجع True لو نجح."""
    try:
        target = path or settings_path()
        ensure_dirs()
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, target)
        return True
    except Exception as e:
        write_error("save_settings", e)
        return False


# ------------------------------------------------------------------ accounts.json
def load_accounts(path=None):
    """بيرجع list من {"email", "password"}."""
    try:
        with open(path or accounts_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []
    if isinstance(data, dict):
        data = data.get("accounts", [])
    out = []
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        email = str(row.get("email", "")).strip()
        if not email:
            continue
        out.append({"email": email, "password": str(row.get("password", ""))})
    return out


def save_accounts(rows, path=None):
    """بيحفظ accounts.json. بيرجع True لو نجح."""
    try:
        target = path or accounts_path()
        ensure_dirs()
        clean = [{"email": str(r.get("email", "")).strip(),
                  "password": str(r.get("password", ""))} for r in rows
                 if str(r.get("email", "")).strip()]
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"accounts": clean}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, target)
        return True
    except Exception as e:
        write_error("save_accounts", e)
        return False


def upsert_local_account(email, password, path=None):
    """بيضيف/يعدّل حساب في accounts.json."""
    rows = load_accounts(path)
    for row in rows:
        if row["email"].lower() == email.lower():
            row["password"] = password
            break
    else:
        rows.append({"email": email, "password": password})
    save_accounts(rows, path)
    return rows


def remove_local_account(email, path=None):
    rows = [r for r in load_accounts(path) if r["email"].lower() != email.lower()]
    save_accounts(rows, path)
    return rows


# ------------------------------------------------------------------ key.txt
def read_key(path=None):
    """بيقرا المفتاح من key.txt، ولو الملف مش موجود بيكتب المفتاح الافتراضي."""
    target = path or key_path()
    try:
        with open(target, "r", encoding="utf-8-sig") as f:
            value = f.read().strip()
        if value:
            return value
    except OSError:
        pass
    try:
        with open(target, "w", encoding="utf-8") as f:
            f.write(DEFAULT_KEY + "\n")
        return DEFAULT_KEY
    except OSError as e:
        write_error("read_key", e)
        return DEFAULT_KEY


def key_ok(entered, path=None):
    """True لو المفتاح اللي اتكتب زي اللي في key.txt."""
    entered = (entered or "").strip()
    return bool(entered) and entered == read_key(path)


# ------------------------------------------------------------------ مفاتيح Supabase
def keys_path():
    """settings\\keys.json - مفاتيح Supabase جنب البرنامج (اختياري)."""
    return os.path.join(settings_dir(), "keys.json")


def _keys_file():
    """اللي في settings\\keys.json لو موجود، وإلا dict فاضي."""
    try:
        with open(keys_path(), "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
    except Exception:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def supabase_keys():
    """(الرابط, المفتاح العام, مفتاح الكافيه).

    الأولوية لملف settings\\keys.json لو موجود (عشان المفاتيح تفضل بره الكود
    وبره الريبو، والـ exe يتبني من نسخة فيها placeholders)، وبعده القيم اللي فوق.
    """
    data = _keys_file()
    url = str(data.get("supabase_url") or SUPABASE_URL or "").strip()
    anon = str(data.get("supabase_anon_key") or SUPABASE_ANON_KEY or "").strip()
    cafe = str(data.get("cafe_key") or CAFE_KEY or "").strip()
    return url, anon, cafe


def keys_ready():
    """(جاهز؟, سبب المشكلة). لو المفاتيح فاضية بنقول للمستخدم بالظبط إيه الناقص."""
    url, anon, cafe = supabase_keys()
    missing = []
    if not url or "YOUR-PROJECT" in url:
        missing.append("SUPABASE_URL")
    if not anon or anon == "YOUR-SUPABASE-ANON-KEY":
        missing.append("SUPABASE_ANON_KEY")
    if not cafe or cafe == "YOUR-CAFE-KEY":
        missing.append("CAFE_KEY")
    if missing:
        return False, ("المفاتيح دي فاضية في core/config.py أو settings\\keys.json: "
                       + ", ".join(missing))
    return True, ""


def station_name():
    """اسم المحطة اللي بيتسجل في قاعدة الحسابات."""
    try:
        return socket.gethostname() or "PC"
    except Exception:
        return "PC"


# ------------------------------------------------------------------ الأخطاء
def write_error(where, err):
    """بيسجل الخطأ في settings\\errors.txt ومبيرميش استثناء أبداً."""
    try:
        if isinstance(err, BaseException):
            detail = "".join(traceback.format_exception(type(err), err, err.__traceback__))
        else:
            detail = str(err)
        ensure_dirs()
        with open(error_path(), "a", encoding="utf-8") as f:
            f.write("[%s] %s: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), where,
                                       detail.rstrip()))
    except Exception:
        pass
