# -*- coding: utf-8 -*-
"""
أرقام الدوسات على شاشة المحاكي - في ملف تقدر تعدله من غير ما تبني البرنامج تاني.

الملف: settings\\taps.json (بيتعمل بالقيم الافتراضية أول مرة).
كل رقم نسبة من مقاس الشاشة (0.0 - 1.0)، يعني بيشتغل على أي دقة.
"""

import json
import os

from . import config

# القيم دي متقاسة من شاشات المحطة (تقريب 1-2%) - عدّلها هنا أو في settings\taps.json
DEFAULT_TAPS = {
    "google_button": [0.320, 0.760],     # Sign in with Google في شاشة الدخول
    "email_field": [0.500, 0.490],       # خانة الإيميل في شاشة حساب جوجل
    "next_button": [0.640, 0.590],       # زر Next (شاشة الإيميل وشاشة الباسورد)
    "password_field": [0.500, 0.470],    # خانة الباسورد
    "agree": [0.824, 0.568],             # I agree بعد السحبة
    "accept": [0.919, 0.921],            # ACCEPT
    "swipe_start": [0.500, 0.750],       # بداية سحبة لفوق
    "swipe_end": [0.500, 0.250],         # نهاية السحبة
}

NOTE = ("x و y كنسبة من مقاس الشاشة (0..1). عدّل رقم وادوس «فتح حساب» تاني، مفيش بناء. "
        "agree و accept و swipe موجودين للاستخدام بعدين بس مش بيتنفذوا في التلات خطوات.")


def taps_path():
    return os.path.join(config.settings_dir(), "taps.json")


def _clean(pair, fallback):
    try:
        x = float(pair[0])
        y = float(pair[1])
    except (TypeError, ValueError, IndexError):
        return list(fallback)
    return [min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)]


def write_defaults(path=None):
    """بيكتب الملف بالقيم الافتراضية. بيرجع المسار."""
    target = path or taps_path()
    data = {"_note": NOTE}
    data.update({name: list(value) for name, value in DEFAULT_TAPS.items()})
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass
    return target


def load_taps(log=print, path=None):
    """{الاسم: (x, y)} - بيقرا الملف كل مرة، وبيكتبه بالقيم الافتراضية لو مش موجود."""
    target = path or taps_path()
    if not os.path.isfile(target):
        write_defaults(target)
        try:
            log("أرقام الدوسات: %s (اتعمل بالقيم الافتراضية)" % target)
        except Exception:
            pass
    data = {}
    try:
        with open(target, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError):
        data = {}
    taps = {}
    for name, default in DEFAULT_TAPS.items():
        taps[name] = tuple(_clean(data.get(name, default), default))
    return taps
