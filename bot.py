"""نقطه‌ی ورود Jacodi Hunter — CLI main (bot.py)."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from datetime import datetime

if __package__ in (None, ""):
    # اجرای مستقیم: «py bot.py» از داخل همین فولدر
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import TEMPLATE, Config, ConfigError, load_config
from digikala import DigikalaClient
from scheduler import Engine, codes_for_round, tz_of
from ui import Ui, _paint

DEFAULT_CONFIG_PATHS = (
    "config.json",
    os.path.join(os.path.expanduser("~"), ".jacodi", "config.json"),
)

__version__ = "1.0.0"
__app_name__ = "Jacodi Hunter"


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bot.py",
        description=(
            f"{__app_name__} {__version__}\n"
            "شکارچی کدهای جاکدی دیجی‌کالا — زمان‌بندی و ثبت موازی کدها\n"
            "سازنده: NabiKAZ • github.com/NabiKAZ/digikala-jacodi"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_paint(
            "GPLv3 — استفاده مسئولانه؛ فقط روی اکانت‌های شخصی خودتان.\n"
            "سازنده: NabiKAZ • github.com/NabiKAZ/digikala-jacodi",
            "1",
        ),
    )
    p.add_argument("--config", "-c", default=None,
                   help="مسیر config.json (پیش‌فرض: ./config.json یا ~/.jacodi/config.json)")
    p.add_argument("--verbose", "-v", action="store_true", help="لاگ اشکال‌زدایی مفصل")
    p.add_argument("--no-color", action="store_true", help="خاموش کردن رنگ‌ها")
    p.set_defaults(
        once=False,
        now=False,
        dry_run=False,
        max_attempts=None,
        at=None,
        redact_personal=False,
    )
    sub = p.add_subparsers(dest="cmd")

    run = sub.add_parser("run", help="حلقه‌ی اصلی: انتظار + شکار در رأس ساعتها")
    run.add_argument("--once", action="store_true", help="فقط یک موج اجرا و خارج شو")
    run.add_argument("--now", action="store_true",
                     help="یک شلیک فوری انجام بده و سپس زمان‌بندی عادی را ادامه بده")
    run.add_argument("--dry-run", action="store_true",
                     help="بدون POST /claims: فقط آمار و برنامه")
    run.add_argument("--max-attempts", type=int, default=None,
                     help="سقف تلاش هر اکانت در هر راند (پیش‌فرض از کانفیگ)")
    run.add_argument("--at", metavar="HH:MM", default=None,
                     help="شلیک یک‌باره در ساعت مشخص به‌جای سیکل ساعتی")
    run.add_argument("--redact-personal", action="store_true",
                     help="سانسور کامل نام، نام‌خانوادگی و شماره‌ی تلفن در خروجی")

    status = sub.add_parser("status", help="وضعیت اکانت‌ها را نمایش بده و خارج شو")
    status.add_argument("--redact-personal", action="store_true",
                        help="سانسور کامل نام، نام‌خانوادگی و شماره‌ی تلفن در خروجی")
    status.add_argument("--account", metavar="NAME", default=None,
                        help="نمایش وضعیت فقط همین اکانت")
    sub.add_parser("list", help="لیست اکانت‌ها و کدهای کانفیگ")
    sub.add_parser("help", help="نمایش راهنمای برنامه")
    
    sub.add_parser("wins", help="نمایش جوایز برنده‌شده از فایل لاگ")

    init = sub.add_parser("init", help="ساخت config.json نمونه (اگر نبود)")
    init.add_argument("--force", action="store_true", help="روی فایل موجود بنویس")

    acct = sub.add_parser("add-account", help="افزودن/به‌روزرسانی اکانت")
    acct.add_argument("--name", required=True)
    acct.add_argument("--cookie", required=True,
                      help='خط کامل کوکی مثل "Digikala:User:Token:v2=...; REFRESH_TOKEN_V2=..."')

    code = sub.add_parser("add-code", help="افزودن/به‌روزرسانی کد")
    code.add_argument("--text", required=True, help="متن کد مثل DKLIVE")
    code.add_argument("--kind", default="auto", choices=["auto", "jacodi", "hunt"])
    code.add_argument("--note", default="", help="یادداشت اختیاری؛ می‌تواند شامل ساعت باشد")

    gift_card = sub.add_parser(
        "add-gift-card", help="افزودن کارت هدیه به یک اکانت")
    gift_card.add_argument("--account", required=True, metavar="NAME",
                           help="نام اکانت مقصد")
    gift_card.add_argument(
        "--serial", default=None, metavar="SERIAL",
        help="سریال کارت هدیه (ممکن است در تاریخچه‌ی shell ذخیره شود)",
    )
    return p


def _resolve_path(args) -> str:
    if args.config:
        return args.config
    for c in DEFAULT_CONFIG_PATHS:
        if os.path.exists(c):
            return c
    return DEFAULT_CONFIG_PATHS[0]


def _load_or_err(path: str, ui: Ui) -> Config:
    try:
        return load_config(path)
    except ConfigError as e:
        ui.err(str(e), "🧯")
        sys.exit(2)
    except OSError as e:
        ui.err(f"خواندن کانفیگ ناموفق: {e}", "🧯")
        sys.exit(2)


def _read_raw(path: str, ui: Ui) -> dict:
    """خواندن JSON خام برای add-account/add-code؛ اگر نبود، از TEMPLATE بساز."""
    if not os.path.exists(path):
        return json.loads(json.dumps(TEMPLATE, ensure_ascii=False))
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (json.JSONDecodeError, OSError) as e:
        ui.err(f"کانفیگ قابل خواندن نیست: {e}", "🧯")
        sys.exit(2)


def _write_raw(path: str, d: dict, ui: Ui) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except OSError as e:
        ui.err(f"ذخیره‌ی کانفیگ ناموفق: {e}", "🧯")
        sys.exit(2)


def cmd_init(args, ui: Ui) -> int:
    path = args.config or DEFAULT_CONFIG_PATHS[0]
    if os.path.exists(path) and not args.force:
        ui.warn(f"فایل موجود است: {path} (برای بازنویسی --force بزن)", "📄")
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(TEMPLATE, f, ensure_ascii=False, indent=2)
    ui.ok(f"نمونه‌ی کانفیگ ساخته شد: {path}", "🧩")
    ui.info("حالا توکن کوکی را از DevTools بردار و داخلش بگذار؛ راهنما: README.md", "🍪")
    return 0


def cmd_list(args, ui) -> int:
    cfg = _load_or_err(_resolve_path(args), ui)
    ui.section(f"اکانت‌ها ({len(cfg.accounts)})", "👤")
    for a in cfg.accounts:
        flag = "🟢" if a.enabled else "⚪"
        cookie_head = (a.cookie[:28] + "…") if len(a.cookie) > 28 else a.cookie
        ui.info(f"{flag} {a.name}  cookie={cookie_head}", "   ")
    ui.section(f"کدها ({len(cfg.codes)})", "🔢")
    for c in cfg.codes:
        flag = "🟢" if c.enabled else "⚪"
        extra = f"  [{c.kind}]" if c.kind != "auto" else ""
        if c.note:
            extra += f"  # {c.note}"
        ui.info(f"{flag} {c.text}{extra}", "   ")
    s = cfg.settings
    ui.section("تنظیمات", "⚙️")
    for k in ("timezone_offset_minutes", "concurrency", "timeout_sec",
              "round_start_delay_sec", "max_attempts_per_round",
              "auto_accept", "auto_dismiss_unwanted", "respect_hourly_limit"):
        ui.kv(k, getattr(s, k))
    ui.kv("prizes", json.dumps(cfg.prizes.__dict__, ensure_ascii=False))
    return 0


def cmd_status(args, ui) -> int:
    cfg = _load_or_err(_resolve_path(args), ui)
    eng = Engine(cfg, ui, redact_personal=args.redact_personal)
    return 0 if eng.probe(account_name=args.account) else 2


def cmd_wins(args, ui) -> int:
    """نمایش جوایز برنده‌شده از فایل لاگ."""
    wins_path = os.path.join(os.path.dirname(__file__), "wins.jsonl")
    if not os.path.exists(wins_path):
        ui.warn("هیچ جایزه‌ای ثبت نشده — فایل wins.jsonl وجود ندارد", "📭")
        return 0
    
    wins = []
    try:
        with open(wins_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    wins.append(json.loads(line))
    except Exception as e:
        ui.err(f"خواندن wins.jsonl شکست خورد: {e}", "🧯")
        return 2
    
    if not wins:
        ui.warn("هیچ جایزه‌ای ثبت نشده", "📭")
        return 0
    
    ui.section(f"جوایز برنده‌شده ({len(wins)})", "🏆")
    
    # گروه‌بندی بر اساس اکانت
    by_account = {}
    for w in wins:
        acc = w.get("account", "?")
        by_account.setdefault(acc, []).append(w)
    
    for account, items in sorted(by_account.items()):
        ui.info(f"اکانت: {account} ({len(items)} جایزه)", "👤")
        for w in items:
            ts = w.get("timestamp", "")[:19]  # YYYY-MM-DDTHH:MM:SS
            prize = w.get("prize", {})
            title = prize.get("title", "؟")
            kind = prize.get("kind", "")
            vcode = prize.get("voucher_code", "")
            rank = w.get("hunt_rank")
            
            rank_info = f" • رتبه {rank}" if rank else ""
            code_info = f" • کد: {vcode}" if vcode else ""
            ui.ok(f"  [{ts}] {title} ({kind}){rank_info}{code_info}", "🎁")
    
    return 0


def cmd_run(args, ui: Ui) -> int:
    cfg = _load_or_err(_resolve_path(args), ui)
    if args.max_attempts:
        cfg.settings.max_attempts_per_round = args.max_attempts
    eng = Engine(cfg, ui, redact_personal=args.redact_personal)
    eng.ui.verbose = args.verbose or eng.ui.verbose
    if args.dry_run:
        tz = tz_of(cfg)
        now_local = datetime.now(tz)
        ui.section("برنامه‌ی اجرا (dry-run — هيچ درخواستی شلیک نمی‌شود)", "🎭")
        codes = [c for c in cfg.codes if c.enabled]
        for c in codes:
            ui.info(f"شلیک {c.text}" + (f" [{c.kind}]" if c.kind != "auto" else "")
                    + (f"  # {c.note}" if c.note else ""), "🎯")
        ui.kv("اکانت‌های فعال", ", ".join(a.name for a in cfg.accounts if a.enabled) or "—")
        ui.kv("منطقه‌ی زمانی", f"UTC+{cfg.settings.timezone_offset_minutes / 60:g}")
        ui.kv("زمان محلی فعلی", now_local.strftime("%Y-%m-%d %H:%M:%S"))
        ui.ok("dry-run تمام شد — هیچ کدی submit نشد", "🧪")
        return 0
    
    try:
        if args.now:
            from datetime import timedelta, timezone
            tz = tz_of(cfg)
            eng.probe()
            codes = codes_for_round(cfg.codes)
            if not codes:
                ui.err("هیچ کد فعالی در کانفیگ نیست", "🚫")
                return 2
            now_local = datetime.now(tz)
            label = now_local.strftime("%H:%M:%S")
            window_end_utc = datetime.now(timezone.utc) + timedelta(minutes=5)
            available = eng.accounts_available_now()
            if available:
                ui.section(f"شلیک فوری ({label})", "⚡")
                eng.fire_round(codes, label, window_end=window_end_utc,
                               account_names=available)
            else:
                ui.warn("سقف روزانه‌ی همه‌ی اکانت‌ها پر است؛ منتظر رِست هر حساب می‌مانم", "⏳")

        eng.run_forever(once=args.once, at_time=args.at)
    except KeyboardInterrupt:
        ui.info("خروج با Ctrl+C — تا راند بعدی بدرود!", "🚪")
    return 0


def cmd_add_account(args, ui: Ui) -> int:
    path = _resolve_path(args)
    cfg_dict = _read_raw(path, ui)
    accounts = cfg_dict.setdefault("accounts", [])
    for a in accounts:
        if a.get("name") == args.name:
            a["cookie"] = args.cookie.strip()
            break
    else:
        accounts.append({"name": args.name, "cookie": args.cookie.strip(), "enabled": True})
    _write_raw(path, cfg_dict, ui)
    ui.ok(f"اکانت «{args.name}» ذخیره شد ({len(accounts)} اکانت)", "👤")
    return 0


def cmd_add_code(args, ui: Ui) -> int:
    path = _resolve_path(args)
    cfg_dict = _read_raw(path, ui)
    codes = cfg_dict.setdefault("codes", [])
    entry = {"text": args.text, "kind": args.kind, "note": args.note,
             "enabled": True}
    for i, c in enumerate(codes):
        if isinstance(c, str) and c.strip() == args.text:
            codes[i] = (args.text if args.kind == "auto" and not args.note
                        else entry)
            break
        if isinstance(c, dict) and str(c.get("text", "")) == args.text:
            c["kind"] = args.kind
            c["note"] = args.note
            break
    else:
        codes.append(args.text if args.kind == "auto" and not args.note else entry)
    _write_raw(path, cfg_dict, ui)
    ui.ok(f"کد «{args.text}» ذخیره شد ({len(codes)} کد)", "🔢")
    return 0


def cmd_add_gift_card(args, ui: Ui) -> int:
    cfg = _load_or_err(_resolve_path(args), ui)
    account = next((a for a in cfg.accounts if a.name == args.account), None)
    if account is None:
        ui.err(f"اکانت «{args.account}» در کانفیگ پیدا نشد")
        return 2
    if not account.enabled:
        ui.err(f"اکانت «{args.account}» غیرفعال است")
        return 2

    serial = args.serial
    if serial is None:
        try:
            serial = getpass.getpass("شماره‌سریال کارت هدیه (ورودی پنهان): ")
        except KeyboardInterrupt:
            ui.warn("افزودن کارت لغو شد", "🚫")
            return 130
        except EOFError:
            ui.err("ورودی شماره‌سریال دریافت نشد", "🧯")
            return 2

    client = DigikalaClient(
        account.name, account.cookie, cfg.settings.user_agent,
        cfg.settings.proxy, cfg.settings.timeout_sec)
    ok, message = client.add_gift_card(serial)
    if not ok:
        ui.err(f"افزودن کارت هدیه ناموفق بود: {message}", "🎟️")
        return 1
    ui.ok(f"کارت هدیه به اکانت «{account.name}» اضافه شد", "🎟️")
    return 0


def _unicode_safe_stdio() -> None:
    """روی کنسول‌های cp1252 (بدون UTF-8) متن فارسی کرش نکند."""
    for stream in (sys.stdout, sys.stderr):
        if stream is None or not hasattr(stream, "reconfigure"):
            continue
        enc = (getattr(stream, "encoding", "") or "").lower()
        if enc.replace("-", "") not in ("utf8", "utf8mb4"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


def main(argv=None) -> int:
    _unicode_safe_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)
    ui = Ui(verbose=args.verbose)
    if args.no_color:
        import os as _os
        _os.environ["NO_COLOR"] = "1"
    ui.section(f"{__app_name__} {__version__}", "🎯")
    ui.info("شکارچی کدهای جاکدی دیجی‌کالا — زمان‌بندی و ثبت موازی کدها", "✨")
    ui.info("سازنده: NabiKAZ • github.com/NabiKAZ/digikala-jacodi", "👨‍💻")
    if args.cmd == "help":
        parser.print_help()
        return 0
    if args.cmd in (None, "run"):
        return cmd_run(args, ui)
    if args.cmd == "init":
        return cmd_init(args, ui)
    if args.cmd == "list":
        return cmd_list(args, ui)
    if args.cmd == "status":
        return cmd_status(args, ui)
    if args.cmd == "wins":
        return cmd_wins(args, ui)
    if args.cmd == "add-account":
        return cmd_add_account(args, ui)
    if args.cmd == "add-code":
        return cmd_add_code(args, ui)
    if args.cmd == "add-gift-card":
        return cmd_add_gift_card(args, ui)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
