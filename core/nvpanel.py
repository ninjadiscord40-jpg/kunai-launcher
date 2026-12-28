# -*- coding: utf-8 -*-
"""
فتح لوحة تحكم نيفيديا للزبون لما الدقة مش موجودة على الجهاز.

بنحاول بالترتيب ده، وأول واحد يفتح بنقف عنده:
  a) تطبيق المتجر عبر AppID (بيتجاب من Get-StartApps وقت التشغيل، مش مكتوب ثابت)
  b) C:\\Program Files\\NVIDIA Corporation\\Control Panel Client\\nvcplui.exe
  c) nvcplui.exe جوه C:\\Program Files\\WindowsApps\\*NVIDIACorp.NVIDIAControlPanel*
  d) NVIDIA app: C:\\Program Files\\NVIDIA Corporation\\NVIDIA app\\CEF\\NVIDIA app.exe

بعد كل محاولة بنستنى 4 ثواني وبنسأل: فيه عملية لوحة شغالة؟ (nvcplui / NVIDIA app)
البرنامج شغال كأدمن، فكل حاجة بيشغلها بتشتغل أدمن — وده غالباً سبب إن اللوحة
كانت بترفض تفتح لما الزبون بيدوس عليها بنفسه.
"""

import os
import subprocess
import time

from . import pubg_res

IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000

PANEL_PROCS = ("nvcplui.exe", "nvidia app.exe")

CLIENT_EXE = r"C:\Program Files\NVIDIA Corporation\Control Panel Client\nvcplui.exe"
NVIDIA_APP = r"C:\Program Files\NVIDIA Corporation\NVIDIA app\CEF\NVIDIA app.exe"
WINDOWS_APPS = r"C:\Program Files\WindowsApps"
STORE_PACKAGE = "NVIDIACorp.NVIDIAControlPanel"

WAIT_SECONDS = 4


def _run(cmd, timeout=20):
    """بيشغل أمر ويسترجع (stdout, stderr) من غير ما يفتح كونسول."""
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, errors="ignore",
                              timeout=timeout, creationflags=NO_WINDOW if IS_WIN else 0)
        return done.stdout or "", done.stderr or ""
    except Exception as e:
        return "", str(e)


def store_app_id():
    """AppID الحقيقي لتطبيق لوحة نيفيديا من Get-StartApps (مش قيمة مكتوبة بإيدنا)."""
    if not IS_WIN:
        return ""
    script = ("Get-StartApps | Where-Object { $_.Name -like '*NVIDIA Control Panel*' } "
              "| Select-Object -First 1 -ExpandProperty AppID")
    out, _err = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
    return (out or "").strip().splitlines()[0].strip() if (out or "").strip() else ""


def panel_running():
    """فيه لوحة نيفيديا شغالة فعلاً؟ (nvcontainer مش كفاية)."""
    if not IS_WIN:
        return False
    out, _err = _run(["tasklist", "/FO", "CSV", "/NH"])
    low = (out or "").lower()
    return any(name in low for name in PANEL_PROCS)


def windows_apps_panel():
    """أول nvcplui.exe جوه فولدر تطبيق لوحة نيفيديا في WindowsApps."""
    try:
        for name in os.listdir(WINDOWS_APPS):
            if STORE_PACKAGE.lower() in name.lower():
                exe = os.path.join(WINDOWS_APPS, name, "nvcplui.exe")
                if os.path.isfile(exe):
                    return exe
    except OSError:
        pass
    return ""


def _open_store(app_id):
    _out, err = _run(["explorer.exe", r"shell:AppsFolder\%s" % app_id])
    return "" if not err.strip() else err.strip()


def _open_exe(path):
    try:
        subprocess.Popen([path], close_fds=True,
                         creationflags=NO_WINDOW if IS_WIN else 0)
        return ""
    except Exception as e:
        return str(e)


def open_panel(log=print):
    """بيحاول يفتح لوحة نيفيديا. بيرجع (نجح؟، اسم الطريقة اللي فتحت)."""
    log("بفتح لوحة نيفيديا ...")

    app_id = store_app_id()
    attempts = [
        ("من متجر ويندوز (AppID)",
         lambda: _open_store(app_id) if app_id else "مش لاقيها في Get-StartApps"),
        ("nvcplui.exe من Control Panel Client",
         lambda: _open_exe(CLIENT_EXE) if os.path.isfile(CLIENT_EXE) else "الملف مش موجود"),
        ("nvcplui.exe من WindowsApps",
         lambda: _open_exe(windows_apps_panel()) if windows_apps_panel() else "مفيش فولدر تطبيق في WindowsApps"),
        ("NVIDIA app",
         lambda: _open_exe(NVIDIA_APP) if os.path.isfile(NVIDIA_APP) else "الملف مش موجود"),
    ]

    for label, attempt in attempts:
        try:
            problem = attempt()
        except Exception as e:
            problem = str(e)
        if problem:
            log("لوحة نيفيديا: %s — %s" % (label, problem), "err")
            continue
        time.sleep(WAIT_SECONDS)
        if panel_running():
            log("لوحة نيفيديا اتفتحت: %s" % label, "ok")
            if pubg_res.is_admin():
                log("لوحة نيفيديا شغالة كأدمن — ده غالباً سبب إنها كانت بترفض تفتح "
                    "لما بتدوس عليها بنفسك.", "ok")
            else:
                log("البرنامج مش شغال كأدمن، فلو اللوحة رفضت تفتح شغّله "
                    "Run as administrator.", "err")
            return True, label
        log("لوحة نيفيديا: %s — اتبعتت بس مفيش عملية ظهرت" % label, "err")

    log("مقدرتش أفتح لوحة نيفيديا — افتحها بإيدك من سطح المكتب.", "err")
    return False, ""
