# -*- coding: utf-8 -*-
"""
منطق اللانشر (من غير أي واجهة):
- تفعيل العرض والطول والفريمات على الشاشة والمحاكي، والرجوع عند قفل اللعبة
- فتح حساب من المخزن وتسجيل الدخول بيه، مع heartbeat وتحرير

الواجهة بتبعت callbacks:
  log(text, kind)        kind: info / ok / err
  ask(title, body)       سؤال للمستخدم، بيرجع True/False
  on_state(account, busy)
والشغل التقيل بيتنفذ في threads عشان الشاشة متهنجش.
"""

import os
import threading
import time

from . import adb, config, game, nvpanel, pubg_res
from .supabase import Supabase, SupabaseError

EMULATOR_SETTLE = 4           # ثواني زيادة بعد ما المحاكي يجهز قبل أول ضغطة
HEARTBEAT_SECONDS = 60        # كل دقيقة «أنا لسه شغال» (القاعدة بتحرر بعد 3 دقايق سكوت)
CONFIRM_SECONDS = 15          # مدة تأكيد الدقة قبل ما ترجع لوحدها


class UserError(Exception):
    """خطأ مفهوم بنعرضه للمستخدم بنفس نصه."""


class Engine:
    def __init__(self, log=print, ask=None, on_state=None, confirm=None, on_status=None,
                 on_progress=None):
        self.log = log
        self.on_status = on_status or (lambda text: None)
        self.on_progress = on_progress or (lambda state, text: None)
        self.ask = ask or (lambda title, body: True)
        self.on_state = on_state or (lambda account, busy: None)
        self.confirm = confirm or (lambda seconds: True)

        self.settings = config.load_settings()
        self._resolve_game_path()
        self.account = None            # الحساب المحجوز دلوقتي
        self.busy = False
        self.closing = False

        self._sb = None
        self._confirm_lock = threading.Lock()
        self._confirmed = False
        self._reverted = False
        self._watch_gen = 0
        self._hb_stop = threading.Event()
        self._lock = threading.Lock()

    # ------------------------------------------------------------ أدوات داخلية
    def _resolve_game_path(self):
        """بيلاقي مسار اللعبة لوحده (ريجستري + أماكن معتادة) ويسجله في الإعدادات."""
        try:
            resolved, reason = game.resolve(self.settings)
            stored = str(self.settings.get("game_path") or "").strip()
            if resolved and os.path.isfile(resolved):
                if stored != resolved:
                    self.settings["game_path"] = resolved
                    self.save()
                self.log("مسار اللعبة: %s (%s)" % (resolved, reason))
            else:
                self.log("مسار اللعبة مش موجود: %s - افتح الإعدادات واختار PUBGMobile.exe"
                         % (stored or resolved), "err")
        except Exception as e:
            config.write_error("engine/game-path", e)

    def save(self):
        config.save_settings(self.settings)

    def clean_before_launch(self):
        """إعداد «نضّف قبل التشغيل» - افتراضي مقفول/مفتوح من الإعدادات (افتراضي: مفتوح)."""
        try:
            return bool(self.settings.get("clean_before_launch", True))
        except Exception:
            return True

    def _set_busy(self, busy):
        self.busy = busy
        self.on_state(self.account, busy)

    def _run_bg(self, job):
        """بيشغل الشغل في thread وبيعلّم الواجهة إنه مشغول."""
        with self._lock:
            if self.busy:
                return False
            self.busy = True

        def runner():
            try:
                job()
            except UserError as e:
                self.log(str(e), "err")
            except Exception as e:
                config.write_error("engine", e)
                self.log("حصلت مشكلة: %s" % e, "err")
            finally:
                self._set_busy(False)

        self._set_busy(True)
        threading.Thread(target=runner, daemon=True).start()
        return True

    def client(self):
        """عميل Supabase بالمفاتيح اللي في core/config.py."""
        ready, reason = config.keys_ready()
        if not ready:
            raise UserError(reason + " — افتح الملف وحط القيم.")
        if self._sb is None:
            url, anon, cafe = config.supabase_keys()      # settings\\keys.json لو موجود
            self._sb = Supabase(url, anon, cafe)
        return self._sb

    # ============================================================ تشغيل اللعبة
    def launch_game(self):
        """زرار «شغّل ببجي»: بيفتح اللعبة من المسار المحفوظ زي ما هي."""
        exe = game.game_path(self.settings)
        ok, msg = game.launch_game(exe, clean=self.clean_before_launch(),
                                   log=lambda text, kind="info": self.log(text, kind))
        self.log(msg, "ok" if ok else "err")
        return ok

    # ============================================================ العرض والمنظور
    def apply_perspective(self, width, height, fps):
        """زرار «تنفيذ»: بيظبط الشاشة والمحاكي على العرض والطول والفريمات."""
        try:
            width, height, fps = int(width), int(height), int(fps or 0)
        except (TypeError, ValueError):
            self.log("العرض والطول والفريمات لازم يكونوا أرقام", "err")
            return False
        self.settings["width"], self.settings["height"] = width, height
        self.settings["fps"] = fps or self.settings.get("fps") or 60
        self.save()
        return self._run_bg(lambda: self._apply_job(width, height, self.settings["fps"]))

    def _apply_job(self, width, height, fps):
        """نفس ترتيب أداة نينجا (App._run) بالظبط، على نفس دوالها."""
        self.settings["width"], self.settings["height"] = width, height
        self.settings["fps"] = fps
        hz = fps or 0

        exe = game.game_path(self.settings)
        if not os.path.isfile(exe):
            found, rule = game.find_emulator(fast_only=False)   # آخر حل: بحث في الدرايفات
            if found:
                exe = found
                self.log("مسار اللعبة: %s (%s)" % (found, rule))
        if not os.path.isfile(exe):
            raise UserError("مسار اللعبة مش موجود: %s - ظبطه من الإعدادات الأول" % exe)

        # 1) اللعبة شغالة؟ اقفلها الأول (بتكتب الريجستري تاني وهي بتقفل)
        if pubg_res.game_running():
            if not self.ask("GameLoop شغال",
                            "GameLoop/PUBG شغال دلوقتي. هقفله عشان الإعدادات تتطبق. موافق؟"):
                raise UserError("اتلغى")
            self.log("بقفل GameLoop ...")
            pubg_res.kill_game()
            time.sleep(3)

        # 2) احفظ الدقة الأصلية (مرة واحدة)
        cur = pubg_res.current_mode()
        previous = tuple(cur) if cur else None
        if cur and not self.settings.get("base_width"):
            self.settings["base_width"] = cur[0]
            self.settings["base_height"] = cur[1]
            self.settings["base_hz"] = cur[2]
        if cur and not self.settings.get("last_screen"):
            self.settings["last_screen"] = list(cur)      # للرجوع لما اللعبة تتقفل
        self.save()

        # 3) تمديد الشاشة
        self.log("بظبط التمديد (Scaling) ...")
        n = pubg_res.set_scaling(3, self.settings.setdefault("scaling_backup", {}))
        if n == 0:
            self.log("ما لقيتش إعدادات Scaling — ممكن تظبطها من لوحة نيفيديا (Full-screen).", "err")
        self.save()

        # 4) الدقة: لو مش موجودة بتتضاف في درايفر نيفيديا، وبعدها بنستنى ويندوز يشوفها
        nv_msg = ""
        if not any(m[0] == width and m[1] == height and (not hz or m[2] == hz)
                   for m in pubg_res.list_modes()):
            self.log("الدقة مش موجودة، بضيفها في درايفر نيفيديا ...")
            made, nv_msg = pubg_res.nv_create_custom_resolution(width, height, hz or 60)
            self.log(nv_msg or ("تمت الإضافة" if made else "فشل إنشاء الدقة"),
                     "ok" if made else "err")
            if made:
                for _ in range(20):                  # استنى لحد ما ويندوز يشوفها
                    time.sleep(0.5)
                    if any(m[0] == width and m[1] == height for m in pubg_res.list_modes()):
                        break

        # 5) غيّر دقة الشاشة. لو ويندوز رفضها بنكمل عادي: المنظور بيتكتب في اللعبة
        #    واللعبة بتفتح، وبنفتح لوحة نيفيديا للزبون يضيف الدقة مرة واحدة.
        self.log("بغير دقة الشاشة إلى %dx%d @ %dHz ..." % (width, height, hz))
        screen_ok = pubg_res.set_mode(width, height, hz)
        if not screen_ok:
            avail = sorted({(a, b) for a, b, _ in pubg_res.list_modes()})
            near = [m for m in avail if m[0] == width or m[1] == height][:8]
            self.log("ويندوز رفض الدقة %dx%d. لازم تضيفها مرة واحدة من لوحة نيفيديا: "
                     "Change resolution ← Customize ← Create Custom Resolution "
                     "(دقات قريبة متاحة: %s) — تفاصيل محاولة الإضافة التلقائية: %s"
                     % (width, height, near or "—", nv_msg or "—"), "err")

        # 6) إعدادات اللعبة (المنظور جوه اللعبة)
        try:
            pubg_res.write_gameloop_res(width, height, None, fps=str(fps or 60),
                                        display_quality=self.settings.get("quality", "HD"))
        except OSError as e:
            raise UserError("ما قدرتش أكتب إعدادات اللعبة في الريجستري:\n%s" % e)

        # 7) شغّل اللعبة
        self.log("بشغّل اللعبة ...")
        ok, msg = game.launch_game(exe, clean=self.clean_before_launch(),
                                   log=lambda text, kind="info": self.log(text, kind))
        self.log(msg, "ok" if ok else "err")
        if not ok:
            raise UserError(msg)

        # 8) الدقة اتطبقت: تأكيد 15 ثانية (بتاعتنا) + مراقبة اللعبة للرجوع
        if screen_ok:
            self.log("تم ✔  %dx%d @ %dHz" % (width, height, hz), "ok")
            self._guard_mode(previous, width, height, fps)
            self._start_watch()
            return

        # 9) الدقة مش موجودة على الشاشة: المنظور اتظبط واللعبة فتحت، وبنفتح لوحة نيفيديا
        opened, _method = nvpanel.open_panel(self.log)
        if opened:
            self.on_status("الدقة مش موجودة — فتحتلك لوحة نيفيديا، ضيفها مرة واحدة "
                           "من Customize وهتلاقيها بعد كده.")
        else:
            self.on_status("مقدرتش أفتح لوحة نيفيديا. افتحها بإيدك من سطح المكتب.")

    def _guard_mode(self, previous, width, height, fps):
        """تأكيد الدقة: 15 ثانية، وواتش دوج مستقل يرجّع الوضع القديم لو مردش."""
        if not previous:
            return
        with self._confirm_lock:
            self._confirmed = False
            self._reverted = False
        self._arm_watchdog(previous)

        answer = False
        try:
            answer = bool(self.confirm(CONFIRM_SECONDS))
        except Exception as e:
            config.write_error("engine/confirm", e)
            self.log("حصل خطأ في تأكيد الدقة: %s — برجع للوضع القديم" % e, "err")

        if answer:
            with self._confirm_lock:
                self._confirmed = True
            self.log("اتأكدت الدقة %dx%d @ %dfps ✔" % (width, height, fps), "ok")
        else:
            self._revert_previous(previous)

    def _arm_watchdog(self, previous):
        """thread مستقل: بيفضل شغال حتى لو الواجهة اتهنجت في نداء شاشة."""
        def loop():
            deadline = time.time() + CONFIRM_SECONDS
            while time.time() < deadline:
                if self._confirmed or self.closing:
                    return
                time.sleep(0.2)
            if self._confirmed or self.closing:
                return
            self.log("مفيش تأكيد خلال %d ثانية — برجع للوضع القديم" % CONFIRM_SECONDS, "err")
            self._revert_previous(previous)

        threading.Thread(target=loop, daemon=True).start()

    def _revert_previous(self, previous):
        """بيرجع الوضع القديم مرة واحدة بس، مهما اتنادى من أكتر من مكان."""
        with self._confirm_lock:
            if self._confirmed or self._reverted:
                return
            self._reverted = True
        hz = previous[2] if len(previous) > 2 else 0
        try:
            ok = pubg_res.set_mode(previous[0], previous[1], hz)
            self.log("رجعت للوضع القديم لوحدي (%dx%d @ %d)" % (previous[0], previous[1], hz),
                     "ok" if ok else "err")
        except Exception as e:
            config.write_error("engine/revert", e)
            self.log("مقدرتش أرجع الوضع القديم: %s" % e, "err")
        backup = self.settings.get("scaling_backup") or {}
        if backup:
            pubg_res.restore_scaling(backup)
            self.settings["scaling_backup"] = {}
        self.save()

    def restore_screen(self, silent=False):
        """بيرجع دقة الشاشة والتمديد الأصليين."""
        self._watch_gen += 1
        base = None
        if self.settings.get("base_width"):
            base = (self.settings["base_width"], self.settings["base_height"],
                    self.settings.get("base_hz") or 0)
        if base:
            pubg_res.set_mode(*base)
        backup = self.settings.get("scaling_backup") or {}
        if backup:
            pubg_res.restore_scaling(backup)
            self.settings["scaling_backup"] = {}
        self.settings["last_screen"] = None
        self.save()
        self.log("رجعت المنظور الأساسي %s" % ("%dx%d" % base[:2] if base else ""),
                 "ok" if base else "info")

    def _start_watch(self):
        """مراقب: لما اللعبة تتقفل، الشاشة ترجع زي ما كانت."""
        if not self.settings.get("last_screen"):
            return                                   # مفيش حاجة اتغيرت نرجّعها
        self._watch_gen += 1
        generation = self._watch_gen

        def loop():
            seen, missing, started = False, 0, time.time()
            time.sleep(4)
            while generation == self._watch_gen and not self.closing:
                if pubg_res.game_running():
                    seen, missing = True, 0
                elif seen:
                    missing += 1
                    if missing >= 3:
                        self.restore_screen(silent=True)
                        return
                elif time.time() - started > 240:
                    return
                time.sleep(3)

        threading.Thread(target=loop, daemon=True).start()

    # ============================================================ فتح الحساب
    def open_account(self, account_id=None):
        """زرار «افتح ايميل ببجي»: بيحجز حساب ويسجل الدخول بيه."""
        if self.account:
            self.log("في حساب مفتوح بالفعل: %s" % self.account.get("email", ""), "err")
            return False
        return self._run_bg(lambda: self._open_account_reported(account_id))

    def _open_account_reported(self, account_id):
        """نفس خطوات الفتح، وأي خطأ بيوصل للبابل اللي فوق."""
        try:
            self._open_account_job(account_id)
        except Exception as e:
            self.on_progress("error", "الحساب ما اتفتحش: %s" % e)
            raise

    def _open_account_job(self, account_id=None):
        sb = self.client()
        self.log("بتأكد إن المحاكي جاهز ...")
        self._ensure_emulator()

        self.log("بحجز حساب من المخزن ...")
        try:
            if account_id is None:
                account = sb.claim(config.station_name())
            else:
                account = sb.claim_id(account_id, config.station_name())
        except SupabaseError as e:
            config.write_error("supabase-claim", e)
            raise UserError("مقدرتش أحجز حساب: %s" % e)
        if not account:
            raise UserError("لقد نفذت الحسابات" if account_id is None
                            else "الحساب ده اتفتح على جهاز تاني أو مش متاح - اختار غيره")

        self.account = account
        self.on_state(self.account, self.busy)
        self.log("اتحجز الحساب: %s" % account.get("email", ""), "ok")
        self._start_heartbeat(sb, account)

        signed_in = False
        try:
            signed_in = adb.sign_in(account.get("email", ""), account.get("password", ""),
                                    self.log, lambda: self.closing or self.account is not account)
        except Exception as e:
            config.write_error("adb/sign-in", e)
            self.log("مشكلة في تسجيل الدخول: %s" % e, "err")
        if signed_in:
            self.log("الحساب جاهز: %s" % account.get("email", ""), "ok")
            self.on_progress("ok", "الحساب جاهز ✔  %s" % account.get("email", ""))
        else:
            # سطر الفشل بس - مفيش «الحساب جاهز» لما الخطوات ما كملتش
            self.on_progress("error", "تسجيل الدخول ما كملش - دوس هنا للتفاصيل")
            self.log("تسجيل الدخول ما كملش: %s - الحساب محجوز، اقفله وافتحه تاني"
                     % account.get("email", ""), "err")

    def _ensure_emulator(self):
        """المحاكي جاهز لـ adb؟ من هنا مبنفتحش اللعبة ومبنقفلهاش خالص.

        «فتح حساب» مش من حقه يقفل اللعبة أو يفتحها: لو المحاكي شغال بنستنى adb
        يشوفه، ولو مش شغال بنقول للزبون يفتحها بنفسه من «العب».
        """
        if adb.emulator_booted():
            return True
        if pubg_res.game_running():
            self.log("المحاكي شغال، بستنى adb يشوفه ...")
            if adb.wait_for_emulator(120, self.log, lambda: self.closing):
                time.sleep(EMULATOR_SETTLE)
                return True
            raise UserError("المحاكي شغال بس adb مش شايفه - تأكد إن adb.exe "
                            "في فولدر tools جانب البرنامج.")
        raise UserError("اللعبة مش شغالة. افتحها الأول من «العب» وبعدين افتح الحساب.")

    def _start_heartbeat(self, sb, account):
        """كل دقيقة بنقول للقاعدة إن الحساب لسه معانا."""
        self._hb_stop.clear()
        stop = self._hb_stop

        def loop():
            while not stop.wait(HEARTBEAT_SECONDS):
                if self.account is not account:
                    return
                ok = False
                for _ in range(3):
                    try:
                        if not sb.heartbeat(account["id"], config.station_name()):
                            if self.account is account and not stop.is_set():
                                self.account = None
                                self.on_state(None, self.busy)
                                self.log("الحساب ده مبقاش محجوز للجهاز. دوس «افتح ايميل ببجي» تاني", "err")
                            return
                        ok = True
                        break
                    except Exception as e:
                        config.write_error("supabase-heartbeat", e)
                        time.sleep(5)
                if not ok:
                    self.log("تحذير: الاتصال بالقاعدة واقف. الحساب هيتحرر بعد 3 دقايق", "err")

        threading.Thread(target=loop, daemon=True).start()

    def close_account(self, wait=False):
        """بيقفل الحساب ويرجعه للمخزن."""
        account = self.account
        if not account or self._sb is None:
            return False
        self._hb_stop.set()
        self.account = None
        self.on_state(None, self.busy)

        def job():
            try:
                self._sb.release(account["id"], config.station_name())
                self.log("اتقفل الحساب: %s" % account.get("email", ""), "ok")
            except Exception as e:
                config.write_error("supabase-release", e)
                self.log("مشكلة في قفل الحساب (هيتحرر لوحده بعد 3 دقايق): %s" % e, "err")

        if wait:
            job()
        else:
            threading.Thread(target=job, daemon=True).start()
        return True

    # ============================================================ قفل البرنامج
    def shutdown(self):
        """لما البرنامج يتقفل: رجّع الحساب ورجّع الشاشة."""
        self.closing = True
        self._watch_gen += 1
        try:
            self.close_account(wait=True)
        except Exception as e:
            config.write_error("engine/shutdown", e)
        if self.settings.get("last_screen") or self.settings.get("scaling_backup"):
            try:
                self.restore_screen(silent=True)
            except Exception as e:
                config.write_error("engine/restore", e)
