"""handlers/casso.py — Casso webhook adapter.

Use Casso (casso.vn) instead of SePay when your bank is not supported by SePay
(e.g. Techcombank). Casso connects to the bank, detects transactions, and calls
this endpoint via webhook. All downstream processing (dedup, account resolution,
category picker, Google Sheet write) is identical to the SePay path.

Casso webhook payload (v2):
  id, tid, description, amount (always positive), cusum_balance,
  when ("YYYY-MM-DD HH:MM:SS" local VN time), bankSubAccId (account number),
  bankName, transferType ("in" / "out"), apiKey

Setup:
  1. Register at casso.vn, connect your bank.
  2. In Casso dashboard → Webhook → URL: https://your-domain/webhook/casso
  3. Set Casso API Key to the same random value as CASSO_API_KEY env var.
  4. Add CASSO_API_KEY to Railway / .env (leave SEPAY_SECRET unchanged or set
     to a dummy value if not using SePay at all).
"""
import hmac

from config import CASSO_API_KEY, SEPAY_SECRET
from handlers.sepay import handle_sepay_webhook


async def handle_casso_webhook(payload: dict):
    # Casso puts the API key inside the JSON body (not in a header).
    incoming_key = (payload.get("apiKey") or payload.get("apikey") or "").strip()
    if not CASSO_API_KEY:
        print("[casso] rejected: CASSO_API_KEY not configured")
        return
    if not hmac.compare_digest(incoming_key, CASSO_API_KEY):
        print("[casso] rejected: invalid apiKey")
        return

    tid = str(payload.get("tid") or payload.get("id") or "").strip()
    when_str = str(payload.get("when") or "").strip().replace(" ", "T")  # → ISO 8601

    # Normalise to the SePay-compatible shape that handle_sepay_webhook expects.
    # We inject SEPAY_SECRET so the secret check inside that handler passes —
    # the real gate is the apiKey check above.
    adapted = {
        "apikey":          SEPAY_SECRET,
        "transferAmount":  payload.get("amount"),
        "transferType":    str(payload.get("transferType") or "").lower(),
        "description":     str(payload.get("description") or "").strip(),
        "referenceCode":   f"CASSO_{tid}" if tid else None,
        "transactionDate": when_str,
        "currency":        "VND",
        # Resolver fields — casso source uses _account_hint for bankSubAccId
        "_source":         "casso",
        "_account_hint":   str(payload.get("bankSubAccId") or "").strip(),
    }

    await handle_sepay_webhook(adapted)
