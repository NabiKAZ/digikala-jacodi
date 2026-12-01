"""تست سرتاسری موتور روی سرور HTTP فیک — بدون تماس با دیجی‌کالا."""
import json
import os
import sys
import threading
import tempfile
from contextlib import redirect_stdout
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timezone

from config import load_config  # noqa: F401  (kept for future offline fixtures)
from scheduler import Engine, round_bounds
from ui import Ui, _display_width
import io, sys

PC = "/prize-catcher/api/v1"
STATE = {"n": 0}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def _reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if self.path == PC + "/widget/me":
            self._reply(200, {"claims_today": 1, "limit": 3, "remaining": 2,
                              "resets_at": "2026-11-25T20:30:00Z",
                              "pending_claim_id": None,
                              "claimed_prizes": [{"claim_id": "old-claim",
                                                  "kind": "voucher",
                                                  "title": "جایزه‌ی قبلی",
                                                  "code": "MUST-NOT-BE-SHOWN",
                                                  "accepted_at": "2026-11-25T20:30:00Z"}],
                              "hunts": []})
        elif self.path.startswith("/v1/profile/gift-card/"):
            page = int(parse_qs(urlsplit(self.path).query).get("page", ["1"])[0])
            cards = {
                1: [
                    {"id": 101, "type": "کارت هدیه فیزیکی",
                     "initial_amount_text": "اعتبار اولیه", "initial_amount": 1500000,
                     "remaining_amount_text": "باقی مانده", "remaining_amount": 180790,
                     "status": "usable", "status_translation": "",
                     "is_expired": False, "is_merged": False,
                     "remaining_time_text": "مدت اعتبار", "remaining_time": "5 روز"},
                    {"id": 102, "type": "کارت هدیه فیزیکی",
                     "initial_amount_text": "اعتبار اولیه", "initial_amount": 1500000,
                     "remaining_amount_text": "باقی مانده", "remaining_amount": 1500000,
                     "status": "usable", "status_translation": "",
                     "is_expired": False, "is_merged": True,
                     "remaining_time_text": "مدت اعتبار", "remaining_time": "5 روز"},
                ],
                2: [
                    {"id": 103, "type": "کارت هدیه الکترونیکی",
                     "initial_amount_text": "اعتبار اولیه", "initial_amount": 2000000,
                     "remaining_amount_text": "باقی مانده", "remaining_amount": 2000000,
                     "status": "expired", "status_translation": "منقضی‌شده",
                     "is_expired": True, "is_merged": False,
                     "remaining_time_text": "مدت اعتبار", "remaining_time": "0 روز"},
                ],
            }.get(page, [])
            self._reply(200, {"status": 200, "data": {
                "gift_cards": cards,
                "pager": {"current_page": page, "total_pages": 2, "total_items": 3},
            }})
        elif self.path == "/non-inventory/v1/gift-cards/mergeable/":
            self._reply(200, [101])
        elif self.path == "/account/v1/user/profile/info/":
            self._reply(200, {"first_name": "تست", "last_name": "کاربر",
                              "phone_number": "0912345678"})
        else:
            self._reply(404, {"error": {"code": "NF", "message": "not found"}})
    def do_POST(self):
        ln = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(ln) or b"{}")
        if self.path == "/v1/gift-card/add/":
            if body.get("serial") == "SERIAL-OK":
                self._reply(201, {"status": 201, "message": "کارت اضافه شد"})
            else:
                self._reply(400, {"status": 400, "message": "کد وارد شده صحیح نیست"})
        elif self.path == PC + "/claims":
            STATE["n"] += 1
            if STATE["n"] == 1:  # بار اول: موفق با prize نهاری
                self._reply(201, {"claim_id": "c1", "status": "pending",
                                  "prize": {"kind": "voucher", "title": "کارت هدیه ۵۰۰"},
                                  "claims_today": 1, "limit": 3, "remaining": 2,
                                  "offer_expires_at": "2026-11-25T21:00:00Z", "hunt": {"rank": 2, "prizes_total": 10}})
            elif STATE["n"] == 2:  # فیلترشده: باید dismiss شود
                self._reply(201, {"claim_id": "c2", "status": "pending",
                                  "prize": {"kind": "physical", "title": "عینک آفتابی"},
                                  "claims_today": 2, "limit": 3, "remaining": 1,
                                  "offer_expires_at": None, "hunt": None})
            else:  # سقف ساعتی
                self._reply(429, {"error": {"code": "HOURLY_LIMIT_REACHED", "message": "بعدا",
                                            "details": {"resets_at": "2030-01-01T00:00:00Z"}}})
        elif self.path == PC + "/claims/c1/accept":
            self._reply(200, {"claim_id": "c1", "prize": {"code": "VOUCHER-XYZ", "expires_at": "2026-12-25T00:00:00Z"}})
        elif self.path == PC + "/claims/c2/dismiss":
            self._reply(200, {})
        else:
            self._reply(404, {"error": {"code": "NF", "message": "not found"}})

srv = HTTPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

# کانفیگ تست — به‌جای proxy از هدایت مستقیم BASE استفاده می‌کنیم:
# monkeypatch در همین پروسه کافی است چون BASE در زمان import خوانده نمی‌شود.
import digikala as dk
import sys as _sys
_sys.modules[__name__].__dict__  # noqa
dk.BASE = f"http://127.0.0.1:{port}"   # کلاینت روی سرور فیک شلیک کند
dk.PC = "/prize-catcher/api/v1"

import dataclasses
from config import Config, CodeEntry, Account
cfg = Config(
    accounts=[Account(name="acc2", cookie="dummy=1"), Account(name="acc3", cookie="dummy=2")],
    codes=[CodeEntry(text="DKLIVE", kind="jacodi"), CodeEntry(text="12\u06f34", kind="jacodi")],
)
cfg.settings.proxy = ""
cfg.prizes.mode = "blacklist"
cfg.prizes.include = []
cfg.prizes.exclude = ["عینک"]

ui = Ui(verbose=True)
eng = Engine(cfg, ui)
eng.probe()
eng.fire_round(cfg.codes, "تست فیک", max_attempts=2)

# حساب‌های دارای رِست روزانه‌ی متفاوت، تایمر مستقل می‌گیرند.
now_utc = datetime(2026, 11, 26, 0, 0, tzinfo=timezone.utc)
eng._account_widgets["acc2"] = {
    "remaining": 0, "resets_at": "2026-11-26T20:30:00Z",
}
eng._account_widgets["acc3"] = {"remaining": 2}
assert eng._next_account_fire("acc2", now_utc).isoformat() == "2026-11-26T20:30:00+00:00"
assert eng._next_account_fire("acc3", now_utc).isoformat() == "2026-11-26T00:30:00.700000+00:00"

def captured_probe(redact_personal, account_name=None):
    output = io.StringIO()
    test_engine = Engine(cfg, Ui(), redact_personal=redact_personal)
    previous_no_color = os.environ.get("NO_COLOR")
    os.environ["NO_COLOR"] = "1"
    try:
        with redirect_stdout(output):
            test_engine.probe(account_name=account_name)
    finally:
        if previous_no_color is None:
            os.environ.pop("NO_COLOR", None)
        else:
            os.environ["NO_COLOR"] = previous_no_color
    return output.getvalue()

plain_status = captured_probe(False)
assert "تست کاربر" in plain_status and "0912345678" in plain_status
assert "\n\n🟢 acc3" in plain_status
assert "قابل ادغام" in plain_status
assert "قبلاً ادغام‌شده" in plain_status
assert "کارت هدیه الکترونیکی" in plain_status and "منقضی‌شده" in plain_status
assert "۱۸٬۰۷۹ تومان" in plain_status
assert "۱۵۰٬۰۰۰ تومان" in plain_status
assert "۵ روز" in plain_status
assert "قابل ادغام" in plain_status
gift_card_lines = [line for line in plain_status.splitlines() if line.startswith("🎟️ ")]
assert len(gift_card_lines) == 6
assert all("🎁" not in line and line.count(" │ ") == 6 for line in gift_card_lines)
assert plain_status.count("موجودی فعلی") == 2
assert all("باقی مانده" not in line and "مدت اعتبار" not in line
           for line in gift_card_lines)
table_lines = [
    line.split(" │ ") for line in plain_status.splitlines()
    if line.startswith("گیفت‌کارت") or line.startswith("🎟️ ")
]
assert len(table_lines) == 8 and all(len(row) == 7 for row in table_lines)
column_widths = [
    [_display_width(row[column]) for row in table_lines]
    for column in range(7)
]
assert all(len(set(widths)) == 1 for widths in column_widths), column_widths
single_account_status = captured_probe(False, "acc2")
assert "acc2 →" in single_account_status and "acc3 →" not in single_account_status
assert single_account_status.count("موجودی فعلی") == 1
redacted_status = captured_probe(True)
assert "تست کاربر" not in redacted_status
assert "0912345678" not in redacted_status
assert "[شماره سانسور شد]" in redacted_status

# رشته‌های ساده و ورودی‌های قدیمیِ آبجکتی هر دو بارگذاری می‌شوند.
with tempfile.TemporaryDirectory() as temp_dir:
    config_path = os.path.join(temp_dir, "config.json")
    raw_config = {
        "accounts": [{"name": "test", "cookie": "dummy=1"}],
        "codes": ["SIMPLE", {
            "text": "LEGACY", "kind": "hunt", "note": "n", "enabled": False,
        }],
    }
    with open(config_path, "w", encoding="utf-8") as config_file:
        json.dump(raw_config, config_file)
    loaded = load_config(config_path)
    assert loaded.codes[0].text == "SIMPLE" and loaded.codes[0].enabled
    assert loaded.codes[1].text == "LEGACY"
    assert loaded.codes[1].kind == "hunt" and not loaded.codes[1].enabled

    import bot
    assert bot._build_parser().parse_args(
        ["status", "--account", "acc2"]).account == "acc2"
    args = type("Args", (), {
        "config": config_path, "text": "ADDED", "kind": "auto", "note": "",
    })()
    assert bot.cmd_add_code(args, Ui()) == 0
    with open(config_path, encoding="utf-8") as config_file:
        assert json.load(config_file)["codes"] == [
            "SIMPLE", raw_config["codes"][1], "ADDED",
        ]
    gift_args = bot._build_parser().parse_args([
        "--config", config_path, "add-gift-card", "--account", "test",
    ])
    output = io.StringIO()
    with patch.object(bot.getpass, "getpass", return_value="SERIAL-OK"):
        with redirect_stdout(output):
            assert bot.cmd_add_gift_card(gift_args, Ui()) == 0
    assert "کارت هدیه به اکانت «test» اضافه شد" in output.getvalue()
    assert "SERIAL-OK" not in output.getvalue()

    explicit_gift_args = bot._build_parser().parse_args([
        "--config", config_path, "add-gift-card",
        "--account", "test", "--serial", "SERIAL-OK",
    ])
    with patch.object(
            bot.getpass, "getpass",
            side_effect=AssertionError("serial argument should skip prompt")):
        with redirect_stdout(io.StringIO()):
            assert bot.cmd_add_gift_card(explicit_gift_args, Ui()) == 0

    output = io.StringIO()
    with patch.object(bot.getpass, "getpass", return_value="SERIAL-BAD"):
        with redirect_stdout(output):
            assert bot.cmd_add_gift_card(gift_args, Ui()) == 1
    assert "کد وارد شده صحیح نیست" in output.getvalue()
    assert "SERIAL-BAD" not in output.getvalue()
print("FAKE-SERVER E2E DONE")
