"""مدل داده و بارگذاری config.json با اعتبارسنجی و مقادیر پیش‌فرض."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


class ConfigError(Exception):
    """پیکربندی نامعتبر؛ پیام فارسی دارد."""


@dataclass
class Account:
    name: str
    cookie: str
    enabled: bool = True


@dataclass
class CodeEntry:
    text: str
    kind: str = "auto"          # auto | jacodi | hunt
    note: str = ""              # یادداشت دلخواه؛ "12:00" در آن = زمان راند
    enabled: bool = True


@dataclass
class PrizeFilter:
    mode: str = "all"           # all | whitelist | blacklist
    include: List[str] = field(default_factory=list)   # کلیدواژه‌های مجاز (whitelist)
    exclude: List[str] = field(default_factory=list)   # کلیدواژه‌های ممنوع (blacklist)
    exclude_kinds: List[str] = field(default_factory=list)  # مثلا ["voucher"] یا ["big_prize"]


@dataclass
class Settings:
    timezone_offset_minutes: int = 210          # ایران = UTC+3:30
    concurrency: int = 6                        # حداکثر اکانت موازی
    timeout_sec: float = 8.0
    round_start_delay_sec: float = 0.7          # تاخیر بعد از رأس ساعت قبل از اولین شلیک
    attempt_interval_min_sec: float = 1.2       # فاصله‌ی تلاش‌های بعدی (کمینه)
    attempt_interval_max_sec: float = 2.4       # ... و بیشینه (جیتر رندم)
    max_attempts_per_round: int = 6             # سقف تلاش هر اکانت در هر راند
    auto_accept: bool = True                    # پذیرش خودکار آفر وucheر پس از موفقیت
    auto_dismiss_unwanted: bool = True          # رد خودکار جایزه‌های فیلترشده
    respect_hourly_limit: bool = True           # در 429 تا resets_at صبر و retry
    proxy: str = ""                             # مثل http://127.0.0.1:8080
    user_agent: str = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) "
                       "Gecko/20100101 Firefox/132.0")


@dataclass
class Config:
    accounts: List[Account] = field(default_factory=list)
    codes: List[CodeEntry] = field(default_factory=list)
    prizes: PrizeFilter = field(default_factory=PrizeFilter)
    settings: Settings = field(default_factory=Settings)


# ---------------------------------------------------------------- helpers
_NOTE_TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")


def parse_note_time(note: str) -> Optional[str]:
    """اگر یادداشت شامل HH:MM بود، به شکل استاندارد 'HH:MM' برمی‌گرداند."""
    m = _NOTE_TIME_RE.search(note or "")
    if not m:
        return None
    return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"


# --------------------------------------------------------------- template
TEMPLATE: Dict[str, Any] = {
    "accounts": [
        {
            "name": "main",
            # طبق README از DevTools کپی کنید؛ فقط کوکی های Digikala کافی است:
            "cookie": "Digikala:User:Token:v2=eyJ...; REFRESH_TOKEN_V2=eyJ...",
            "enabled": True,
        },
    ],
    "codes": ["DKLIVE", "DKBZR", "DKMCI", "DKVIBE", "DKPLS", "DKGLD", "DKSTY", "DKDDK", "DKBLG", "DKCRM", "DKSIT", "DKTPC", "DKOFF", "DKJET", "DKSIT", "DKBLG", "DKADS", "DKVDO", "DKTVC", "DKRBK", "DKAPP"],
    "prizes": {
        "mode": "all",
        "include": [],
        "exclude": [],
        "exclude_kinds": [],
    },
    "settings": asdict(Settings()),
}



def _dict_to_code(d: dict, idx: int) -> CodeEntry:
    text = str(d.get("text", "") or "").strip()
    if not text:
        raise ConfigError(f"codes[{idx}].text خالی است")
    kind = str(d.get("kind", "auto") or "auto").lower()
    if kind not in ("auto", "jacodi", "hunt"):
        raise ConfigError(f"codes[{idx}].kind باید auto/jacodi/hunt باشد نه '{kind}'")
    return CodeEntry(
        text=text,
        kind=kind,
        note=str(d.get("note", "") or ""),
        enabled=bool(d.get("enabled", True)),
    )


def _dict_to_account(d: dict, idx: int) -> Account:
    name = str(d.get("name", "") or "").strip()
    cookie = str(d.get("cookie", "") or "").strip()
    if not name:
        raise ConfigError(f"accounts[{idx}].name خالی است")
    if not cookie:
        raise ConfigError(f"accounts[{idx}].cookie خالی است (کوکی Digikala)")
    return Account(name=name, cookie=cookie, enabled=bool(d.get("enabled", True)))


def _dict_to_prize(d: dict) -> PrizeFilter:
    mode = str(d.get("mode", "all") or "all").lower()
    if mode not in ("all", "whitelist", "blacklist"):
        raise ConfigError("prizes.mode باید all/whitelist/blacklist باشد")
    return PrizeFilter(
        mode=mode,
        include=[str(x) for x in d.get("include", [])],
        exclude=[str(x) for x in d.get("exclude", [])],
        exclude_kinds=[str(x).lower() for x in d.get("exclude_kinds", [])],
    )


def _dict_to_settings(d: dict) -> Settings:
    base = asdict(Settings())
    unknown = set(d) - set(base)
    if unknown:
        raise ConfigError("settings کلید ناشناخته دارد: " + ", ".join(sorted(unknown)))
    out = Settings()
    for key, value in d.items():
        cur = getattr(out, key)
        try:
            if isinstance(cur, bool):
                setattr(out, key, bool(value))
            elif isinstance(cur, int):
                setattr(out, key, int(value))
            elif isinstance(cur, float):
                setattr(out, key, float(value))
            else:
                setattr(out, key, str(value))
        except (TypeError, ValueError):
            raise ConfigError(f"settings.{key} مقدار نامعتبر: {value!r}")
    return out


def load_config(path: str) -> Config:
    if not os.path.exists(path):
        raise ConfigError(f"فایل کانفیگ پیدا نشد: {path}\n"
                      "با «py bot.py init» یک نمونه بسازید.")
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except json.JSONDecodeError as e:
        raise ConfigError(f"JSON کانفیګ خراب است: {e}")
    if not isinstance(raw, dict):
        raise ConfigError("کانفیگ باید یک آبجکت JSON باشد")

    cfg = Config()
    for i, a in enumerate(raw.get("accounts", [])):
        if not isinstance(a, dict):
            raise ConfigError(f"accounts[{i}] باید آبجکت باشد")
        cfg.accounts.append(_dict_to_account(a, i))
    if not cfg.accounts:
        raise ConfigError("هیچ اکانتی تعریف نشده؛ accounts خالی است")

    for i, c in enumerate(raw.get("codes", [])):
        if isinstance(c, str):
            cfg.codes.append(_dict_to_code({"text": c}, i))
        elif isinstance(c, dict):
            cfg.codes.append(_dict_to_code(c, i))
        else:
            raise ConfigError(f"codes[{i}] باید رشته یا آبجکت باشد")
    if not cfg.codes:
        raise ConfigError("هیچ کدی تعریف نشده؛ codes خالی است")

    prizes = raw.get("prizes", {})
    if not isinstance(prizes, dict):
        raise ConfigError("prizes باید آبجکت باشد")
    cfg.prizes = _dict_to_prize(prizes)

    settings = raw.get("settings", {})
    if not isinstance(settings, dict):
        raise ConfigError("settings باید آبجکت باشد")
    cfg.settings = _dict_to_settings(settings)

    if cfg.settings.concurrency < 1:
        raise ConfigError("settings.concurrency باید >= 1 باشد")
    if cfg.settings.max_attempts_per_round < 1:
        raise ConfigError("settings.max_attempts_per_round باید >= 1 باشد")
    return cfg
