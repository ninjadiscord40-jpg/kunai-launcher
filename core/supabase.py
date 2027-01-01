# -*- coding: utf-8 -*-
"""
حالة الحسابات في Supabase (نفس مشروع AccPubg، نفس الجداول والدوال).

اللي بيتعمل هنا بس: مين فاضي ومين مفتوح على محطة إيه.
  claim_account     حجز حساب فاضي للجهاز
  heartbeat         «أنا لسه شغال» كل دقيقة
  release_account   تحرير الحساب
  list_accounts     كل الحسابات وحالتها (دالة زيادة في supabase_extra.sql)
  add_account / update_account / delete_account   إدارة الحسابات (نفس الملف)

من غير أي مكتبة خارجية: urllib بس.
"""

# كل دي مستوردة فوق بالاسم عشان PyInstaller يشوفها وهي بيبني الـ exe.
# أي import جوه دالة أو thread بيتفوت وقت البناء، وبعدين الـ exe بيفشل وقت الطلب
# بـ FileNotFoundError على base_library.zip - وده اللي حصل على المحطة.
import base64
import email
import email.parser
import email.utils
import http.client
import json
import socket
import ssl
import urllib.error
import urllib.request


class SupabaseError(Exception):
    """خطأ مفهوم نعرضه للمستخدم بنفس نصه."""


class Supabase:
    def __init__(self, url, anon_key, cafe_key, timeout=15):
        self.base = str(url or "").strip().rstrip("/")
        self.anon = str(anon_key or "").strip()
        self.cafe = str(cafe_key or "").strip()
        self.timeout = timeout

    # ------------------------------------------------------------ REST
    def _rpc(self, fn, payload):
        if not self.base.startswith("http"):
            raise SupabaseError("رابط Supabase غلط أو فاضي")
        headers = {"apikey": self.anon, "Content-Type": "application/json"}
        if self.anon.startswith("eyJ"):                 # مفاتيح JWT القديمة بس
            headers["Authorization"] = "Bearer " + self.anon
        req = urllib.request.Request(
            "%s/rest/v1/rpc/%s" % (self.base, fn),
            data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read().decode("utf-8", "replace").strip()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                msg = json.loads(body).get("message") or body
            except Exception:
                msg = body or str(e)
            low = str(msg).lower()
            if "invalid cafe key" in low or "invalid key" in low:
                raise SupabaseError("CAFE_KEY مش مطابق للكلمة اللي في قاعدة البيانات")
            if "invalid api key" in low or ("jwt" in low and "invalid" in low):
                raise SupabaseError("SUPABASE_ANON_KEY مش مقبول من القاعدة — راجع المفتاح")
            if "pgrst202" in body.lower() or "could not find the function" in low:
                raise SupabaseError(
                    "الدالة %s مش موجودة في القاعدة - شغّل accounts_sql.sql مرة واحدة" % fn)
            raise SupabaseError("القاعدة رفضت %s: %s" % (fn, msg))
        except (urllib.error.URLError, socket.timeout, OSError) as e:
            raise SupabaseError("مفيش اتصال بالقاعدة في %s (%s)"
                                % (fn, getattr(e, "reason", e) or type(e).__name__))
        return json.loads(raw) if raw else None

    # ------------------------------------------------------------ حالة الحسابات
    def claim(self, station):
        """بيحجز حساب فاضي. بيرجع dict الحساب، أو None لو المخزن فاضي."""
        rows = self._rpc("claim_account", {"p_station": station, "p_key": self.cafe}) or []
        if isinstance(rows, dict):
            rows = [rows]
        return rows[0] if rows else None

    def claim_id(self, account_id, station):
        """بيحجز حساب معيّن. None لو حد تاني سبق أو الحساب موقوف."""
        rows = self._rpc("claim_account_by_id", {"p_id": account_id, "p_station": station,
                                                 "p_key": self.cafe}) or []
        if isinstance(rows, dict):
            rows = [rows]
        return rows[0] if rows else None

    def heartbeat(self, account_id, station):
        """False لو الحساب مبقاش بتاع الجهاز ده."""
        return self._rpc("heartbeat", {"p_id": account_id, "p_station": station,
                                       "p_key": self.cafe}) is True

    def release(self, account_id, station):
        """بيرجع الحساب للمخزن."""
        self._rpc("release_account", {"p_id": account_id, "p_station": station,
                                      "p_key": self.cafe})

    def list_accounts(self):
        """كل الحسابات: id, email, status (available / in_use), station, last_heartbeat."""
        rows = self._rpc("list_accounts", {"p_key": self.cafe}) or []
        if isinstance(rows, dict):
            rows = [rows]
        return rows

    def add_account(self, email, password):
        """بيضيف حساب للمخزن. بيرجع id."""
        return self._rpc("add_account", {"p_email": email, "p_password": password,
                                         "p_key": self.cafe})

    def update_account(self, account_id, email, password):
        """بيعدّل إيميل/باسورد حساب."""
        return self._rpc("update_account", {"p_id": account_id, "p_email": email,
                                            "p_password": password, "p_key": self.cafe})

    def delete_account(self, account_id):
        """بيحذف حساب من المخزن."""
        return self._rpc("delete_account", {"p_id": account_id, "p_key": self.cafe})

    def ping(self):
        """بيتأكد إن الرابط والمفاتيح شغالين من غير ما يحجز حساب."""
        self._rpc("heartbeat", {"p_id": 0, "p_station": "key-test", "p_key": self.cafe})
        return True
