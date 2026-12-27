# -*- coding: utf-8 -*-
"""
تحديث اللانشر من GitHub (آخر commit على الفرع الرئيسي).

الفكرة: اللي على الجهاز exe صغير (bootstrap) والكود كله في فولدر app على GitHub.
- بنقارن آخر commit على GitHub بالـ commit اللي متنزّل عندنا (ملف .sha جوه فولدر الكود).
- لو مختلف: البرنامج يطلب منك تحدّث. لما توافق بينزّل الكود، يتأكد إنه سليم،
  يحطه في فولدر مؤقت (app_pending) ويعمل ريستارت. bootstrap هو اللي بيبدّل الفولدر
  قبل ما يفتح أي حاجة (عشان ملفات ويندوز المفتوحة متعملش مشكلة) وبيحتفظ بالنسخة القديمة.
"""
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

try:
    import certifi
except ImportError:  # يسمح بتشغيل كود التطبيق مع bootstrap أقدم
    certifi = None

from config import CFG_DIR, PENDING_DIR

API = os.environ.get("CQZ_API", "https://api.github.com")
REQUIRED_FILES = ("app_info.py", "launcher.py", "engine.py", "config.py",
                  "display_tools.py", "account_tools.py", "updater.py")


class UpdateError(Exception):
    pass


def repo():
    return os.environ.get("CQZ_REPO", "")


def branch():
    return os.environ.get("CQZ_BRANCH", "main")


def enabled(installed):
    """التحديث شغال بس لو البرنامج متنزّل من GitHub (عنده sha) ومش في وضع التطوير."""
    r = repo()
    return bool(installed) and not os.environ.get("CQZ_DEV") and "/" in r and "OWNER" not in r


def _open(url, token="", timeout=15):
    headers = {"User-Agent": "CyberQuzmLauncher", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    context = (ssl.create_default_context(cafile=certifi.where())
               if certifi is not None else ssl.create_default_context())
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def check(installed_sha, token="", api=None, timeout=12):
    """بيرجع None لو إنت على آخر نسخة، أو dict فيه بيانات آخر commit."""
    api = api or API
    url = "%s/repos/%s/commits/%s" % (api, repo(), branch())
    try:
        with _open(url, token, timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("المستودع أو الفرع مش موجود. لو المستودع خاص حط token في الإعدادات.")
        if e.code in (401, 403):
            raise UpdateError("GitHub رفض الطلب (%d). لو المستودع خاص حط token في الإعدادات." % e.code)
        raise UpdateError("GitHub رد بخطأ %d" % e.code)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError("مقدرتش أوصل لـ GitHub: %s" % getattr(e, "reason", e))
    sha = data.get("sha") or ""
    if not sha or sha == installed_sha:
        return None
    msg = ((data.get("commit") or {}).get("message") or "").strip()
    return {"sha": sha, "short": sha[:7], "message": msg,
            "title": msg.splitlines()[0] if msg else "",
            "zip_url": "%s/repos/%s/zipball/%s" % (api, repo(), sha)}


def download(info, token="", progress=None, timeout=60):
    """بينزّل كود الـ commit في ملف zip مؤقت ويرجّع مساره."""
    fd, path = tempfile.mkstemp(suffix=".zip", prefix="cqz_")
    os.close(fd)
    try:
        with _open(info["zip_url"], token, timeout) as r, open(path, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done * 100 // total)
    except (urllib.error.URLError, OSError) as e:
        cleanup(path)
        raise UpdateError("فشل تنزيل التحديث: %s" % getattr(e, "reason", e))
    return path


def stage(zip_path, sha):
    """
    بيفك فولدر app من الـ zip، يتأكد إنه سليم (الملفات الأساسية موجودة وكل .py من غير أخطاء كتابة)،
    يكتب .sha ويحطه في فولدر app_pending. بيرجع رقم VERSION الجديد.
    """
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile:
        raise UpdateError("ملف التحديث تالف")
    os.makedirs(CFG_DIR, exist_ok=True)
    out = tempfile.mkdtemp(prefix="app_new_", dir=CFG_DIR)
    try:
        with zf:
            marker = [n for n in zf.namelist() if n.endswith("app/app_info.py")]
            if not marker:
                raise UpdateError("مفيش فولدر app في المستودع. لازم يبقى فيه app/app_info.py")
            prefix = min(marker, key=len)[:-len("app_info.py")]
            base = os.path.normpath(out) + os.sep
            for name in zf.namelist():
                if not name.startswith(prefix) or name.endswith("/"):
                    continue
                dest = os.path.normpath(os.path.join(out, name[len(prefix):]))
                if not dest.startswith(base):
                    raise UpdateError("ملف التحديث فيه مسار مش مسموح")
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with zf.open(name) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        missing = [f for f in REQUIRED_FILES if not os.path.isfile(os.path.join(out, f))]
        if missing:
            raise UpdateError("ملفات ناقصة في التحديث: " + ", ".join(missing))
        for root, _, files in os.walk(out):
            for fn in files:
                if fn.endswith(".py"):
                    p = os.path.join(root, fn)
                    try:
                        with open(p, encoding="utf-8") as fh:
                            compile(fh.read(), p, "exec")
                    except (SyntaxError, ValueError, UnicodeDecodeError) as e:
                        raise UpdateError("خطأ كتابة في %s: %s" % (fn, e))
        with open(os.path.join(out, ".sha"), "w", encoding="utf-8") as f:
            f.write(sha)
        cleanup(PENDING_DIR)
        os.replace(out, PENDING_DIR)
    except BaseException:
        cleanup(out)
        raise
    return _version(os.path.join(PENDING_DIR, "app_info.py"))


def _version(path):
    import re
    try:
        with open(path, encoding="utf-8") as f:
            m = re.search(r'^VERSION\s*=\s*["\']([^"\']+)["\']', f.read(), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def cleanup(*paths):
    for p in paths:
        try:
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            elif os.path.exists(p):
                os.remove(p)
        except OSError:
            pass


def restart_program():
    """بيفتح نسخة جديدة من اللانشر (bootstrap بيطبّق التحديث أول ما تبدأ). المتصل لازم يقفل بعدها."""
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")   # عشان الـ exe الجديد ميستخدمش فولدر النسخة القديمة
    args = [sys.executable] + (sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv)
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0       # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args, env=env, close_fds=True, creationflags=flags)
