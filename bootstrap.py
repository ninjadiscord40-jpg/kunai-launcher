# -*- coding: utf-8 -*-
r"""
اللانشر الصغير اللي على الجهاز (ده اللي جوه الـ exe). الواجهة والخصائص كلها في فولدر app على GitHub.

- أول مرة: بينزّل فولدر app من GitHub ويحطه في %APPDATA%\CyberQuzm\app.
- بعد كده: بيفتح الكود المتنزّل على طول (من غير نت). والبرنامج نفسه بيسأل GitHub ويطلب منك تحدّث.
- لو فيه تحديث جاهز (app_pending) بيبدّله قبل ما يفتح أي حاجة، وبيحتفظ بالنسخة القديمة.
- لو النسخة الجديدة بايظة وبتقع وهي بتفتح، بيرجّع القديمة لوحده.

الملف ده بيتغير نادراً جداً (يعني الـ exe بتبنيه مرة واحدة). غيّر السطرين اللي تحت مرة واحدة بس.
"""
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile

import certifi

# ======================= غيّر ده مرة واحدة =======================
GITHUB_REPO = "ninjadiscord40-jpg/kunai-launcher"     # اسم-الحساب/اسم-المستودع
GITHUB_BRANCH = "test/launcher-1-0-2-build"
GITHUB_TOKEN = ""                              # اختياري: للمستودع الخاص بس (Fine-grained، صلاحية Contents: Read)
# ================================================================

API = os.environ.get("CQZ_API", "https://api.github.com")
FROZEN = bool(getattr(sys, "frozen", False)) or os.environ.get("CQZ_FORCE_FROZEN") == "1"
HERE = os.path.dirname(os.path.abspath(__file__))
CFG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "CyberQuzm")
UPDATED = os.path.join(CFG_DIR, "app")
PENDING = os.path.join(CFG_DIR, "app_pending")
PREV = os.path.join(CFG_DIR, "app_prev")
DEV_APP = os.path.join(HERE, "app")
APP_MODULES = ("launcher", "engine", "config", "display_tools", "account_tools", "updater", "app_info")


def _hints():
    """مش بتتنفذ. بس بتخلي PyInstaller يضم المكتبات اللي كود app بيحتاجها."""
    import ctypes, math, socket, ssl, struct  # noqa
    import winreg  # noqa
    import PySide6.QtCore, PySide6.QtGui, PySide6.QtWidgets  # noqa


# ------------------------------------------------------------------ مساعدات
def _log(msg):
    try:
        os.makedirs(CFG_DIR, exist_ok=True)
        with open(os.path.join(CFG_DIR, "errors.txt"), "a", encoding="utf-8") as f:
            f.write("[%s] bootstrap: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _msg(title, text):
    """رسالة خطأ بسيطة من غير أي مكتبة."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
    except Exception:
        sys.stderr.write("%s: %s\n" % (title, text))


def _token():
    if os.environ.get("CQZ_TOKEN"):
        return os.environ["CQZ_TOKEN"]
    if GITHUB_TOKEN:
        return GITHUB_TOKEN
    try:
        with open(os.path.join(CFG_DIR, "config.json"), encoding="utf-8") as f:
            return (json.load(f).get("github_token") or "").strip()
    except Exception:
        return ""


def _get(url, timeout=20):
    headers = {"User-Agent": "CyberQuzmLauncher", "Accept": "application/vnd.github+json"}
    t = _token()
    if t:
        headers["Authorization"] = "Bearer " + t
    context = ssl.create_default_context(cafile=certifi.where())
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def _rmtree(p):
    shutil.rmtree(p, ignore_errors=True)


def _relaunch():
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    args = [sys.executable] + (sys.argv[1:] if FROZEN and getattr(sys, "frozen", False) else sys.argv)
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0
    subprocess.Popen(args, env=env, close_fds=True, creationflags=flags)


# ------------------------------------------------------------------ تنزيل أول مرة
def install_latest(progress=lambda p: None):
    """بينزّل آخر كود من GitHub ويفك فولدر app في فولدر مؤقت. بيرجع مساره. بيرمي Exception لو فشل."""
    repo = GITHUB_REPO
    if "/" not in repo or "OWNER" in repo:
        raise RuntimeError("اسم المستودع لسه مش متظبط في bootstrap.py (GITHUB_REPO)")
    try:
        with _get("%s/repos/%s/commits/%s" % (API, repo, GITHUB_BRANCH)) as r:
            sha = json.load(r)["sha"]
    except urllib.error.HTTPError as e:
        raise RuntimeError("GitHub رد بخطأ %d. اتأكد من اسم المستودع، ولو خاص حط token." % e.code)
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        raise RuntimeError("مفيش اتصال بـ GitHub: %s" % getattr(e, "reason", e))

    os.makedirs(CFG_DIR, exist_ok=True)
    fd, zp = tempfile.mkstemp(suffix=".zip", prefix="cqz_")
    os.close(fd)
    out = tempfile.mkdtemp(prefix="app_new_", dir=CFG_DIR)
    try:
        try:
            with _get("%s/repos/%s/zipball/%s" % (API, repo, sha), 60) as r, open(zp, "wb") as f:
                total, done = int(r.headers.get("Content-Length") or 0), 0
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        progress(done * 100 // total)
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError("فشل التنزيل: %s" % getattr(e, "reason", e))
        with zipfile.ZipFile(zp) as zf:
            marker = [n for n in zf.namelist() if n.endswith("app/app_info.py")]
            if not marker:
                raise RuntimeError("مفيش فولدر app في المستودع (لازم app/app_info.py)")
            prefix = min(marker, key=len)[:-len("app_info.py")]
            base = os.path.normpath(out) + os.sep
            for name in zf.namelist():
                if name.startswith(prefix) and not name.endswith("/"):
                    dest = os.path.normpath(os.path.join(out, name[len(prefix):]))
                    if not dest.startswith(base):
                        raise RuntimeError("ملف التحديث فيه مسار مش مسموح")
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with zf.open(name) as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        if not os.path.isfile(os.path.join(out, "launcher.py")):
            raise RuntimeError("launcher.py مش موجود في فولدر app")
        with open(os.path.join(out, ".sha"), "w", encoding="utf-8") as f:
            f.write(sha)
        return out
    except BaseException:
        _rmtree(out)
        raise
    finally:
        try:
            os.remove(zp)
        except OSError:
            pass


def _first_install():
    """أول تشغيل: نافذة صغيرة فيها شريط تقدم وبتنزّل البرنامج. True لو نجح."""
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QVBoxLayout, QWidget

    app = QApplication.instance() or QApplication(sys.argv)
    w = QWidget()
    w.setWindowTitle("سايبر القزم")
    w.setLayoutDirection(Qt.RightToLeft)
    w.setFixedSize(380, 130)
    w.setStyleSheet("QWidget{background:#0c0916;color:#f1ecfb;font-size:14px;}"
                    "QProgressBar{border:1px solid #2f2650;border-radius:6px;background:#1d1736;height:12px;text-align:center;color:transparent;}"
                    "QProgressBar::chunk{background:#f4b942;border-radius:5px;}")
    lay = QVBoxLayout(w)
    lbl = QLabel("بنزّل البرنامج لأول مرة ...")
    bar = QProgressBar()
    bar.setRange(0, 100)
    lay.addWidget(lbl)
    lay.addWidget(bar)
    st = {"p": 0, "done": False, "out": None, "err": None}

    def job():
        try:
            st["out"] = install_latest(lambda p: st.__setitem__("p", p))
        except BaseException as e:
            _log("أول تنزيل فشل: %s" % traceback.format_exc())
            st["err"] = str(e)
        st["done"] = True
    threading.Thread(target=job, daemon=True).start()

    def poll():
        bar.setValue(st["p"])
        if st["done"]:
            timer.stop()
            app.quit()
    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(100)
    w.show()
    app.exec()
    w.close()
    if st["err"] or not st["out"]:
        _msg("سايبر القزم", "مقدرتش أنزّل البرنامج. محتاج إنترنت أول مرة.\n\n%s" % (st["err"] or ""))
        return False
    _rmtree(UPDATED)
    os.replace(st["out"], UPDATED)
    return True


# ------------------------------------------------------------------ تبديل التحديث الجاهز + الرجوع
def swap_pending():
    """لو فيه تحديث جاهز (app_pending) بدّله مكان الكود الحالي واحتفظ بالقديم في app_prev."""
    if not os.path.isdir(PENDING):
        return
    try:
        _rmtree(PREV)
        if os.path.isdir(UPDATED):
            os.replace(UPDATED, PREV)
        os.replace(PENDING, UPDATED)
        with open(os.path.join(UPDATED, ".fresh"), "w") as f:
            f.write("1")                               # لحد ما أول تشغيل ينجح
    except OSError as e:
        _log("ما قدرتش أبدّل التحديث: %s" % e)
        if not os.path.isdir(UPDATED) and os.path.isdir(PREV):      # رجّع اللي كان شغال
            try:
                os.replace(PREV, UPDATED)
            except OSError:
                pass


def _rollback():
    if not os.path.isdir(PREV):
        return False
    try:
        _rmtree(UPDATED)
        os.replace(PREV, UPDATED)
        return True
    except OSError as e:
        _log("فشل الرجوع للنسخة القديمة: %s" % e)
        return False


# ------------------------------------------------------------------ تشغيل
def _run(folder):
    for m in APP_MODULES:
        sys.modules.pop(m, None)
    sys.path[:] = [p for p in sys.path if p not in (UPDATED, DEV_APP)]
    sys.path.insert(0, folder)
    import launcher
    launcher.main()


def main():
    os.environ["CQZ_REPO"] = GITHUB_REPO
    os.environ["CQZ_BRANCH"] = GITHUB_BRANCH
    if GITHUB_TOKEN:
        os.environ.setdefault("CQZ_TOKEN", GITHUB_TOKEN)

    if not FROZEN:                                      # تجربة من الملفات المحلية: من غير تحديثات
        os.environ["CQZ_DEV"] = "1"
        return _run(DEV_APP)

    swap_pending()
    if not os.path.isfile(os.path.join(UPDATED, "launcher.py")):
        if _first_install():
            _relaunch()
        sys.exit(0)

    fresh = os.path.isfile(os.path.join(UPDATED, ".fresh"))
    try:
        _run(UPDATED)
    except SystemExit:
        raise
    except BaseException:
        _log("الكود وقع وهو بيفتح:\n%s" % traceback.format_exc())
        if fresh and _rollback():
            _relaunch()
            sys.exit(0)
        _msg("سايبر القزم", "البرنامج وقع وهو بيفتح. التفاصيل في:\n%s" % os.path.join(CFG_DIR, "errors.txt"))
        if fresh and not os.path.isdir(PREV):
            _rmtree(UPDATED)                            # نسخة جديدة بايظة ومفيش قديمة: المرة الجاية ينزّل آخر نسخة
        sys.exit(1)


if __name__ == "__main__":
    main()
