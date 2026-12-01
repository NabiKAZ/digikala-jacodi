"""کلاینت HTTP برای prize-catcher دیجی‌کالا (مطابق HAR jacodi)."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import requests

BASE = "https://api.digikala.com"
PC = "/prize-catcher/api/v1"

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"


class ApiError(Exception):
    pass


# --------------------------------------------------------------- مدل پاسخ
@dataclass
class ClaimResult:
    ok: bool
    status_code: int = 0
    data: Optional[dict] = None          # بدنه‌ی موفق 201
    err_code: str = ""                   # مثل HOURLY_LIMIT_REACHED
    err_message: str = ""
    resets_at: str = ""                  # ISO UTC از details.resets_at
    request_code: str = ""               # کد نرمال‌شده‌ی ارسالی

    @property
    def prize(self) -> dict:
        return (self.data or {}).get("prize") or {}

    @property
    def claim_id(self) -> str:
        return str((self.data or {}).get("claim_id") or "")

    @property
    def hunt(self) -> dict:
        return (self.data or {}).get("hunt") or {}


# ------------------------------------------------------------ نرمال‌سازی
def normalize_code(raw: str) -> str:
    """معادل تابع At() خود سایت: ارقام فارسی/عربی→لاتین، حذف نویسه‌های اضافه،
    حروف ASCII بزرگ. این همان چیزی است که وب به سرور می‌فرستد."""
    out = []
    for ch in (raw or "").strip():
        if "۰" <= ch <= "۹":
            out.append(chr(ord(ch) - ord("۰") + ord("0")))
        elif "٠" <= ch <= "٩":
            out.append(chr(ord(ch) - ord("٠") + ord("0")))
        elif ch.isalnum() or ch == "_":
            out.append(ch)
        # بقیه (فاصله، خط تیره، ZWNJ و ...) حذف می‌شوند مثل kt regex سایت
    return "".join(out).upper()


def fold_ar(text: str) -> str:
    """یکسان‌سازی عربی/فارسی برای تطبیق کلیدواژه‌ها."""
    t = (text or "").replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه")
    return t.lower().strip()


# ---------------------------------------------------------------- global
_SESSION_POOL: Dict[str, requests.Session] = {}
_POOL_LOCK = __import__("threading").Lock()


def _session(account_name: str, cookie: str, ua: str, proxy: str) -> requests.Session:
    with _POOL_LOCK:
        s = _SESSION_POOL.get(account_name)
        if s is None:
            s = requests.Session()
            if proxy:
                s.proxies = {"http": proxy, "https": proxy}
            _SESSION_POOL[account_name] = s
        s.headers.update({
            "User-Agent": ua,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": "https://www.digikala.com",
            "Referer": "https://www.digikala.com/",
            "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8",
            "Cookie": cookie,
        })
        return s


# --------------------------------------------------------------- کلاینت
class DigikalaClient:
    def __init__(self, name: str, cookie: str, ua: str, proxy: str = "",
                 timeout: float = 8.0) -> None:
        self.name = name
        self.timeout = timeout
        self.session = _session(name, cookie, ua, proxy)

    # ----------------------------------------------------------_low level
    def _request(self, method: str, path: str, body: Optional[dict] = None
                 ) -> Tuple[int, Any]:
        url = BASE + path
        last_exc: Optional[Exception] = None
        for attempt in range(3):
            try:
                r = self.session.request(
                    method, url,
                    json=body if body is not None else None,
                    timeout=self.timeout,
                )
                return r.status_code, self._parse(r)
            except (requests.ConnectionError, requests.Timeout) as e:
                last_exc = e
                time.sleep(0.6 * (attempt + 1))
        raise ApiError(f"خطای شبکه پس از ۳ تلاش: {last_exc}")

    @staticmethod
    def _parse(r: requests.Response) -> Any:
        try:
            return r.json()
        except ValueError:
            return {"raw": r.text[:200]}

    @staticmethod
    def extract_error(status: int, payload: Any) -> Tuple[str, str, str]:
        """(err_code, message, resets_at) از پاکت خطای دیجی‌کالا."""
        err = {}
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            err = payload["error"]
        code = str(err.get("code") or "")
        message = str(err.get("message") or "")
        details = err.get("details") or {}
        resets = ""
        if isinstance(details, dict):
            resets = str(details.get("resets_at") or "")
        if not code:
            code = {
                400: "INVALID_CODE",
                401: "UNAUTHENTICATED",
                403: "RATE_LIMITED",
                404: "NO_PRIZE",
                409: "CAMPAIGN_INACTIVE",
                429: "RATE_LIMITED",
                500: "SERVER_ERROR",
            }.get(status, f"HTTP_{status}")
        return code, message, resets

    # ----------------------------------------------------------- endpoints
    def whoami(self) -> Optional[dict]:
        """GET /account/v1/user/profile/info/ — اطلاعات پروفایل و اعتبار کوکی."""
        try:
            status, payload = self._request(
                "GET", "/account/v1/user/profile/info/")
            if status == 200 and isinstance(payload, dict):
                data = payload.get("data")
                if not isinstance(data, dict):
                    data = payload
                return {
                    "first_name": data.get("first_name") or "",
                    "last_name": data.get("last_name") or "",
                    "phone_number": data.get("phone_number") or data.get("phone") or "",
                }
            return None
        except ApiError:
            return None

    def widget(self) -> Tuple[Optional[dict], str]:
        """GET /widget/me → (payload یا None, err_code_or_empty)"""
        try:
            status, payload = self._request("GET", PC + "/widget/me")
        except ApiError as e:
            return None, f"NETWORK: {e}"
        if status == 200 and isinstance(payload, dict):
            return payload, ""
        code, _, _ = self.extract_error(status, payload)
        return None, code

    def gift_cards(self) -> Tuple[Optional[List[dict]], str]:
        """GET همه‌ی کارت‌های هدیه‌ی دریافت‌شده با پیمایش صفحه‌ها."""
        cards: List[dict] = []
        page = 1
        while True:
            try:
                status, payload = self._request(
                    "GET", f"/v1/profile/gift-card/?activeTab=received&page={page}")
            except ApiError as e:
                return None, f"NETWORK: {e}"
            if status != 200 or not isinstance(payload, dict):
                code, _, _ = self.extract_error(status, payload)
                return None, code

            data = payload.get("data")
            if not isinstance(data, dict) or not isinstance(data.get("gift_cards"), list):
                return None, "INVALID_RESPONSE"
            cards.extend(card for card in data["gift_cards"] if isinstance(card, dict))

            pager = data.get("pager") or {}
            try:
                total_pages = max(page, int(pager.get("total_pages") or page))
            except (AttributeError, TypeError, ValueError):
                return None, "INVALID_RESPONSE"
            if page >= total_pages:
                return cards, ""
            page += 1

    def mergeable_gift_cards(self) -> Tuple[Optional[List[Any]], str]:
        """GET شناسه‌های کارت‌های هدیه‌ی قابل ادغام."""
        try:
            status, payload = self._request(
                "GET", "/non-inventory/v1/gift-cards/mergeable/")
        except ApiError as e:
            return None, f"NETWORK: {e}"
        if status == 200 and isinstance(payload, list):
            return payload, ""
        code, _, _ = self.extract_error(status, payload)
        return None, code

    def add_gift_card(self, serial: str) -> Tuple[bool, str]:
        """POST /v1/gift-card/add/ با شماره‌سریال کارت هدیه."""
        serial = (serial or "").strip()
        if not serial:
            return False, "شماره‌سریال کارت خالی است"
        try:
            status, payload = self._request(
                "POST", "/v1/gift-card/add/", {"serial": serial})
        except ApiError as e:
            return False, f"NETWORK: {e}"
        if status in (200, 201, 204):
            return True, ""

        code, message, _ = self.extract_error(status, payload)
        if not message and isinstance(payload, dict):
            message = str(payload.get("message") or "")
        return False, message or code

    def submit(self, code_raw: str) -> ClaimResult:
        """POST /claims با {"code": <نرمال‌شده>}"""
        code = normalize_code(code_raw)
        if not code:
            return ClaimResult(ok=False, err_code="EMPTY_CODE",
                               err_message="کد خالی است", request_code=code)
        try:
            status, payload = self._request("POST", PC + "/claims", {"code": code})
        except ApiError as e:
            return ClaimResult(ok=False, err_code="NETWORK",
                               err_message=str(e), request_code=code)
        if status == 201 and isinstance(payload, dict):
            return ClaimResult(ok=True, status_code=201, data=payload,
                               request_code=code)
        ec, msg, resets = self.extract_error(status, payload)
        return ClaimResult(ok=False, status_code=status, err_code=ec,
                           err_message=msg, resets_at=resets, request_code=code)

    def accept(self, claim_id: str) -> ClaimResult:
        """POST /claims/{id}/accept → کد ووچر و انقضا"""
        try:
            status, payload = self._request(
                "POST", f"{PC}/claims/{claim_id}/accept", {})
        except ApiError as e:
            return ClaimResult(ok=False, err_code="NETWORK", err_message=str(e))
        if status in (200, 201) and isinstance(payload, dict):
            return ClaimResult(ok=True, status_code=status, data=payload)
        ec, msg, resets = self.extract_error(status, payload)
        return ClaimResult(ok=False, status_code=status, err_code=ec,
                           err_message=msg, resets_at=resets)

    def dismiss(self, claim_id: str) -> bool:
        """POST /claims/{id}/dismiss → True یعنی آفر رد شد"""
        try:
            status, _ = self._request("POST", f"{PC}/claims/{claim_id}/dismiss", {})
            return status in (200, 201, 204)
        except ApiError:
            return False
