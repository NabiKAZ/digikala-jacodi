"""لاگ رنگی و کاربرپسند با ایموجی + شمارش معکوس تک‌خطی."""
from __future__ import annotations

import os
import sys
import threading
import unicodedata
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

try:
    import colorama
    colorama.init(convert=True, wrap=True)
except Exception:  # pragma: no cover - colorama اختیاری است
    colorama = None

_BOLD = "1"
_DIM = "2"
_FG_CYAN = "36"
_FG_GREEN = "32"
_FG_YELLOW = "33"
_FG_RED = "31"
_FG_MAGENTA = "35"
_FG_WHITE = "97"
_FG_BLUE = "94"


def _paint(text: str, *codes: str) -> str:
    if os.environ.get("NO_COLOR"):
        return text
    body = ";".join(codes)
    return f"\033[{body}m{text}\033[0m"


def _display_width(text: str) -> int:
    width = 0
    for char in text:
        if unicodedata.category(char) in ("Cf", "Mn", "Me"):
            continue
        width += 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
    return width


class Ui:
    """همه‌ی چاپ‌های برنامه از اینجا می‌گذرد (thread-safe + countdown دوستار لاگ)."""

    def __init__(self, verbose: bool = False) -> None:
        self.verbose = verbose
        self._lock = threading.Lock()
        self._cd_len = 0
        self._setup_stdout()

    @staticmethod
    def _setup_stdout() -> None:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
            sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            pass  # پایتون‌های قدیمی‌تر

    # ----------------------------------------------------------------- پایه
    def _emit(self, line: str) -> None:
        with self._lock:
            self._clear_countdown()
            try:
                print(line, flush=True)
            except UnicodeEncodeError:
                print(line.encode("ascii", "backslashreplace").decode(), flush=True)

    def _clear_countdown(self) -> None:
        if self._cd_len:
            sys.stdout.write("\r" + (" " * self._cd_len) + "\r")
            sys.stdout.flush()
            self._cd_len = 0

    # ------------------------------------------------------------ سطوح لاگ
    def blank(self) -> None:
        self._emit("")

    def info(self, msg: str, icon: str = "🔎") -> None:
        self._emit(f"{icon} {_paint(msg, _FG_CYAN)}")

    def ok(self, msg: str, icon: str = "✅") -> None:
        self._emit(f"{icon} {_paint(msg, _FG_GREEN, _BOLD)}")

    def warn(self, msg: str, icon: str = "🚠") -> None:
        self._emit(f"{icon} {_paint(msg, _FG_YELLOW, _BOLD)}")

    def err(self, msg: str, icon: str = "❌") -> None:
        self._emit(f"{icon} {_paint(msg, _FG_RED, _BOLD)}")

    def debug(self, msg: str) -> None:
        if self.verbose:
            self._emit(f"  {_paint(msg, _DIM)}")

    def section(self, title: str, icon: str = "🚀") -> None:
        bar = "═" * 62
        self._emit("")
        self._emit(_paint(f"{icon} {bar}", _FG_MAGENTA))
        self._emit(_paint(f"{icon} {title}", _FG_MAGENTA, _BOLD))
        self._emit(_paint(f"{icon} {bar}", _FG_MAGENTA))

    def kv(self, key: str, value: str, key_color: str = _FG_BLUE) -> None:
        self._emit(f"   {_paint(f'{key}:', key_color)} {value}")

    def gift_cards_table(
        self, rows: List[Tuple[str, str, str, str, str, str, str]],
    ) -> None:
        headers = (
            "گیفت‌کارت", "شناسه", "اعتبار اولیه", "موجودی فعلی",
            "وضعیت", "مدت اعتبار", "قابلیت ادغام",
        )
        display_rows = [
            (f"🎟️ {row[0]}", *row[1:])
            for row in rows
        ]
        table_rows = [headers] + display_rows
        widths = [
            max(_display_width(row[index]) for row in table_rows)
            for index in range(len(headers))
        ]

        def pad_row(row: Tuple[str, ...]) -> Tuple[str, ...]:
            padded = []
            for index, cell in enumerate(row):
                padding = " " * (widths[index] - _display_width(cell))
                padded.append(padding + cell if index in (1, 2, 3, 5)
                              else cell + padding)
            return tuple(padded)

        self._emit(" │ ".join(
            _paint(cell, _FG_BLUE, _BOLD) for cell in pad_row(headers)))
        for title, card_id, initial, remaining, status, duration, merge_status in rows:
            status_color = (
                _FG_GREEN if status == "قابل استفاده"
                else _FG_RED if status == "منقضی‌شده"
                else _FG_YELLOW
            )
            merge_color = (
                _FG_GREEN if merge_status == "قابل ادغام"
                else _FG_RED if merge_status == "غیرقابل ادغام"
                else _FG_YELLOW
            )
            padded = pad_row((
                f"🎟️ {title}", card_id, initial, remaining,
                status, duration, merge_status,
            ))
            colored = (
                _paint(padded[0], _FG_YELLOW, _BOLD),
                _paint(padded[1], _FG_CYAN),
                _paint(padded[2], _FG_CYAN),
                _paint(padded[3], _FG_GREEN, _BOLD),
                _paint(padded[4], status_color, _BOLD),
                _paint(padded[5], _FG_CYAN),
                _paint(padded[6], merge_color, _BOLD),
            )
            self._emit(" │ ".join(colored))

    # --------------------------------------------------------------- جایزه
    def prize_box(self, title: str, kind: str = "", code: str = "",
                  expires_local: Optional[datetime] = None,
                  extra: str = "") -> None:
        rows = [f"🎁 {_paint(title, _FG_YELLOW, _BOLD)}"]
        if kind:
            rows.append(f"   {_paint('نوع:', _FG_BLUE)} {kind}")
        if code:
            rows.append(f"   {_paint('کد تخفیف:', _FG_GREEN, _BOLD)} {_paint(code, _FG_GREEN, _BOLD)}")
        if expires_local is not None:
            rows.append(f"   {_paint('انقضا:', _FG_BLUE)} {expires_local.strftime('%H:%M:%S')}")
        if extra:
            rows.append(f"   {_paint(extra, _FG_CYAN)}")
        frame = "─" * 46
        self._emit(_paint(f"┌{frame}┐", _FG_YELLOW))
        for i, r in enumerate(rows):
            self._emit(f"{_paint('│', _FG_YELLOW)} {r}")
        self._emit(_paint(f"└{frame}┘", _FG_YELLOW))

    # ----------------------------------------------------------- countdown
    def countdown(self, label: str, until_local: datetime) -> None:
        """یک خط \r؛ بدون \n. فقط وقتی صفحه آزاد است صدا زده می‌شود."""
        with self._lock:
            if until_local.tzinfo is None:
                until_local = until_local.replace(tzinfo=timezone.utc)
            remaining = (until_local.astimezone(timezone.utc)
                         - datetime.now(timezone.utc)).total_seconds()
            if remaining < 0:
                remaining = 0
            hh = int(remaining // 3600)
            mm = int((remaining % 3600) // 60)
            ss = int(remaining % 60)
            clock = until_local.strftime("%H:%M:%S")
            line = f"⏳ {_paint(label, _BOLD)} {_paint(f'{hh:02d}:{mm:02d}:{ss:02d}', _FG_CYAN, _BOLD)} {_paint(f'(ساعت {clock})', _DIM)}"
            pad = max(self._cd_len, len(line) + 12)
            sys.stdout.write(f"\r{line}{' ' * (pad - len(line))}")
            sys.stdout.flush()
            self._cd_len = pad

    def countdown_accounts(self, targets_local: Dict[str, datetime]) -> None:
        """نمایش شمارش معکوس مستقل هر حساب در یک خط."""
        with self._lock:
            now = datetime.now(timezone.utc)
            parts = []
            for name, target in targets_local.items():
                if target.tzinfo is None:
                    target = target.replace(tzinfo=timezone.utc)
                seconds = max(
                    0, int((target.astimezone(timezone.utc) - now).total_seconds()))
                hours, seconds = divmod(seconds, 3600)
                minutes, seconds = divmod(seconds, 60)
                parts.append(
                    f"{name} {_paint(f'{hours:02d}:{minutes:02d}:{seconds:02d}', _FG_CYAN, _BOLD)}"
                )
            line = "⏳ " + " | ".join(parts)
            pad = max(self._cd_len, len(line) + 4)
            sys.stdout.write(f"\r{line}{' ' * (pad - len(line))}")
            sys.stdout.flush()
            self._cd_len = pad
