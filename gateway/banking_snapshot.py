"""The get_investec_account_snapshot tool. Never raises; always returns a speakable dict."""

import logging
import os
import re
from datetime import datetime, timedelta, timezone

import investec_client as client  # flat import: same layout as the Lambda zip

logger = logging.getLogger(__name__)

SAST = timezone(timedelta(hours=2))  # South Africa has no DST


def _demo_alias():
    return os.environ.get("DEMO_ACCOUNT_ALIAS", "DEMO-1042").strip().upper()


def _rand(value):
    sign = "-" if value < 0 else ""
    return f"{sign}R{abs(value):,.2f}"


def _date_window(now=None):
    today = (now or datetime.now(SAST)).astimezone(SAST).date()
    return (today - timedelta(days=7)).isoformat(), today.isoformat()


def _latest_transaction(transactions):
    posted = [t for t in transactions if t.get("postedOrder") != 0]
    if not posted:
        return None
    posted.sort(
        key=lambda t: (t.get("transactionDate") or "", t.get("postedOrder") or 0),
        reverse=True,
    )
    t = posted[0]
    credit = t.get("type") == "CREDIT"
    amount = round(abs(float(t.get("amount") or 0)), 2)
    return {
        "date": t.get("transactionDate") or t.get("postingDate"),
        "description": re.sub(r"\s+", " ", t.get("description") or "").strip(),
        "direction": "credit" if credit else "debit",
        "amount": amount if credit else -amount,
    }


def _result(status, message, **fields):
    out = {
        "status": status,
        "account_name": None,
        "available_balance": None,
        "currency": None,
        "latest_transaction": None,
        "message": message,
    }
    out.update(fields)
    return out


def get_investec_account_snapshot(account_alias: str = "DEMO-1042") -> dict:
    if (account_alias or "").strip().upper() != _demo_alias():
        return _result("not_found", "I couldn't find that account.")

    try:
        accounts = client.list_accounts()
        if not accounts:
            return _result("not_found", "I couldn't find that account.")
        account = accounts[0]
        account_id = account["accountId"]

        balance = client.get_balance(account_id)
        from_date, to_date = _date_window()
        latest = _latest_transaction(client.get_transactions(account_id, from_date, to_date))
        available = round(float(balance["availableBalance"]), 2)
    except client.NotConfiguredError:
        logger.warning("Investec credentials not configured")
        return _result("not_configured", "Banking data isn't available right now.")
    except client.InvestecApiError as e:
        logger.warning("Investec API error status=%s", e.status)
        return _result(
            "upstream_error", "I couldn't reach the bank just now. Please try again shortly."
        )
    except Exception as e:  # noqa: BLE001 - tool must never raise
        logger.warning("Unexpected error type=%s", type(e).__name__)
        return _result(
            "upstream_error", "I couldn't reach the bank just now. Please try again shortly."
        )

    message = f"Your available balance is {_rand(available)}."
    if latest:
        message += (
            f" Your most recent transaction was a {latest['direction']} of "
            f"{_rand(abs(latest['amount']))} at {latest['description']} on {latest['date']}."
        )
    else:
        message += " There were no transactions in the last 7 days."

    return _result(
        "ok",
        message,
        account_name=account.get("referenceName") or account.get("accountName"),
        available_balance=available,
        currency=balance.get("currency") or "ZAR",
        latest_transaction=latest,
    )


TOOLS = {"get_investec_account_snapshot": get_investec_account_snapshot}
