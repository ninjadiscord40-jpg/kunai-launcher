# -*- coding: utf-8 -*-
"""
منطق اللانشر (من غير أي واجهة): تفعيل الشاشة + فتح الحساب.
الواجهة بتبعتله callbacks، وهو بيشتغل في threads عشان الشاشة متهنجش.
"""
import os
import subprocess
import threading
import time

import account_tools as acc
import display_tools as dt
from config import DEFAULT_GAME_EXE, keys_ready, save_cfg, write_error

EMULATOR_SETTLE = 12          # ثواني زيادة بعد ما المحاكي يجهز قبل أول ضغطة


class UserError(Exception):
    """خطأ مفهوم نعرضه للمستخدم بنفس نصه."""


def same_ratio(a, b):
    """نفس النسبة (16:9 مثلاً) بغض النظر عن اتجاه الشاشة."""
    ra = max(a) / max(1, min(a))
    rb = max(b) / max(1, min(b))
    return abs(ra - rb) < 0.03


class Engine:
    """
    callbacks:
      log(text, kind)            kind: info / ok / err
      ask(title, body, ok_text)  بتوقف الـ thread لحد ما المستخدم يرد، وبترجع True/False
      account_changed(account, pool_empty)
      busy_changed(busy)
      minimize() / restore_window()
      open_settings()            بيفتح الإعدادات (لما المفاتيح ناقصة)
      screen_changed()           لتحديث سطر الدقة الحالية
    """

    def __init__(self, cfg, log, ask, account_changed, busy_changed,
                 minimize, restore_window, open_settings, screen_changed):
        self.cfg = cfg
        self.log = log
        self.ask = ask
        self.account_changed = account_changed
        self.busy_changed = busy_changed
        self.minimize = minimize
        self.restore_window = restore_window
        self.open_settings = open_settings
        self.screen_changed = screen_changed

        self.busy = False
        self.closing = False
        self.account = None
        self.sb = None
        self._watch_gen = 0
        self._hb_stop = threading.Event()
        self._lock = threading.Lock()

    # ------------------------------------------------------------ helpers
    def game_exe(self):
        exe = (self.cfg.get("exe") or "").strip().strip('"')
        return exe or dt.find_game(DEFAULT_GAME_EXE)

    def required_size(self):
        return int(self.cfg.get("account_w") or 1280), int(self.cfg.get("account_h") or 720)

    def _run_bg(self, target):
        """بيشغّل العملية في thread ويقفل زرار الشغل لحد ما تخلص."""
        def runner():
            try:
                target()
            except UserError as e:
                self.log(str(e), "err")
            except Exception as e:                      # أي خطأ تاني يتسجل ويتعرض
                write_error("engine", e)
                self.log("حصلت مشكلة: %s" % e, "err")
            finally:
                self._set_busy(False)
        with self._lock:
            if self.busy:
                return False
            self.busy = True
        self.busy_changed(True)
        threading.Thread(target=runner, daemon=True).start()
        return True

    def _set_busy(self, b):
        self.busy = b
        self.busy_changed(b)

    # ------------------------------------------------------------ تفعيل الشاشة
    def activate(self, w, h, hz=0):
        """زرار «تفعيل»: بيغيّر الشاشة واللعبة ويفتح اللعبة."""
        if not (320 <= w <= 7680 and 240 <= h <= 4320):
            self.log("الدقة غريبة، راجع الطول والعرض", "err")
            return False
        if hz and not 30 <= hz <= 360:
            self.log("معدل التحديث لازم يكون بين 30 و360 فريم", "err")
            return False
        self.cfg["w"], self.cfg["h"] = w, h
        self.cfg["hz"] = hz or self.cfg.get("hz", 60)
        save_cfg(self.cfg)
        return self._run_bg(lambda: self._activate_job(w, h, hz))

    def launch_game_without_resolution(self):
        """يفتح GameLoop مباشرة بدون تغيير دقة الشاشة أو إعدادات المنظور."""
        return self._run_bg(self._launch_game_without_resolution_job)

    def _launch_game_without_resolution_job(self):
        exe = self.game_exe()
        if not os.path.isfile(exe):
            self.open_settings()
            raise UserError("مسار اللعبة مش موجود: %s — حدده من الإعدادات" % exe)
        if dt.game_running():
            self.log("اللعبة مفتوحة بالفعل.", "info")
            return
        self.log("بشغّل اللعبة بدون تغيير الدقة أو إعدادات المنظور ...", "info")
        try:
            subprocess.Popen([exe], cwd=os.path.dirname(exe))
        except OSError as e:
            raise UserError("ما قدرتش أشغّل اللعبة: %s" % e)
        self.log("تم تشغيل اللعبة بدون تغيير إعدادات الشاشة ✔", "ok")

    def _activate_job(self, w, h, hz=None):
        self.apply_screen(w, h, hz)
        self.minimize()

    def apply_screen(self, w, h, hz=None):
        """يقفل اللعبة لو شغالة، يغيّر الدقة والتمديد، يكتب الدقة في GameLoop، ويفتح اللعبة."""
        cfg = self.cfg
        exe = self.game_exe()
        if not os.path.isfile(exe):
            self.open_settings()
            raise UserError("مسار اللعبة مش موجود: %s — حدده من الإعدادات" % exe)

        # 1) اقفل اللعبة لو شغالة (بتكتب الريجستري تاني وهي بتقفل)
        if dt.game_running():
            if not self.ask("اللعبة شغالة", "هقفل اللعبة وأفتحها تاني بالدقة الجديدة. تمام؟", "اقفلها وكمّل"):
                raise UserError("اتلغى")
            self.log("بقفل اللعبة ...", "info")
            dt.kill_game()
            time.sleep(3)

        # 2) احفظ الدقة الأصلية (مرة واحدة)
        cur = dt.current_mode()
        if cur and list(cur[:2]) != cfg.get("last_applied"):
            cfg["orig"] = list(cur)
        hz = int(hz or (cur[2] if cur else 60) or 60)
        cfg["hz"] = hz

        # 3) تمديد الصورة على الشاشة كلها
        self.log("بظبط التمديد ...", "info")
        n = dt.set_scaling(3, cfg.setdefault("scaling_orig", {}))
        if n == 0:
            self.log("ما لقيتش إعدادات Scaling — ممكن تظبطها من لوحة نيفيديا (Full-screen).", "info")

        # 4) دقة ويندوز: إن لم تكن موجودة، أنشئها من تعريف NVIDIA ثم أعد تعداد الأوضاع.
        nv_msg = ""
        modes = dt.list_modes()
        if not any(m[0] == w and m[1] == h for m in modes):
            self.log("الدقة %dx%d غير مسجلة. أحاول إنشاءها تلقائيًا ..." % (w, h), "info")
            ok, nv_msg = dt.nv_create_custom_resolution(w, h, hz or 60)
            cfg["nv_log"] = nv_msg
            save_cfg(cfg)
            if ok:
                # تعريف NVIDIA يحفظ الوضع أولًا، ثم يحتاج Windows لحظة لإعادة تعداد الأوضاع.
                for _ in range(30):
                    time.sleep(0.5)
                    modes = dt.list_modes()
                    if any(m[0] == w and m[1] == h for m in modes):
                        break
                if any(m[0] == w and m[1] == h for m in modes):
                    self.log("تم تسجيل الدقة المخصصة بنجاح ✔", "ok")
                else:
                    self.log("حُفظت الدقة في تعريف NVIDIA؛ أحاول تطبيقها مباشرة ...", "info")
            else:
                self.log("لم ينجح إنشاء الدقة تلقائيًا: %s" % nv_msg, "err")

        self.log("أحاول تطبيق %dx%d @ %dHz ..." % (w, h, hz), "info")
        applied = False
        for _ in range(4):
            if dt.set_mode(w, h, hz):
                applied = True
                break
            time.sleep(0.75)
        if not applied:
            save_cfg(cfg)
            near = [m for m in sorted({(a, b) for a, b, _ in dt.list_modes()}) if m[0] == w or m[1] == h][:8]
            reason = nv_msg or "تعريف الشاشة لم يقبل الدقة المطلوبة."
            raise UserError(
                "تعذر تطبيق %dx%d @ %dHz.\n\n"
                "سبب إنشاء الدقة: %s\n"
                "دقات قريبة يدعمها Windows: %s\n\n"
                "قد تكون الدقة أعلى من قدرة الشاشة/التوصيل أو أن تعريف كرت الشاشة لا يدعم إنشاءها."
                % (w, h, hz, reason, near or "غير متاحة"))
        cfg["last_applied"] = [w, h]

        # 5) نفس الدقة جوه GameLoop (المنظور جوه اللعبة)
        try:
            dt.write_gameloop_res(w, h)
        except OSError as e:
            raise UserError("ما قدرتش أكتب إعدادات اللعبة في الريجستري: %s" % e)
        save_cfg(cfg)
        self.screen_changed()

        # 6) شغّل اللعبة وراقبها
        self.log("بشغّل اللعبة ...", "info")
        try:
            subprocess.Popen([exe], cwd=os.path.dirname(exe))
        except OSError as e:
            raise UserError("ما قدرتش أشغّل اللعبة: %s" % e)
        self.log("تم ✔  %dx%d — اللعبة بتفتح" % (w, h), "ok")
        self._start_watch()

    # ------------------------------------------------------------ مراقبة اللعبة
    def _start_watch(self):
        self._watch_gen += 1
        gen = self._watch_gen

        def loop():
            seen, miss, t0 = False, 0, time.time()
            time.sleep(4)
            while gen == self._watch_gen and not self.closing:
                running = dt.game_running()
                if running:
                    seen, miss = True, 0
                elif seen:
                    miss += 1
                    if miss >= 3:
                        self.restore_screen(silent=True)
                        return
                elif time.time() - t0 > 240:
                    return
                time.sleep(3)
        threading.Thread(target=loop, daemon=True).start()

    def resume_watch(self):
        """لو اللانشر اتفتح تاني (بعد تحديث مثلاً) والدقة متغيرة، كمّل مراقبة اللعبة عشان الدقة ترجع."""
        if self.cfg.get("last_applied"):
            self._start_watch()

    def restore_screen(self, silent=False):
        """يرجّع دقة الشاشة والتمديد الأصليين."""
        self._watch_gen += 1
        orig = self.cfg.get("orig")
        if orig:
            dt.set_mode(orig[0], orig[1], orig[2])
        backup = self.cfg.get("scaling_orig")
        if backup:
            dt.restore_scaling(backup)
            self.cfg["scaling_orig"] = {}
        self.cfg.pop("last_applied", None)
        save_cfg(self.cfg)
        self.screen_changed()
        self.log("اتـرجّعت الدقة الأصلية ✔" if orig else "مفيش دقة محفوظة أرجعلها.",
                 "ok" if orig else "info")
        if not silent:
            self.restore_window()

    # ------------------------------------------------------------ فتح الحساب
    def make_client(self):
        return acc.Supabase(self.cfg["supabase_url"], self.cfg["anon_key"], self.cfg["cafe_key"])

    def request_account(self):
        """زرار «عاوز حساب؟»."""
        if self.account:
            return False
        if not keys_ready(self.cfg):
            self.log("لازم تكتب المفاتيح الأول من الإعدادات", "err")
            self.open_settings()
            return False
        return self._run_bg(self._account_job)

    def _account_job(self):
        sb = self.make_client()
        self.sb = sb
        self.account_changed(None, False)

        # 1) تأكد إن حجم الشاشة هو المطلوب، ولو مختلف غيّره وحاول تاني
        if not self._ensure_ready():
            return

        # 2) احجز الحساب
        self.log("بحجز حساب من المخزون ...", "info")
        try:
            account = sb.claim_account(acc.STATION)
        except acc.SupabaseError as e:
            write_error("supabase-claim", e)
            msg = "الكلمة السرية مش صح" if "invalid key" in str(e) else str(e)
            raise UserError("مقدرتش أحجز حساب: %s" % msg)
        if not account:
            self.account_changed(None, True)
            self.log("لقد نفذت الحسابات", "err")
            return

        self.account = account
        self.account_changed(account, False)
        self.log("اتحجز الحساب: %s" % account.get("email", ""), "ok")
        self._start_heartbeat(sb, account)

        # 3) سجّل الدخول في ببجي
        acc.switch_gameloop_account(account.get("email", ""), account.get("password", ""),
                                    lambda m: self.log(m, "info"))
        self.log("الحساب جاهز: %s" % account.get("email", ""), "ok")

    def _ensure_ready(self):
        """يظبط حجم الشاشة المطلوب لفتح الحساب ويستنى المحاكي. بيرجع True لو جاهز."""
        req = self.required_size()
        resized = False
        for _ in range(3):
            cur = dt.current_mode()
            win = tuple(cur[:2]) if cur else None
            booted = acc.emulator_booted()
            emu = acc.get_screen_size(lambda *_: None) if booted else None
            wrong = (win != req) or (emu is not None and not same_ratio(emu, req))
            if wrong:
                if resized:
                    raise UserError("حجم الشاشة لسه مش %dx%d بعد التغيير. راجع الدقة من «تفعيل»." % req)
                if not self.ask(
                        "حجم الشاشة مختلف",
                        "فتح الحساب شغال على حجم %dx%d بس، وحجم الشاشة دلوقتي %s.\n"
                        "هغيّر الحجم للمطلوب وأعيد المحاولة تلقائي." %
                        (req[0], req[1], ("%dx%d" % win) if win else "مش معروف"),
                        "غيّر وكمّل"):
                    raise UserError("اتلغى فتح الحساب")
                resized = True
                self.apply_screen(*req)
                self.log("بستنى المحاكي يجهز ...", "info")
                if not acc.wait_for_emulator(180, lambda m: self.log(m, "err"), lambda: self.closing):
                    raise UserError("المحاكي ما جهزش. افتح اللعبة وجرّب تاني.")
                self.log("المحاكي جهز، بكمّل ...", "info")
                time.sleep(EMULATOR_SETTLE)
                continue                                  # المحاولة التانية: اتأكد من الحجم تاني
            if not booted:
                exe = self.game_exe()
                if not os.path.isfile(exe):
                    self.open_settings()
                    raise UserError("مسار اللعبة مش موجود: %s — حدده من الإعدادات" % exe)
                self.log("بشغّل اللعبة ...", "info")
                subprocess.Popen([exe], cwd=os.path.dirname(exe))
                self._start_watch()
                if not acc.wait_for_emulator(180, lambda m: self.log(m, "err"), lambda: self.closing):
                    raise UserError("المحاكي ما جهزش. افتح اللعبة وجرّب تاني.")
                time.sleep(EMULATOR_SETTLE)
                continue
            return True
        raise UserError("ما قدرتش أجهّز اللعبة لفتح الحساب. جرّب تاني.")

    # ------------------------------------------------------------ heartbeat + تحرير
    def _start_heartbeat(self, sb, account):
        self._hb_stop.clear()
        stop = self._hb_stop

        def loop():
            while not stop.wait(acc_heartbeat_seconds()):
                if self.account is not account:
                    return
                ok = False
                for attempt in range(3):
                    try:
                        if not sb.heartbeat(account["id"], acc.STATION):
                            if self.account is account and not stop.is_set():
                                self.account = None
                                self.account_changed(None, False)
                                self.log("الحساب ده مبقاش محجوز للجهاز. دوس «عاوز حساب؟» تاني", "err")
                            return
                        ok = True
                        break
                    except Exception as e:
                        write_error("supabase-heartbeat", e)
                        time.sleep(5)
                if not ok:
                    self.log("تحذير: الاتصال بالقاعدة واقف. الحساب ممكن يتحرر بعد 3 دقايق", "err")
        threading.Thread(target=loop, daemon=True).start()

    def release(self, wait=False):
        """قفل الحساب وإرجاعه للمخزون."""
        account, sb = self.account, self.sb
        if not account or not sb:
            return
        self._hb_stop.set()
        self.account = None
        self.account_changed(None, False)

        def job():
            try:
                sb.release_account(account["id"], acc.STATION)
                self.log("اتقفل الحساب: %s" % account.get("email", ""), "ok")
            except Exception as e:
                write_error("supabase-release", e)
                self.log("مشكلة في قفل الحساب (هيتحرر لوحده بعد 3 دقايق): %s" % e, "err")
        if wait:
            job()
        else:
            threading.Thread(target=job, daemon=True).start()

    def shutdown(self):
        self.closing = True
        self._watch_gen += 1
        self.release(wait=True)


def acc_heartbeat_seconds():
    return 60
