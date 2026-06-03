"""handlers/email_parser.py — Parse transaction notification emails from Vietnamese banks.

Supported senders:
  automail@techcombank.com.vn  → Techcombank (TCB)

Each parser returns a dict compatible with handle_sepay_webhook's expected fields,
with _source and _account_hint stamped so account_resolver can route correctly.
Returns None if the email cannot be parsed as a transaction.
"""
from __future__ import annotations
import re
from datetime import datetime
import pytz

from config import TIMEZONE


def parse_tcb_email(body: str, email_date: str = "") -> dict | None:
    """Parse a Techcombank transaction email body.

    TCB email body format:
        Tài khoản:  ****1234
        Giao dịch:  Tiền ra          (or Tiền vào)
        Số tiền GD: 50,000 VND
        Số dư TK:   1,000,000 VND
        Nội dung:   Thanh toan hang hoa
        Thời gian:  10/06/2026 08:00:00

    Returns None if any required field is missing.
    """
    def _find(pattern: str) -> str | None:
        m = re.search(pattern, body, re.IGNORECASE)
        return m.group(1).strip() if m else None

    account_raw = _find(r"Tài khoản\s*[:\-]\s*(.+)")
    direction_raw = _find(r"Giao dịch\s*[:\-]\s*(.+)")
    amount_raw = _find(r"Số tiền GD\s*[:\-]\s*([\d,\.]+)")
    description = _find(r"Nội dung\s*[:\-]\s*(.+)") or "Techcombank"
    time_raw = _find(r"Thời gian\s*[:\-]\s*(.+)")

    if not amount_raw or not direction_raw:
        return None

    # Parse amount — remove thousands separators
    try:
        amount = float(re.sub(r"[,\.](?=\d{3})", "", amount_raw.replace(" VND", "").strip()))
        if amount <= 0:
            return None
    except ValueError:
        return None

    direction_norm = direction_raw.strip().lower()
    if "vào" in direction_norm or "in" in direction_norm:
        transfer_type = "in"
    elif "ra" in direction_norm or "out" in direction_norm:
        transfer_type = "out"
    else:
        return None

    # Parse transaction date: "10/06/2026 08:00:00"
    tx_date_iso = email_date
    if time_raw:
        tz = pytz.timezone(TIMEZONE)
        for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
            try:
                dt = datetime.strptime(time_raw.strip(), fmt)
                tx_date_iso = tz.localize(dt).isoformat()
                break
            except ValueError:
                continue

    # Account hint: last 4 digits or masked number, e.g. "****1234" or "19039999xxxx1234"
    account_hint = (account_raw or "").strip()

    return {
        "transferAmount":  amount,
        "transferType":    transfer_type,
        "description":     description.strip(),
        "referenceCode":   None,  # TCB emails have no reference code; dedup via fuzzy match
        "transactionDate": tx_date_iso,
        "currency":        "VND",
        "_source":         "email_tcb",
        "_account_hint":   account_hint,
    }


# Map sender email → parser function
_PARSERS: dict[str, callable] = {
    "automail@techcombank.com.vn": parse_tcb_email,
}


def parse_bank_email(sender: str, body: str, email_date: str = "") -> dict | None:
    """Dispatch to the correct parser based on the sender email address."""
    sender_norm = (sender or "").strip().lower()
    for pattern, fn in _PARSERS.items():
        if pattern in sender_norm:
            return fn(body, email_date)
    return None
