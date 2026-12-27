# -*- coding: utf-8 -*-
"""
لانشر سايبر القزم - PUBG
شغّله:  python launcher.py        (أو ابنِ الـ exe بـ build.bat)
"""
import math
import os
import sys
import threading

from PySide6.QtCore import QPointF, QRectF, Qt, QObject, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QIntValidator,
                           QLinearGradient, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QFrame, QGraphicsDropShadowEffect,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

import account_tools as acc
import app_info
import display_tools as dt
import updater
from config import (APP_NAME, DEFAULT_GAME_EXE, installed_sha, load_cfg, mark_started, resource,
                    save_cfg, write_error)
from engine import Engine

# ------------------------------------------------------------------ ألوان (من صورة الخلفية: ذهب + غروب + بنفسجي)
INK = "#0c0916"         # أسود بنفسجي
PANEL = "#16112a"
FIELD = "#1d1736"
LINE = "#2f2650"
GOLD = "#f4b942"
EMBER = "#ff7a2f"
VIOLET = "#8b6cff"
TEXT = "#f1ecfb"
MUTED = "#9b92b8"
GREEN = "#5be3a0"
RED = "#ff6b7a"
FONT = "Cairo"

W, H = 900, 540


def qc(hex_, a=255):
    c = QColor(hex_)
    c.setAlpha(a)
    return c


def load_fonts():
    for name in ("Cairo-Regular.ttf", "Cairo-Bold.ttf"):
        p = resource("fonts", name)
        if os.path.isfile(p):
            QFontDatabase.addApplicationFont(p)


def font(px, bold=False):
    f = QFont(FONT)
    f.setPixelSize(px)
    f.setBold(bold)
    return f


# ------------------------------------------------------------------ أيقونات الرأس (مرسومة بالكود)
class IconButton(QPushButton):
    def __init__(self, kind, tip, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(36, 36)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tip)
        self.setFocusPolicy(Qt.TabFocus)
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._hover:
            p.setPen(Qt.NoPen)
            p.setBrush(qc(RED, 60) if self.kind == "close" else qc(GOLD, 38))
            p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 10, 10)
        col = qc(RED) if (self.kind == "close" and self._hover) else qc(GOLD if self._hover else TEXT, 235)
        pen = QPen(col, 1.8, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        c = QPointF(self.width() / 2, self.height() / 2)
        if self.kind == "close":
            p.drawLine(c + QPointF(-5, -5), c + QPointF(5, 5))
            p.drawLine(c + QPointF(-5, 5), c + QPointF(5, -5))
        elif self.kind == "min":
            p.drawLine(c + QPointF(-6, 3), c + QPointF(6, 3))
        else:                                                  # gear
            p.setBrush(Qt.NoBrush)
            for i in range(8):
                a = math.radians(i * 45)
                p.drawLine(c + QPointF(math.cos(a) * 6.2, math.sin(a) * 6.2),
                           c + QPointF(math.cos(a) * 9, math.sin(a) * 9))
            p.drawEllipse(c, 6.2, 6.2)
            p.drawEllipse(c, 2.4, 2.4)


# ------------------------------------------------------------------ نافذة منبثقة بنفس الستايل
class Modal(QDialog):
    def __init__(self, parent, title, body, ok_text="تمام", cancel_text=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setFixedWidth(440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(10)
        t = QLabel(title)
        t.setFont(font(20, True))
        t.setStyleSheet("color:%s;" % GOLD)
        t.setAlignment(Qt.AlignRight)
        b = QLabel(body)
        b.setFont(font(14))
        b.setWordWrap(True)
        b.setAlignment(Qt.AlignRight | Qt.AlignTop)
        b.setStyleSheet("color:%s;" % TEXT)
        lay.addWidget(t)
        lay.addWidget(b)
        lay.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(10)
        ok = QPushButton(ok_text)
        ok.setObjectName("primarySmall")
        ok.setCursor(Qt.PointingHandCursor)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(ok)
        if cancel_text:
            no = QPushButton(cancel_text)
            no.setObjectName("ghost")
            no.setCursor(Qt.PointingHandCursor)
            no.clicked.connect(self.reject)
            row.addWidget(no)
        row.addStretch(1)
        lay.addLayout(row)
        self.setStyleSheet(STYLE)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(qc(GOLD, 110), 1))
        p.setBrush(qc("#130f24"))
        p.drawRoundedRect(r, 16, 16)
        p.setPen(Qt.NoPen)
        g = QLinearGradient(r.left(), 0, r.right(), 0)
        g.setColorAt(0, qc(GOLD))
        g.setColorAt(1, qc(EMBER))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(r.left() + 20, r.top(), r.width() - 40, 3), 1.5, 1.5)

    def showEvent(self, e):
        par = self.parentWidget()
        if par:
            g = par.frameGeometry()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        super().showEvent(e)


def modal(parent, title, body, ok_text="تمام", cancel_text=None):
    return Modal(parent, title, body, ok_text, cancel_text).exec() == QDialog.Accepted


# ------------------------------------------------------------------ الإعدادات (المفاتيح)
class SettingsDialog(QDialog):
    tested = Signal(bool, str)

    def __init__(self, parent, cfg):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setFixedWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 28, 30, 24)
        lay.setSpacing(6)

        t = QLabel("الإعدادات")
        t.setFont(font(22, True))
        t.setStyleSheet("color:%s;" % GOLD)
        lay.addWidget(t)
        s = QLabel("كل سايبر ليه مفاتيحه وحساباته الخاصة. اكتب مفاتيح Supabase بتاعتك هنا.")
        s.setFont(font(12))
        s.setWordWrap(True)
        s.setStyleSheet("color:%s;" % MUTED)
        lay.addWidget(s)
        lay.addSpacing(8)

        self.url = self._field(lay, "رابط Supabase (Project URL)", cfg.get("supabase_url", ""), ltr=True)
        self.anon = self._field(lay, "مفتاح anon / publishable", cfg.get("anon_key", ""), ltr=True, secret=True)
        self.cafe = self._field(lay, "كلمة سر السايبر (CAFE_KEY)", cfg.get("cafe_key", ""), ltr=True, secret=True)
        self.gh = self._field(lay, "GitHub token للتحديثات (للمستودع الخاص بس، سيبه فاضي لو عام)",
                              cfg.get("github_token", ""), ltr=True, secret=True)

        # مسار اللعبة
        lay.addWidget(self._caption("مسار اللعبة (PUBGMobile.exe)"))
        row = QHBoxLayout()
        self.exe = QLineEdit(cfg.get("exe") or dt.find_game(DEFAULT_GAME_EXE))
        self.exe.setLayoutDirection(Qt.LeftToRight)
        self.exe.setFont(font(13))
        browse = QPushButton("تصفّح")
        browse.setObjectName("ghost")
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(self._browse)
        row.addWidget(self.exe, 1)
        row.addWidget(browse)
        lay.addLayout(row)

        # حجم فتح الحساب
        lay.addWidget(self._caption("حجم الشاشة المطلوب لفتح الحساب"))
        row2w = QWidget()
        row2w.setLayoutDirection(Qt.LeftToRight)
        row2 = QHBoxLayout(row2w)
        row2.setContentsMargins(0, 0, 0, 0)
        self.aw = QLineEdit(str(cfg.get("account_w", 1280)))
        self.ah = QLineEdit(str(cfg.get("account_h", 720)))
        for e in (self.aw, self.ah):
            e.setValidator(QIntValidator(320, 7680))
            e.setAlignment(Qt.AlignCenter)
            e.setFont(font(15, True))
            e.setFixedWidth(110)
        x = QLabel("×")
        x.setFont(font(18))
        x.setStyleSheet("color:%s;" % MUTED)
        row2.addWidget(self.aw)
        row2.addWidget(x)
        row2.addWidget(self.ah)
        row2.addStretch(1)
        lay.addWidget(row2w)

        self.result = QLabel("")
        self.result.setFont(font(12))
        self.result.setWordWrap(True)
        self.result.setMinimumHeight(22)
        lay.addSpacing(6)
        lay.addWidget(self.result)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        save = QPushButton("حفظ")
        save.setObjectName("primarySmall")
        save.setCursor(Qt.PointingHandCursor)
        save.clicked.connect(self._save)
        test = QPushButton("اختبار الاتصال")
        test.setObjectName("ghost")
        test.setCursor(Qt.PointingHandCursor)
        test.clicked.connect(self._test)
        cancel = QPushButton("إلغاء")
        cancel.setObjectName("ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        for b in (save, test, cancel):
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)

        self.tested.connect(self._show_test)
        self.setStyleSheet(STYLE)

    def _caption(self, text):
        l = QLabel(text)
        l.setFont(font(12))
        l.setStyleSheet("color:%s; padding-top:8px;" % MUTED)
        return l

    def _field(self, lay, caption, value, ltr=False, secret=False):
        lay.addWidget(self._caption(caption))
        row = QHBoxLayout()
        e = QLineEdit(value)
        e.setFont(font(13))
        if ltr:
            e.setLayoutDirection(Qt.LeftToRight)
        if secret:
            e.setEchoMode(QLineEdit.Password)
        row.addWidget(e, 1)
        if secret:
            eye = QPushButton("إظهار")
            eye.setObjectName("ghost")
            eye.setCheckable(True)
            eye.setCursor(Qt.PointingHandCursor)
            eye.toggled.connect(lambda on, ed=e, b=eye: (
                ed.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password),
                b.setText("إخفاء" if on else "إظهار")))
            row.addWidget(eye)
        lay.addLayout(row)
        return e

    def _browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "اختار PUBGMobile.exe", "", "PUBGMobile (*.exe);;كل الملفات (*.*)")
        if p:
            self.exe.setText(os.path.normpath(p))

    def _say(self, text, color):
        self.result.setText(text)
        self.result.setStyleSheet("color:%s;" % color)

    def _test(self):
        if not (self.url.text().strip() and self.anon.text().strip() and self.cafe.text().strip()):
            self._say("اكتب الرابط والمفتاحين الأول", RED)
            return
        self._say("بجرّب الاتصال ...", MUTED)
        sb = acc.Supabase(self.url.text(), self.anon.text(), self.cafe.text())

        def job():
            try:
                sb.test()
                self.tested.emit(True, "الاتصال شغال والمفاتيح صح ✔")
            except Exception as e:
                msg = str(e)
                if "invalid key" in msg:
                    msg = "الاتصال شغال بس كلمة سر السايبر غلط"
                elif "Could not find the function" in msg:
                    msg = "الدوال مش موجودة في القاعدة. شغّل ملف supabase_setup.sql الأول"
                self.tested.emit(False, msg)
        threading.Thread(target=job, daemon=True).start()

    def _show_test(self, ok, msg):
        self._say(msg, GREEN if ok else RED)

    def _save(self):
        c = self.cfg
        c["supabase_url"] = self.url.text().strip()
        c["anon_key"] = self.anon.text().strip()
        c["cafe_key"] = self.cafe.text().strip()
        c["github_token"] = self.gh.text().strip()
        c["exe"] = self.exe.text().strip().strip('"')
        c["account_w"] = int(self.aw.text() or 1280)
        c["account_h"] = int(self.ah.text() or 720)
        save_cfg(c)
        self.accept()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(qc(GOLD, 110), 1))
        p.setBrush(qc("#130f24"))
        p.drawRoundedRect(r, 16, 16)
        p.setPen(Qt.NoPen)
        g = QLinearGradient(r.left(), 0, r.right(), 0)
        g.setColorAt(0, qc(GOLD))
        g.setColorAt(1, qc(EMBER))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(r.left() + 20, r.top(), r.width() - 40, 3), 1.5, 1.5)

    def showEvent(self, e):
        par = self.parentWidget()
        if par:
            g = par.frameGeometry()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        super().showEvent(e)


# ------------------------------------------------------------------ ستايل مشترك
STYLE = """
QLineEdit {
    background: %(field)s; color: %(text)s; border: 1px solid %(line)s; border-radius: 10px;
    padding: 8px 12px; selection-background-color: %(gold)s; selection-color: #1a1206;
}
QLineEdit:focus { border: 1px solid %(gold)s; background: #221b40; }
QPushButton#primarySmall {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ffcf5a, stop:1 #ff8a2b);
    color: #1a1206; border: none; border-radius: 10px; padding: 9px 22px; font-family: Cairo; font-size: 14px; font-weight: 700;
}
QPushButton#primarySmall:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ffdc85, stop:1 #ff9c4d); }
QPushButton#primarySmall:pressed { background: #e08a22; }
QPushButton#ghost {
    background: transparent; color: %(text)s; border: 1px solid %(line)s; border-radius: 10px;
    padding: 9px 18px; font-family: Cairo; font-size: 13px;
}
QPushButton#ghost:hover { border-color: %(gold)s; color: %(gold)s; }
QPushButton#ghost:checked { border-color: %(gold)s; color: %(gold)s; }
QPushButton:focus { outline: none; }
""" % dict(field=FIELD, text=TEXT, line=LINE, gold=GOLD)

MAIN_STYLE = STYLE + """
QLabel { background: transparent; }
QLineEdit#dim {
    font-family: Cairo; font-size: 22px; font-weight: 700; padding: 8px 6px; border-radius: 12px;
    background: rgba(29,23,54,0.92);
}
QLineEdit#dim:focus { border: 1px solid %(gold)s; background: rgba(38,30,72,0.96); }
QPushButton#activate {
    background: rgba(244,185,66,0.14); color: %(gold)s; border: 1px solid %(gold)s; border-radius: 12px;
    font-family: Cairo; font-size: 18px; font-weight: 700; padding: 0 20px;
}
QPushButton#activate:hover { background: rgba(244,185,66,0.30); color: #fff3d6; }
QPushButton#activate:pressed { background: rgba(244,185,66,0.45); }
QPushButton#activate:disabled { color: #7d7596; border-color: %(line)s; background: transparent; }
QPushButton#account {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ffcf5a, stop:1 #ff8a2b);
    color: #1a1206; border: none; border-radius: 16px; font-family: Cairo; font-size: 16px; font-weight: 700;
}
QPushButton#account:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ffdc85, stop:1 #ff9c4d); }
QPushButton#account:pressed { background: #e08a22; }
QPushButton#account:disabled { background: #251e42; color: #8a82a8; }
QPushButton#update {
    background: rgba(139,108,255,0.20); color: #d9ceff; border: 1px solid %(violet)s; border-radius: 17px;
    font-family: Cairo; font-size: 13px; font-weight: 700; padding: 0 14px;
}
QPushButton#update:hover { background: rgba(139,108,255,0.40); color: #ffffff; }
QPushButton#update:disabled { color: #b9aee6; background: rgba(139,108,255,0.12); }
QPushButton#link {
    background: transparent; border: none; color: %(muted)s; font-family: Cairo; font-size: 13px;
    text-decoration: underline; padding: 2px 4px;
}
QPushButton#link:hover { color: %(gold)s; }
QPushButton#danger {
    background: rgba(255,107,122,0.12); color: %(red)s; border: 1px solid rgba(255,107,122,0.55);
    border-radius: 10px; font-family: Cairo; font-size: 13px; font-weight: 700; padding: 6px 16px;
}
QPushButton#danger:hover { background: rgba(255,107,122,0.28); }
""" % dict(gold=GOLD, line=LINE, muted=MUTED, red=RED, violet=VIOLET)


# ------------------------------------------------------------------ جسر بين الـ threads والواجهة
class Bus(QObject):
    log = Signal(str, str)
    account = Signal(object, bool)
    busy = Signal(bool)
    ui = Signal(object)
    minimize = Signal()
    restore = Signal()
    settings = Signal()
    screen = Signal()
    update_found = Signal(object)
    update_progress = Signal(int)
    update_failed = Signal(str)
    update_ready = Signal(str)


# ------------------------------------------------------------------ النافذة الرئيسية
class Launcher(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = load_cfg()
        if not self.cfg.get("exe"):
            self.cfg["exe"] = dt.find_game(DEFAULT_GAME_EXE) if dt.IS_WIN else ""
        self.setWindowTitle(APP_NAME)
        self.setFixedSize(W, H)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint)
        ico = resource("icon.ico")
        if os.path.isfile(ico):
            self.setWindowIcon(QIcon(ico))
        self.art = QPixmap(resource("background.png"))
        self._art_scaled = None
        self._drag = None
        self.pool_empty = False
        self.account = None

        self.bus = Bus()
        self.bus.log.connect(self.on_log)
        self.bus.account.connect(self.on_account)
        self.bus.busy.connect(self.on_busy)
        self.bus.ui.connect(lambda fn: fn())
        self.bus.minimize.connect(self.showMinimized)
        self.bus.restore.connect(self._restore_window)
        self.bus.settings.connect(self.open_settings)
        self.bus.screen.connect(self.refresh_screen)
        self.bus.update_found.connect(self.on_update_found)
        self.bus.update_progress.connect(lambda p: self.btn_update.setText("بنزّل التحديث %d%%" % p))
        self.bus.update_failed.connect(self.on_update_failed)
        self.bus.update_ready.connect(self.finish_update)
        self.update_info = None
        self._updating = False
        self._restarting = False

        self.engine = Engine(
            self.cfg,
            log=lambda m, k="info": self.bus.log.emit(m, k),
            ask=self.ask_from_thread,
            account_changed=lambda a, empty: self.bus.account.emit(a, empty),
            busy_changed=lambda b: self.bus.busy.emit(b),
            minimize=lambda: self.bus.minimize.emit(),
            restore_window=lambda: self.bus.restore.emit(),
            open_settings=lambda: self.bus.settings.emit(),
            screen_changed=lambda: self.bus.screen.emit(),
        )

        self.build()
        self.setStyleSheet(MAIN_STYLE)
        self.refresh_screen()
        self.on_account(None, False)
        self.set_status("جاهز", "info")
        self.engine.resume_watch()
        QTimer.singleShot(4000, self.check_updates)
        QTimer.singleShot(6000, mark_started)                  # اشتغلت بنجاح: مفيش رجوع للنسخة القديمة
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self.check_updates)
        self._update_timer.start(5 * 60 * 1000)               # كل 5 دقائق

    # ---------------------------------------------------------- بناء الواجهة
    def build(self):
        # أزرار الرأس (يمين فوق)
        self.btn_close = IconButton("close", "إغلاق", self)
        self.btn_min = IconButton("min", "تصغير", self)
        self.btn_gear = IconButton("gear", "الإعدادات", self)
        self.btn_close.move(W - 16 - 36, 14)
        self.btn_min.move(W - 16 - 36 * 2 - 4, 14)
        self.btn_gear.move(W - 16 - 36 * 3 - 8, 14)
        self.btn_close.clicked.connect(self.close)
        self.btn_min.clicked.connect(self.showMinimized)
        self.btn_gear.clicked.connect(self.open_settings)

        self.btn_update = QPushButton("", self)
        self.btn_update.setObjectName("update")
        self.btn_update.setCursor(Qt.PointingHandCursor)
        self.btn_update.setFixedSize(170, 34)
        self.btn_update.move(self.btn_gear.x() - 12 - 170, 15)
        self.btn_update.clicked.connect(self.on_update_clicked)
        self.btn_update.hide()

        col = QWidget(self)
        col.setGeometry(40, 26, 400, H - 52)
        v = QVBoxLayout(col)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # اسم السايبر
        name = QLabel("سايبر القزم")
        name.setFont(font(42, True))
        name.setStyleSheet("color:%s;" % TEXT)
        name.setAlignment(Qt.AlignAbsolute | Qt.AlignLeft | Qt.AlignVCenter)
        glow = QGraphicsDropShadowEffect(name)
        glow.setBlurRadius(34)
        glow.setOffset(0, 0)
        glow.setColor(qc(GOLD, 110))
        name.setGraphicsEffect(glow)
        v.addWidget(name)

        # تشغيل (عنوان القسم)
        head = QHBoxLayout()
        head.setSpacing(12)
        run = QLabel("تشغيل")
        run.setFont(font(19, True))
        run.setStyleSheet("color:%s;" % GOLD)
        rule = QFrame()
        rule.setFixedHeight(2)
        rule.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 %s, stop:1 rgba(244,185,66,0));" % GOLD)
        head.addWidget(run)
        head.addWidget(rule, 1)
        v.addSpacing(2)
        v.addLayout(head)
        v.addSpacing(16)

        # الطول والعرض + تفعيل
        row = QHBoxLayout()
        row.setSpacing(10)
        self.in_w = self._dim_field(self.cfg.get("w", 1280))
        self.in_h = self._dim_field(self.cfg.get("h", 720))
        self.in_hz = self._fps_field(self.cfg.get("hz", 60))
        wbox = self._labeled("العرض", self.in_w)
        hbox = self._labeled("الطول", self.in_h)
        hzbox = self._labeled("FPS", self.in_hz)
        x = QLabel("×")
        x.setFont(font(22))
        x.setStyleSheet("color:%s;" % MUTED)
        x.setFixedWidth(16)
        x.setAlignment(Qt.AlignCenter)
        self.btn_activate = QPushButton("تفعيل")
        self.btn_activate.setObjectName("activate")
        self.btn_activate.setCursor(Qt.PointingHandCursor)
        self.btn_activate.setFixedHeight(48)
        self.btn_activate.clicked.connect(self.on_activate)
        self.in_w.returnPressed.connect(self.on_activate)
        self.in_h.returnPressed.connect(self.on_activate)
        row.addLayout(wbox, 1)
        row.addWidget(x, 0, Qt.AlignBottom)
        row.addLayout(hbox, 1)
        row.addLayout(hzbox, 1)
        row.addWidget(self.btn_activate, 0, Qt.AlignBottom)
        v.addLayout(row)

        self.lbl_screen = QLabel("")
        self.lbl_screen.setFont(font(12))
        self.lbl_screen.setStyleSheet("color:%s;" % MUTED)
        v.addSpacing(8)
        v.addWidget(self.lbl_screen)

        # فتح اللعبة مباشرة دون تطبيق منظور أو تغيير دقة الشاشة
        self.btn_plain_launch = QPushButton("فتح بدون منظور")
        self.btn_plain_launch.setObjectName("plainLaunch")
        self.btn_plain_launch.setCursor(Qt.PointingHandCursor)
        self.btn_plain_launch.setFixedHeight(42)
        self.btn_plain_launch.clicked.connect(self.engine.launch_game_without_resolution)
        v.addSpacing(8)
        v.addWidget(self.btn_plain_launch)

        v.addStretch(1)

        # عاوز حساب؟
        self.btn_account = QPushButton("عاوز حساب؟")
        self.btn_account.setObjectName("account")
        self.btn_account.setCursor(Qt.PointingHandCursor)
        self.btn_account.setFixedHeight(58)
        self.btn_account.clicked.connect(self.on_account_clicked)
        v.addWidget(self.btn_account)

        # السطر الأخير: الحالة + روابط
        v.addSpacing(12)
        self.lbl_status = QLabel("")
        self.lbl_status.setFont(font(13))
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setMinimumHeight(40)
        self.lbl_status.setAlignment(Qt.AlignAbsolute | Qt.AlignLeft | Qt.AlignTop)
        v.addWidget(self.lbl_status)

        links = QHBoxLayout()
        links.setSpacing(8)
        self.btn_restore = QPushButton("رجّع الدقة الأصلية")
        self.btn_restore.setObjectName("link")
        self.btn_restore.setCursor(Qt.PointingHandCursor)
        self.btn_restore.clicked.connect(lambda: self.engine.restore_screen())
        self.btn_release = QPushButton("قفل الحساب")
        self.btn_release.setObjectName("danger")
        self.btn_release.setCursor(Qt.PointingHandCursor)
        self.btn_release.clicked.connect(self.on_release_clicked)
        links.addWidget(self.btn_restore)
        links.addStretch(1)
        links.addWidget(self.btn_release)
        v.addLayout(links)

        self.lbl_ver = QLabel("الإصدار %s%s" % (app_info.VERSION, (" (%s)" % installed_sha()[:7]) if installed_sha() else ""), self)
        self.lbl_ver.setFont(font(11))
        self.lbl_ver.setStyleSheet("color:%s;" % MUTED)
        self.lbl_ver.setAlignment(Qt.AlignAbsolute | Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_ver.setGeometry(W - 40 - 300, H - 34, 300, 20)

        # كارت الحساب فوق الصورة (يمين تحت)
        self.card = QWidget(self)
        self.card.setGeometry(W - 40 - 300, H - 40 - 96, 300, 96)
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(20, 14, 20, 14)
        cl.setSpacing(2)
        self.card_cap = QLabel("الحساب المفتوح")
        self.card_cap.setFont(font(12))
        self.card_cap.setStyleSheet("color:%s;" % MUTED)
        self.card_cap.setAlignment(Qt.AlignAbsolute | Qt.AlignRight)
        self.card_val = QLabel("")
        self.card_val.setFont(font(18, True))
        self.card_val.setAlignment(Qt.AlignAbsolute | Qt.AlignRight | Qt.AlignVCenter)
        self.card_val.setWordWrap(True)
        self.card_st = QLabel("جهاز: %s" % acc.STATION)
        self.card_st.setFont(font(11))
        self.card_st.setStyleSheet("color:%s;" % MUTED)
        self.card_st.setAlignment(Qt.AlignAbsolute | Qt.AlignRight)
        cl.addWidget(self.card_cap)
        cl.addWidget(self.card_val, 1)
        cl.addWidget(self.card_st)

    def _dim_field(self, value):
        e = QLineEdit(str(value))
        e.setObjectName("dim")
        e.setValidator(QIntValidator(1, 9999))
        e.setAlignment(Qt.AlignCenter)
        e.setFixedHeight(48)
        e.setMaxLength(4)
        return e

    def _fps_field(self, value):
        e = QLineEdit(str(value or 60))
        e.setObjectName("dim")
        e.setValidator(QIntValidator(30, 360))
        e.setAlignment(Qt.AlignCenter)
        e.setFixedHeight(48)
        e.setMaxLength(3)
        return e

    def _labeled(self, caption, widget):
        box = QVBoxLayout()
        box.setSpacing(4)
        l = QLabel(caption)
        l.setFont(font(12))
        l.setStyleSheet("color:%s;" % MUTED)
        l.setAlignment(Qt.AlignCenter)
        box.addWidget(l)
        box.addWidget(widget)
        return box

    # ---------------------------------------------------------- رسم الخلفية
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 20, 20)
        p.setClipPath(path)
        p.fillRect(r, qc(INK))

        if not self.art.isNull():
            if self._art_scaled is None:
                self._art_scaled = self.art.scaledToHeight(int(H * 1.12), Qt.SmoothTransformation)
            # الشخصية على اليمين
            x = int(W - self._art_scaled.width() * 0.62)
            p.drawPixmap(x, -int(H * 0.04), self._art_scaled)

        # تغطية من الشمال عشان الكلام يتقري + تعتيم خفيف تحت
        g = QLinearGradient(0, 0, W, 0)
        g.setColorAt(0.0, qc(INK, 255))
        g.setColorAt(0.44, qc(INK, 246))
        g.setColorAt(0.62, qc(INK, 150))
        g.setColorAt(1.0, qc(INK, 30))
        p.fillRect(r, g)
        g2 = QLinearGradient(0, H * 0.55, 0, H)
        g2.setColorAt(0, qc(INK, 0))
        g2.setColorAt(1, qc(INK, 215))
        p.fillRect(r, g2)
        g3 = QLinearGradient(0, 0, 0, 90)
        g3.setColorAt(0, qc(INK, 170))
        g3.setColorAt(1, qc(INK, 0))
        p.fillRect(r, g3)

        # كارت الحساب
        c = QRectF(self.card.geometry())
        p.setPen(QPen(qc(GOLD, 90), 1))
        p.setBrush(qc("#0f0b1e", 206))
        p.drawRoundedRect(c, 16, 16)
        p.setPen(Qt.NoPen)
        bar = qc(GREEN if self.account else (RED if self.pool_empty else GOLD))
        p.setBrush(bar)
        p.drawRoundedRect(QRectF(c.right() - 4, c.top() + 18, 4, c.height() - 36), 2, 2)

        # إطار ذهبي رفيع
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(qc(GOLD, 85), 1.2))
        p.drawPath(path)

    # السحب من أي مكان فاضي
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 90:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    # ---------------------------------------------------------- حالة
    def set_status(self, text, kind="info"):
        color = {"info": TEXT, "ok": GREEN, "err": RED}.get(kind, TEXT)
        self.lbl_status.setText(text)
        self.lbl_status.setStyleSheet("color:%s;" % color)

    def on_log(self, text, kind):
        self.set_status(text, kind)

    def refresh_screen(self):
        cur = None
        if dt.IS_WIN:
            try:
                cur = dt.current_mode()
            except Exception:
                cur = None
        self.lbl_screen.setText("دقة الشاشة الحالية: %d×%d @ %dHz" % cur if cur else "")
        if cur and hasattr(self, "in_hz") and not self.in_hz.hasFocus():
            self.in_hz.setText(str(cur[2] or 60))

    def on_account(self, account, pool_empty):
        self.account = account
        self.pool_empty = pool_empty
        if account:
            self.card_cap.setText("الحساب المفتوح")
            self.card_val.setText(account.get("email", ""))
            self.card_val.setStyleSheet("color:%s;" % GREEN)
            self.card_val.setFont(font(16, True))
        elif pool_empty:
            self.card_cap.setText("المخزون")
            self.card_val.setText("لقد نفذت الحسابات")
            self.card_val.setStyleSheet("color:%s;" % RED)
            self.card_val.setFont(font(20, True))
        else:
            self.card_cap.setText("الحساب المفتوح")
            self.card_val.setText("مفيش حساب مفتوح")
            self.card_val.setStyleSheet("color:%s;" % MUTED)
            self.card_val.setFont(font(18, True))
        self.btn_release.setVisible(bool(account))
        self._sync_buttons()
        self.update()

    def on_busy(self, busy):
        self._busy = busy
        self._sync_buttons()

    def _sync_buttons(self):
        busy = getattr(self, "_busy", False)
        self.btn_activate.setEnabled(not busy)
        self.btn_restore.setEnabled(not busy)
        self.btn_plain_launch.setEnabled(not busy)
        self.btn_account.setEnabled(False)
        if self.account:
            self.btn_account.setText("الحساب مفتوح")
        elif busy:
            self.btn_account.setText("استنى شوية ...")
        elif self.pool_empty:
            self.btn_account.setText("جرّب تاني")
        else:
            self.btn_account.setText("عاوز حساب؟")

    # ---------------------------------------------------------- أزرار
    def _dims(self):
        try:
            return int(self.in_w.text()), int(self.in_h.text()), int(self.in_hz.text())
        except ValueError:
            return None

    def on_activate(self):
        d = self._dims()
        if not d:
            self.set_status("اكتب العرض والطول وFPS بأرقام صحيحة", "err")
            return
        self.engine.activate(*d)

    def on_account_clicked(self):
        self.engine.request_account()

    def on_release_clicked(self):
        self.engine.release()

    def open_settings(self):
        if getattr(self, "_settings_open", False):
            return
        self._settings_open = True
        try:
            if SettingsDialog(self, self.cfg).exec() == QDialog.Accepted:
                self.set_status("اتحفظت الإعدادات ✔", "ok")
        finally:
            self._settings_open = False

    def _restore_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---------------------------------------------------------- التحديثات (GitHub)
    def _gh_token(self):
        return self.cfg.get("github_token", "") or os.environ.get("CQZ_TOKEN", "")

    def check_updates(self):
        sha = installed_sha()
        if self._updating or not updater.enabled(sha):
            return

        def job():
            try:
                info = updater.check(sha, self._gh_token())
                if info:
                    self.bus.update_found.emit(info)
            except Exception as e:
                write_error("update/check", e)
        threading.Thread(target=job, daemon=True).start()

    def on_update_found(self, info):
        first = self.update_info is None
        self.update_info = info
        self.btn_update.setText("تحديث جديد")
        self.btn_update.setToolTip(info.get("message") or "فيه نسخة جديدة من البرنامج")
        self.btn_update.setEnabled(not self._updating)
        self.btn_update.show()
        if first and not self._updating:                     # أول مرة في الجلسة: اطلب التحديث
            body = "فيه نسخة جديدة من البرنامج على GitHub."
            if info.get("title"):
                body += "\n\n%s" % info["title"]
            if self.account or self.engine.busy:
                body += "\n\nالحساب المفتوح هيتقفل لما البرنامج يعيد التشغيل."
            if modal(self, "تحديث جديد", body, "حدّث دلوقتي", "بعدين"):
                self.on_update_clicked()

    def on_update_clicked(self):
        info = self.update_info
        if not info or self._updating:
            return
        self._updating = True
        self.btn_update.setEnabled(False)
        self.btn_update.setText("بنزّل التحديث ...")
        token = self._gh_token()

        def job():
            try:
                zp = updater.download(info, token, lambda p: self.bus.update_progress.emit(p))
                try:
                    ver = updater.stage(zp, info["sha"])
                finally:
                    updater.cleanup(zp)
            except Exception as e:
                write_error("update/stage", e)
                self.bus.update_failed.emit(str(e))
                return
            self.bus.update_ready.emit(ver)
        threading.Thread(target=job, daemon=True).start()

    def on_update_failed(self, msg):
        self._updating = False
        self.btn_update.setEnabled(True)
        self.btn_update.setText("تحديث جديد")
        self.set_status("فشل التحديث: %s" % msg, "err")

    def finish_update(self, ver):
        self.set_status("التحديث جاهز. بفتح البرنامج تاني ...", "ok")
        self._restarting = True
        try:
            updater.restart_program()
        except Exception as e:
            write_error("update/restart", e)
            self._restarting = False
            self._updating = False
            self.btn_update.setText("تحديث جديد")
            self.set_status("التحديث اتنزّل. اقفل البرنامج وافتحه يدوي عشان يشتغل بالنسخة الجديدة.", "ok")
            return
        self.close()

    # ---------------------------------------------------------- سؤال من thread
    def ask_from_thread(self, title, body, ok_text):
        box, ev = {}, threading.Event()

        def run():
            try:
                self._restore_window()
                box["r"] = modal(self, title, body, ok_text, "إلغاء")
            finally:
                ev.set()
        self.bus.ui.emit(run)
        ev.wait()
        return box.get("r", False)

    # ---------------------------------------------------------- خروج
    def closeEvent(self, e):
        cfg = self.cfg
        if not self._restarting and dt.IS_WIN and cfg.get("last_applied") and cfg.get("orig"):
            if modal(self, "قفل اللانشر", "الدقة لسه متغيرة. ترجّع دقة الشاشة الأصلية قبل ما أقفل؟",
                     "رجّع وأقفل", "أقفل من غير رجوع"):
                self.engine.restore_screen(silent=True)
        self.engine.shutdown()
        e.accept()
        QApplication.quit()


# ------------------------------------------------------------------ تشغيل
def main():
    if dt.IS_WIN:
        try:
            if not dt.is_admin():
                dt.elevate_and_exit()            # التمديد وتغيير الدقة محتاجين أدمن
        except SystemExit:
            raise
        except Exception as e:
            write_error("elevate", e)
    app = QApplication(sys.argv)
    load_fonts()
    app.setFont(font(14))
    app.setLayoutDirection(Qt.LeftToRight)
    win = Launcher()
    screen = app.primaryScreen().availableGeometry()
    win.move(screen.center().x() - W // 2, screen.center().y() - H // 2)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as e:
        write_error("startup", e)
        raise
