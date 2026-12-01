"""موتور زمان‌بندی راندهای ساعتی و شلیک موازی کدها بین اکانت‌ها."""
from __future__ import annotations

import json
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from fnmatch import fnmatch
from typing import Dict, List, Optional, Tuple

from config import Config, CodeEntry, parse_note_time
from digikala import ClaimResult, DigikalaClient, fold_ar
from ui import Ui, _FG_BLUE, _FG_CYAN, _FG_GREEN, _FG_MAGENTA, _FG_RED, _FG_YELLOW, _paint
from wins_logger import log_win


def tz_of(cfg: Config) -> timezone:
    return timezone(timedelta(minutes=cfg.settings.timezone_offset_minutes))


def _fmt_resets(iso: str, tz: timezone) -> str:
    """نمایش زمان رِست سمت سرور (ISO/UTC) به وقت ایران."""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(tz).strftime("%H:%M:%S")
    except ValueError:
        return iso


def _parse_utc(iso: str) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _format_remaining(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _format_gift_card_amount(value: object) -> str:
    try:
        amount = Decimal(str(value))
        if not amount.is_finite():
            return "نامشخص"
        toman = amount / Decimal(10)
    except (InvalidOperation, TypeError, ValueError):
        return "نامشخص"
    formatted = format(toman, ",f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    formatted = formatted.replace(",", "٬").replace(".", "٫")
    return formatted.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) + " تومان"


def round_bounds(now_utc: datetime, tz: timezone) -> Tuple[datetime, datetime, datetime]:
    """(شروع راند محلی، پایان پنجره‌ی محلی، اکنون محلی)"""
    local = now_utc.astimezone(tz)
    start = local.replace(minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=1, seconds=20)   # ۲۰ ثانیه لِنگر برای رول‌اُور
    return start, end, local


def match_prize(cfg: Config, title: str, kind: str) -> bool:
    """قانون فیلتر جایزه بر اساس mode و کلیدواژه‌ها."""
    f = cfg.prizes
    if f.mode == "all":
        allowed = True
    elif f.mode == "whitelist":
        allowed = any(fold_ar(k) in fold_ar(title) for k in f.include) if f.include else True
    else:  # blacklist
        allowed = not any(fold_ar(k) in fold_ar(title) for k in f.exclude)
    if kind and kind.lower() in [k.lower() for k in f.exclude_kinds]:
        allowed = False
    return allowed


def codes_for_round(codes: List[CodeEntry]) -> List[CodeEntry]:
    """کدهای فعال این راند (همیشه همه؛ کد غیرفعال حذف می‌شود)."""
    return [c for c in codes if c.enabled]


# ----------------------------------------------------------------- state
class _AccountState:
    def __init__(self, client: DigikalaClient) -> None:
        self.client = client
        self.done = False
        self.verdict = ""          # claimed | skipped | failed | idle
        self.reason = ""
        self.attempts = 0
        self.retry_at: Optional[datetime] = None
        self.last_error = ""
        self.code_idx = 0
        self.code_order: List[CodeEntry] = []
        self.claims: List[dict] = []
        self.session_ok: Optional[bool] = None
        self.display_name = ""


# ---------------------------------------------------------------- engine
class Engine:
    def __init__(self, cfg: Config, ui: Ui,
                 redact_personal: bool = False) -> None:
        self.cfg = cfg
        self.ui = ui
        self.redact_personal = redact_personal
        self.tz = tz_of(cfg)
        self.clients: Dict[str, DigikalaClient] = {}
        for a in cfg.accounts:
            if not a.enabled:
                continue
            self.clients[a.name] = DigikalaClient(
                a.name, a.cookie, cfg.settings.user_agent,
                cfg.settings.proxy, cfg.settings.timeout_sec)
        self._pool = ThreadPoolExecutor(max_workers=max(
            1, min(cfg.settings.concurrency, max(1, len(self.clients)))))
        self._states: Dict[str, _AccountState] = {}
        self._window_end: Optional[datetime] = None
        self._account_widgets: Dict[str, dict] = {}
        self._hourly_resets: Dict[str, datetime] = {}

    # ------------------------------------------------------------ probing
    def probe(self, account_name: Optional[str] = None) -> bool:
        """بررسی وضعیت همه‌ی اکانت‌ها یا یک اکانت مشخص."""
        if account_name is not None:
            account = next((a for a in self.cfg.accounts if a.name == account_name), None)
            if account is None:
                self.ui.err(f"اکانت «{account_name}» در کانفیگ پیدا نشد")
                return False
            if not account.enabled:
                self.ui.err(f"اکانت «{account_name}» غیرفعال است")
                return False
            clients = {account_name: self.clients[account_name]}
            title = f"وضعیت اکانت {account_name}"
        else:
            clients = self.clients
            title = "بررسی اولیه اکانت‌ها"

        self.ui.section(title, "🕵️")
        futures = {name: self._pool.submit(self._probe_one, client, True)
                   for name, client in clients.items()}
        for index, (name, fut) in enumerate(futures.items()):
            if index:
                self.ui.blank()
            info, w, err, cards, mergeable, cards_err, mergeable_err = fut.result()
            self._update_probe(
                name, info, w, err, display=True, gift_cards=cards,
                mergeable_gift_cards=mergeable, gift_cards_error=cards_err,
                mergeable_error=mergeable_err)
        return True

    def _probe_one(self, client: DigikalaClient, include_gift_cards: bool = False):
        info = client.whoami() or {}
        w, err = client.widget()
        cards = mergeable = None
        cards_err = mergeable_err = ""
        if include_gift_cards:
            cards, cards_err = client.gift_cards()
            mergeable, mergeable_err = client.mergeable_gift_cards()
        return (info if info else None), w, err, cards, mergeable, cards_err, mergeable_err

    def _update_probe(self, name: str, info: Optional[dict],
                      widget: Optional[dict], err: str,
                      display: bool = False,
                      gift_cards: Optional[List[dict]] = None,
                      mergeable_gift_cards: Optional[List[object]] = None,
                      gift_cards_error: str = "",
                      mergeable_error: str = "") -> None:
        st = self._state(name)
        st.session_ok = bool(widget) and not err
        if widget:
            self._account_widgets[name] = widget
        if info:
            first = info.get("first_name") or ""
            last = info.get("last_name") or ""
            st.display_name = f"{first} {last}".strip()

        if not display:
            return

        if st.display_name and self.redact_personal:
            self.ui.ok(f"{name} → [نام و نام‌خانوادگی سانسور شد]", "🟢")
        elif st.display_name:
            self.ui.ok(f"{name} → {st.display_name}", "🟢")
        elif st.session_ok:
            self.ui.ok(f"{name} → وارد شده (بدون نام)", "🟢")
        else:
            msg = "کوکی نامعتبر/منقضی" if err == "UNAUTHENTICATED" else f"خطای {err or 'شبکه'}"
            self.ui.err(f"{name} → {msg}؛ از DevTools کوکی تازه بگیرید", "🔴")

        phone = (info or {}).get("phone_number") or ""
        if phone and self.redact_personal:
            self.ui.kv("  تلفن", "[شماره سانسور شد]")
        elif phone:
            self.ui.kv("  تلفن", phone)

        if widget:
            claims = widget.get("claims_today", 0)
            limit = widget.get("limit", "?")
            remaining = widget.get("remaining")
            remaining_count = self._remaining_claims(name)
            reset_at = _parse_utc(widget.get("resets_at", ""))
            reset_local = _fmt_resets(widget.get("resets_at", ""), self.tz)
            self.ui.kv(
                "  سقف امروز",
                f"{claims}/{limit} • باقی‌مانده {remaining if remaining is not None else '?'}"
                f" • رِست {reset_local} (به وقت ایران)",
            )
            if reset_at:
                eta = _format_remaining((reset_at - datetime.now(timezone.utc)).total_seconds())
                label = "تا تلاش بعدی" if remaining_count == 0 else "تا رِست"
                self.ui.kv(f"  شمارش معکوس {name}", f"{eta} ({label})")

            prizes = widget.get("claimed_prizes") or []
            if prizes:
                self.ui.kv("  جوایز گرفته‌شده", str(len(prizes)))
                for prize in prizes:
                    if not isinstance(prize, dict):
                        continue
                    title = str(prize.get("title") or "جایزه")
                    kind = str(prize.get("kind") or "")
                    accepted = _fmt_resets(str(prize.get("accepted_at") or ""), self.tz)
                    details = f" ({kind})" if kind else ""
                    if accepted:
                        details += f" • دریافت {accepted}"
                    self.ui.info(f"    {title}{details}", "🎁")
            if widget.get("pending_claim_id"):
                self.ui.warn(f"  آفر بازِ قبلی: claim_id={widget['pending_claim_id']}", "⏸️")
            hunts = widget.get("hunts") or []
            if hunts:
                self.ui.kv("  شکارها", json.dumps(hunts, ensure_ascii=False)[:220])

        if gift_cards is not None or gift_cards_error or mergeable_error:
            self._display_gift_cards(
                gift_cards, mergeable_gift_cards, gift_cards_error, mergeable_error)

    def _display_gift_cards(self, gift_cards: Optional[List[dict]],
                            mergeable_gift_cards: Optional[List[object]],
                            gift_cards_error: str, mergeable_error: str) -> None:
        if gift_cards_error:
            self.ui.warn(f"  دریافت گیفت‌کارت‌ها ناموفق بود: {gift_cards_error}", "🎟️")
        if mergeable_error:
            self.ui.warn(
                f"  وضعیت ادغام‌پذیری نامشخص است: {mergeable_error}", "⚠️")
        if gift_cards is None:
            return

        self.ui.kv("  گیفت‌کارت‌ها", str(len(gift_cards)))
        if not gift_cards:
            self.ui.info("  هیچ گیفت‌کارتی یافت نشد", "🎟️")
            return

        mergeable_ids = set()
        for item in mergeable_gift_cards or []:
            if isinstance(item, dict):
                card_id = item.get("id")
                if card_id is None:
                    card_id = item.get("gift_card_id")
            else:
                card_id = item
            if card_id is not None:
                mergeable_ids.add(str(card_id))

        rows = []
        for card in gift_cards:
            card_id = card.get("id")
            remaining_amount = _format_gift_card_amount(card.get("remaining_amount"))
            initial_amount = card.get("initial_amount")
            status = card.get("status_translation") or ""
            if not status:
                status = {
                    "usable": "قابل استفاده",
                    "expired": "منقضی‌شده",
                }.get(str(card.get("status") or ""), "وضعیت نامشخص")
            if card.get("is_merged") is True:
                merge_status = "قبلاً ادغام‌شده"
            elif mergeable_error:
                merge_status = "نامشخص"
            elif card_id is not None and str(card_id) in mergeable_ids:
                merge_status = "قابل ادغام"
            else:
                merge_status = "غیرقابل ادغام"

            remaining_time = card.get("remaining_time")
            if remaining_time:
                remaining_time = str(remaining_time).translate(
                    str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
            rows.append((
                str(card.get("type") or "گیفت‌کارت"),
                str(card_id) if card_id is not None else "نامشخص",
                _format_gift_card_amount(initial_amount)
                if initial_amount is not None else "نامشخص",
                remaining_amount,
                str(status),
                str(remaining_time or "نامشخص"),
                merge_status,
            ))
        self.ui.gift_cards_table(rows)

    def _refresh_accounts(self, names: List[str]) -> None:
        futures = {name: self._pool.submit(self._probe_one, self.clients[name])
                   for name in names if name in self.clients}
        for name, future in futures.items():
            info, widget, err, _, _, _, _ = future.result()
            self._update_probe(name, info, widget, err)

    def _remaining_claims(self, name: str) -> Optional[int]:
        value = self._account_widgets.get(name, {}).get("remaining")
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _next_hourly_fire(self, now_utc: datetime) -> datetime:
        start, window_end, local_now = round_bounds(now_utc, self.tz)
        fire_local = start + timedelta(seconds=self.cfg.settings.round_start_delay_sec)
        if local_now < fire_local and local_now < window_end:
            return fire_local.astimezone(timezone.utc)
        next_fire = start + timedelta(hours=1, seconds=self.cfg.settings.round_start_delay_sec)
        return next_fire.astimezone(timezone.utc)

    def _next_account_fire(self, name: str, now_utc: datetime) -> datetime:
        widget = self._account_widgets.get(name, {})
        remaining = self._remaining_claims(name)
        reset_at = _parse_utc(str(widget.get("resets_at") or ""))
        deadlines = []
        hourly_reset = self._hourly_resets.get(name)
        if hourly_reset and hourly_reset > now_utc:
            deadlines.append(hourly_reset)
        if remaining == 0 and reset_at and reset_at > now_utc:
            deadlines.append(reset_at)
        if deadlines:
            return max(deadlines)
        return self._next_hourly_fire(now_utc)

    def accounts_available_now(self) -> List[str]:
        """اکانت‌هایی که هنوز سهمیه دارند یا زمان رِست‌شان رسیده است."""
        now = datetime.now(timezone.utc)
        available = []
        for name in self.clients:
            if self._remaining_claims(name) != 0:
                available.append(name)
                continue
            reset_at = _parse_utc(
                str(self._account_widgets.get(name, {}).get("resets_at") or ""))
            if reset_at and reset_at <= now:
                available.append(name)
        return available

    # --------------------------------------------------------- wave logic
    def fire_round(self, codes: List[CodeEntry], round_label: str,
                   max_attempts: Optional[int] = None,
                   window_end: Optional[datetime] = None,
                   account_names: Optional[List[str]] = None) -> Dict[str, _AccountState]:
        """یک موج کامل روی همه‌ی اکانت‌ها تا نتیجه‌ی نهایی یا پایان پنجره."""
        selected = account_names if account_names is not None else list(self.clients)
        states = {name: _AccountState(self.clients[name]) for name in selected
                  if name in self.clients}
        if not states:
            return states
        max_att = max_attempts or self.cfg.settings.max_attempts_per_round
        min_iv = self.cfg.settings.attempt_interval_min_sec
        max_iv = self.cfg.settings.attempt_interval_max_sec
        now = datetime.now(timezone.utc)
        if window_end is None:
            _, window_end, _ = round_bounds(now, self.tz)
        self._window_end = window_end

        self.ui.section(f"شلیک راند {round_label}", "🎯")
        self.ui.info(f"کدها: " + " • ".join(
            f"{c.text}{' (' + c.kind + ')' if c.kind != 'auto' else ''}" for c in codes),
            "🧾")

        for st in states.values():
            st.retry_at = now + timedelta(seconds=self.cfg.settings.round_start_delay_sec)
            st.code_order = random.sample(codes, len(codes))

        while True:
            now = datetime.now(timezone.utc)
            if now >= window_end:
                break
            due = [s for s in states.values()
                   if not s.done and s.retry_at and s.retry_at <= now]
            if not due:
                nxt = min((s.retry_at for s in states.values()
                           if s.retry_at and not s.done), default=None)
                if nxt is None:
                    break
                time.sleep(min(1.0, max(0.05, (nxt - now).total_seconds())))
                continue

            futures = {}
            for st in due:
                code = st.code_order[st.code_idx % len(st.code_order)]
                futures[st] = self._pool.submit(self._attempt, st, code, max_att)

            for st, fut in futures.items():
                fut.result()   # همه‌ی خطاها داخل _attempt مدیریت شده‌اند

            if all(s.done for s in states.values()):
                break

        self._summary(states, round_label)
        return states

    # ------------------------------------------------------------- attempt
    def _attempt(self, st: _AccountState, code: CodeEntry, max_att: int) -> None:
        cfg = self.cfg
        st.attempts += 1
        if st.attempts > max_att:
            st.done = True
            st.verdict = "failed"
            last = f" (آخرین خطا: {st.last_error})" if st.last_error else ""
            st.reason = f"تا سقف {max_att} تلاش{last}"
            return
        r: ClaimResult = st.client.submit(code.text)
        ts = datetime.now(self.tz).strftime("%H:%M:%S")
        if r.ok:
            self._on_success(st, r, code, ts)
            return
        ec = r.err_code
        if ec == "HOURLY_LIMIT_REACHED":
            self._on_hourly(st, r, ts)
            return
        if ec in ("DAILY_LIMIT_REACHED", "DAILY_LIMIT"):
            st.done = True
            st.verdict = "failed"
            st.reason = "سقف روزانه‌ی این اکانت پر است"
            self.ui.warn(f"{ts} [{st.client.name}] {{{r.request_code}}} → {st.reason}", "🛑")
            return
        if ec in ("UNAUTHENTICATED",):
            st.done = True
            st.verdict = "failed"
            st.reason = "کوکی منقضی/نامعتبر"
            self.ui.err(f"{ts} [{st.client.name}] کوکی کار نمی‌کند؛ از DevTools کوکی تازه بگیرید", "🔐")
            return
        if ec == "INVALID_CODE":
            self._on_invalid(st, r, code, ts)
            return
        if ec in ("CAMPAIGN_INACTIVE", "CLAIM_NOT_PENDING", "HUNT_ENDED",
                  "HUNT_ALREADY_WON", "HUNT_TOO_LATE"):
            # راند هنوز باز نشده (رول‌اُور) یا شکار تمام شده
            msg = {
                "CAMPAIGN_INACTIVE": "راند هنوز باز نشده",
                "CLAIM_NOT_PENDING": "این claim دیگر pending نیست",
                "HUNT_ENDED": "شکار تمام شده",
                "HUNT_ALREADY_WON": "قبلا برنده شده‌اید",
                "HUNT_TOO_LATE": "دیر رسیدید (rank رقابت)",
            }[ec]
            d = r.hunt or {}
            extra = f" • rank={d['rank']}" if d.get("rank") else ""
            st.last_error = f"{msg}{extra}"
            if st.attempts >= max_att:
                st.done = True
                st.verdict = "failed"
                st.reason = f"تا سقف {max_att} تلاش ({msg}{extra})"
                self.ui.warn(f"{ts} [{st.client.name}] {{{r.request_code}}} → {st.reason}", "🏁")
            else:
                st.retry_at = datetime.now(timezone.utc) + timedelta(seconds=2.0)
                if st.attempts == 1:
                    self.ui.warn(f"{ts} [{st.client.name}] {{{r.request_code}}} → {msg}{extra} • تلاش مجدد ۲ ثانیه دیگر")
                else:
                    self.ui.debug(f"{ts} [{st.client.name}] {{{r.request_code}}} → {msg}{extra}")
            return
        if ec == "RATE_LIMITED":
            st.retry_at = datetime.now(timezone.utc) + timedelta(
                seconds=min(20.0, 2.5 * st.attempts))
            st.last_error = "فشردگی درخواست (rate limit)"
            self.ui.debug(f"{ts} [{st.client.name}] {{{r.request_code}}} → فشردگی درخواست؛ {st.retry_at:%H:%M:%S} تلاش بعد")
            return
        if ec == "NETWORK":
            st.retry_at = datetime.now(timezone.utc) + timedelta(seconds=1.5)
            st.last_error = "خطای شبکه"
            self.ui.debug(f"{ts} [{st.client.name}] {{{r.request_code}}} → شبکه قطع؛ تلاش مجدد")
            return
        st.done = True
        st.verdict = "failed"
        st.reason = f"{ec} {r.err_message}".strip()
        self.ui.err(f"{ts} [{st.client.name}] {{{r.request_code}}} → {st.reason}", "💥")

    def _on_success(self, st: _AccountState, r: ClaimResult, code: CodeEntry,
                    ts: str) -> None:
        data = r.data or {}
        prize = r.prize
        title = str(prize.get("title") or "جایزه")
        kind = str(prize.get("kind") or "")
        remaining = data.get("remaining")
        limit = data.get("limit")
        extra_bits = []
        if r.hunt:
            extra_bits.append(f"رتبه‌ی شکار {r.hunt.get('rank', '?')} از {r.hunt.get('prizes_total', '?')}")
        extra_bits.append(f"مانده {remaining}/{limit}" if limit is not None else "")
        extra = " • ".join(x for x in extra_bits if x)
        wanted = match_prize(self.cfg, title, kind)
        if not wanted:
            self.ui.warn(f"{ts} [{st.client.name}] {{{r.request_code}}} → «{title}» طبق فیلتر نمی‌خواهی", "🚫")
            if self.cfg.settings.auto_dismiss_unwanted:
                if r.claim_id and st.client.dismiss(r.claim_id):
                    self.ui.info(f"  آفر رد شد (dismiss) تا ظرفیتت آزاد بماند", "🧹")
                else:
                    self.ui.warn("  رد کردن شکست خورد؛ دستی در صفحه جاکدی رد کن", "⚠️")
            st.done = True
            st.verdict = "skipped"
            st.reason = f"فیلتر: {title}"
            return
        # جایزه مطلوب → accept
        if self.cfg.settings.auto_accept and r.claim_id:
            acc = st.client.accept(r.claim_id)
            if acc.ok:
                d = acc.data or {}
                p = d.get("prize") or {}
                vcode = str(p.get("code") or "")
                exp_local = None
                if d.get("expires_at"):
                    try:
                        exp_dt = datetime.fromisoformat(
                            str(d["expires_at"]).replace("Z", "+00:00"))
                        exp_local = exp_dt.astimezone(self.tz)
                    except ValueError:
                        pass
                self.ui.ok(f"{ts} [{st.client.name}] {{{r.request_code}}} → جایزه قبول شد", "🎉")
                self.ui.prize_box(title, kind, vcode, exp_local, extra)
                st.done = True
                st.verdict = "claimed"
                st.reason = title
                st.claims.append({"title": title, "kind": kind, "code": vcode,
                                  "claim_id": r.claim_id})
                # ثبت در فایل لاگ
                try:
                    hunt_rank = r.hunt.get('rank') if r.hunt else None
                    log_win(st.client.name, title, kind, vcode, r.claim_id, 
                           hunt_rank, remaining or 0)
                except Exception:
                    pass  # لاگ نباشه، اشکالی نداره
                return
            self.ui.warn(f"{ts} [{st.client.name}] پذیرش خودکار شکست: {acc.err_code or acc.err_message}", "⚠️")
            self.ui.info(f"  در صفحه‌ی جاکدی دستی claim_id={r.claim_id} را تا ۶۰ ثانیه بپذیر", "👉")
        else:
            self.ui.ok(f"{ts} [{st.client.name}] {{{r.request_code}}} → «{title}» آماده است")
            self.ui.info("  پذیرش دستی لازم است (auto_accept خاموش است)", "👉")
        st.done = True
        st.verdict = "claimed"
        st.reason = title
        st.claims.append({"title": title, "kind": kind, "code": "", "claim_id": r.claim_id})

    def _on_hourly(self, st: _AccountState, r: ClaimResult, ts: str) -> None:
        if not self.cfg.settings.respect_hourly_limit:
            st.done = True
            st.verdict = "failed"
            st.reason = "سقف ساعتی (بدون retry)"
            self.ui.warn(f"{ts} [{st.client.name}] {{{r.request_code}}} → سقف ساعتی؛ صرف‌نظر شد", "⏱️")
            return
        resets = r.resets_at
        reset_at = _parse_utc(resets)
        if reset_at:
            retry_at = reset_at + timedelta(seconds=1)
            self._hourly_resets[st.client.name] = retry_at
            now = datetime.now(timezone.utc)
            window_end_utc = self._window_end or round_bounds(now, self.tz)[1].astimezone(timezone.utc)
            if retry_at < window_end_utc:
                st.retry_at = retry_at
                local = retry_at.astimezone(self.tz)
                self.ui.debug(
                    f"{ts} [{st.client.name}] محدودیت ساعتی سرور؛ "
                    f"تلاش در {local:%H:%M:%S}"
                )
                return

        st.done = True
        st.verdict = "waiting"
        daily_remaining = self._remaining_claims(st.client.name)
        daily_text = (
            f"سهمیه‌ی روزانه هنوز {daily_remaining} تا باقی دارد؛ "
            if daily_remaining is not None and daily_remaining > 0 else ""
        )
        if reset_at:
            reset_local = reset_at.astimezone(self.tz)
            eta = _format_remaining(
                (reset_at - datetime.now(timezone.utc)).total_seconds())
            st.reason = f"محدودیت ساعتی سرور؛ تلاش بعدی {reset_local:%H:%M:%S}"
            self.ui.warn(
                f"{ts} [{st.client.name}] {{{r.request_code}}} → {daily_text}"
                f"محدودیت ساعتی جداگانه؛ تلاش دوباره {reset_local:%H:%M:%S} "
                f"(به وقت ایران، تا {eta})",
                "⏱️",
            )
        else:
            st.reason = "محدودیت ساعتی سرور"
            self.ui.warn(
                f"{ts} [{st.client.name}] {{{r.request_code}}} → "
                f"{daily_text}محدودیت ساعتی جداگانه؛ زمان reset از پاسخ سرور نرسید",
                "⏱️",
            )

    def _on_invalid(self, st: _AccountState, r: ClaimResult, code: CodeEntry,
                    ts: str) -> None:
        """کد نادرست → به کد بعدی برو؛ اگر همه امتحان شد تمام."""
        st.code_idx += 1
        tried = st.code_idx
        total = len(codes_for_round(self.cfg.codes))
        if tried >= total:
            st.done = True
            st.verdict = "failed"
            st.reason = "همه‌ی کدها نامعتبر بودند"
            self.ui.err(f"{ts} [{st.client.name}] {{{r.request_code}}} → کد نادرست و کد دیگری باقی نماند", "🚬")
            return
        st.retry_at = datetime.now(timezone.utc) + timedelta(
            seconds=random.uniform(self.cfg.settings.attempt_interval_min_sec,
                                   self.cfg.settings.attempt_interval_max_sec))
        self.ui.debug(f"{ts} [{st.client.name}] {{{r.request_code}}} → کد نادرست؛ کد بعدی تلاش می‌شود")

    # ------------------------------------------------------------ summary
    def _summary(self, states: Dict[str, _AccountState], round_label: str) -> None:
        self.ui.section(f"خلاصه راند {round_label}", "🏁")
        for name, st in states.items():
            if st.verdict == "claimed":
                for c in st.claims:
                    self.ui.ok(f"{name} → {c['title']}" + (f" [کد: {c['code']}]" if c["code"] else ""), "🏆")
            elif st.verdict == "skipped":
                self.ui.warn(f"{name} → صرف‌نظر شد ({st.reason})", "🧹")
            elif st.verdict == "failed":
                self.ui.err(f"{name} → ناموفق ({st.reason})", "❌")
            elif st.verdict == "waiting":
                self.ui.warn(f"{name} → {st.reason}", "⏳")
            else:
                self.ui.info(f"{name} → در این راند نتیجه‌ای نداشت", "💤")

    # ------------------------------------------------------------ main run
    def run_forever(self, once: bool = False, at_time: Optional[str] = None) -> None:
        cfg = self.cfg
        self.probe()
        if at_time:
            self._run_at(at_time)
            return
        codes = codes_for_round(cfg.codes)
        if not codes:
            self.ui.err("هیچ کد فعالی در کانفیگ نیست")
            return

        next_fire = {
            name: self._next_account_fire(name, datetime.now(timezone.utc))
            for name in self.clients
        }
        if not next_fire:
            self.ui.err("هیچ اکانت فعالی در کانفیگ نیست")
            return
        while True:
            now = datetime.now(timezone.utc)
            targets = {
                name: target.astimezone(self.tz)
                for name, target in next_fire.items()
            }
            due_names = [name for name, target in next_fire.items()
                         if target <= now + timedelta(milliseconds=150)]
            if not due_names:
                self.ui.countdown_accounts(targets)
                time.sleep(min(1.0, max(
                    0.05, (min(next_fire.values()) - now).total_seconds())))
                continue

            self.ui.info(
                "زمان رسید: " + "، ".join(due_names), "🔥")
            reset_due = [name for name in due_names
                         if self._remaining_claims(name) == 0]
            if reset_due:
                self._refresh_accounts(reset_due)

            now = datetime.now(timezone.utc)
            ready = [name for name in due_names
                     if self._remaining_claims(name) != 0
                     or (_parse_utc(str(self._account_widgets.get(name, {}).get(
                         "resets_at") or "")) or now) <= now]
            for name in due_names:
                if name in ready:
                    continue
                reset_at = _parse_utc(str(self._account_widgets.get(name, {}).get(
                    "resets_at") or ""))
                self.ui.warn(
                    f"{name} → سقف روزانه پر است؛ تلاش بعدی پس از رِست "
                    f"{_fmt_resets(str(self._account_widgets.get(name, {}).get('resets_at') or ''), self.tz)}",
                    "⏳",
                )
                next_fire[name] = (
                    reset_at if reset_at and reset_at > now
                    else self._next_hourly_fire(now)
                )

            if ready:
                fired_at = min(next_fire[name] for name in ready).astimezone(self.tz)
                label = fired_at.strftime("%H:%M:%S")
                self.fire_round(codes, label, account_names=ready)
                self._refresh_accounts(ready)
                now = datetime.now(timezone.utc)
                for name in ready:
                    next_fire[name] = self._next_account_fire(name, now)

            if once:
                return

    def _run_at(self, hhmm: str) -> None:
        """شلیک یک‌باره در ساعت مشخص (مثل 12:34) بدون منطق راند ساعتی."""
        try:
            hh, mm = (int(x) for x in hhmm.split(":"))
        except ValueError:
            self.ui.err(f"قالب --at باید HH:MM باشد نه '{hhmm}'")
            return
        now_local = datetime.now(self.tz)
        target = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target <= now_local:
            target += timedelta(days=1)
        codes = codes_for_round(self.cfg.codes)
        if not codes:
            self.ui.err("هیچ کد فعالی در کانفیگ نیست")
            return
        self.ui.info(f"شلیک یک‌باره @ {target:%Y-%m-%d %H:%M} با {len(codes)} کد", "⏰")
        target_utc = target.astimezone(timezone.utc)
        pending = {}
        for name in self.clients:
            account_target = target_utc
            if self._remaining_claims(name) == 0:
                reset_at = _parse_utc(str(self._account_widgets.get(name, {}).get(
                    "resets_at") or ""))
                if reset_at and reset_at > account_target:
                    account_target = reset_at
            pending[name] = account_target

        label = f"{hh:02d}:{mm:02d} (دستی)"
        while pending:
            now = datetime.now(timezone.utc)
            targets = {
                name: fire_at.astimezone(self.tz)
                for name, fire_at in pending.items()
            }
            due = [name for name, fire_at in pending.items()
                   if fire_at <= now + timedelta(milliseconds=150)]
            if not due:
                self.ui.countdown_accounts(targets)
                time.sleep(min(1.0, max(
                    0.05, (min(pending.values()) - now).total_seconds())))
                continue

            self.ui.info("زمان رسید: " + "، ".join(due), "🔥")
            reset_due = [name for name in due
                         if self._remaining_claims(name) == 0]
            if reset_due:
                self._refresh_accounts(reset_due)
            now = datetime.now(timezone.utc)
            ready = [name for name in due
                     if self._remaining_claims(name) != 0
                     or (_parse_utc(str(self._account_widgets.get(name, {}).get(
                         "resets_at") or "")) or now) <= now]
            if ready:
                self.fire_round(codes, label, max_attempts=3,
                                account_names=ready)
                self._refresh_accounts(ready)
                for name in ready:
                    pending.pop(name, None)

            now = datetime.now(timezone.utc)
            for name in due:
                if name not in pending:
                    continue
                retry_at = self._next_account_fire(name, now)
                pending[name] = retry_at if retry_at > now else self._next_hourly_fire(now)
        return

    def _countdown_to(self, target_local: datetime, label: str = "شلیک") -> None:
        cfg = self.cfg
        if target_local.tzinfo is None:
            target_local = target_local.replace(tzinfo=self.tz)
        target_utc = target_local.astimezone(timezone.utc)
        while True:
            now_utc = datetime.now(timezone.utc)
            rem = (target_utc - now_utc).total_seconds()
            if rem <= 0:
                break
            self.ui.countdown(label, target_local)
            time.sleep(min(1.0, max(0.05, rem)))
        self.ui.info(f"زمان رسید! ({target_local:%H:%M:%S})", "🔥")

    def _state(self, name: str) -> _AccountState:
        return self._states.setdefault(name, _AccountState(self.clients[name]))
