"""ثبت جوایز برنده‌شده در فایل لاگ."""
from datetime import datetime
import json
from pathlib import Path


def log_win(account: str, prize_title: str, prize_kind: str, 
            voucher_code: str, claim_id: str, rank: int, remaining: int):
    """ذخیره‌ی یک برد در فایل wins.jsonl"""
    log_path = Path(__file__).parent / "wins.jsonl"
    
    entry = {
        "timestamp": datetime.now().isoformat(),
        "account": account,
        "prize": {
            "title": prize_title,
            "kind": prize_kind,
            "voucher_code": voucher_code,
        },
        "claim_id": claim_id,
        "hunt_rank": rank,
        "remaining": remaining
    }
    
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
