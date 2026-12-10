from datetime import date, datetime, timezone

import pytest

import banking_snapshot as bs
import investec_client as ic
from conftest import load_fixture

ACCOUNTS = load_fixture("accounts.json")["data"]["accounts"]
BALANCE = load_fixture("balance.json")["data"]
TRANSACTIONS = load_fixture("transactions.json")["data"]["transactions"]


@pytest.fixture
def api(monkeypatch):
    calls = {"balance": [], "transactions": []}

    def get_balance(account_id):
        calls["balance"].append(account_id)
        return BALANCE

    def get_transactions(account_id, from_date, to_date):
        calls["transactions"].append((account_id, from_date, to_date))
        return calls.get("tx_override", TRANSACTIONS)

    monkeypatch.setattr(ic, "list_accounts", lambda: ACCOUNTS)
    monkeypatch.setattr(ic, "get_balance", get_balance)
    monkeypatch.setattr(ic, "get_transactions", get_transactions)
    return calls


@pytest.mark.parametrize("alias", ["DEMO-1042", "demo-1042", "  DEMO-1042 "])
def test_demo_alias_resolves_to_first_account(api, alias):
    out = bs.get_investec_account_snapshot(alias)
    assert out["status"] == "ok"
    assert api["balance"] == ["FAKE-ACC-0001"]
    assert out["account_name"] == "Mr J Demo"
    assert out["available_balance"] == 33607.16
    assert out["currency"] == "ZAR"


def test_unknown_alias_not_found_without_balance_call(api):
    out = bs.get_investec_account_snapshot("FAKE-ACC-0001")
    assert out["status"] == "not_found"
    assert api["balance"] == []


def test_latest_debit_is_negative_and_zero_posted_order_skipped(api):
    tx = bs.get_investec_account_snapshot("DEMO-1042")["latest_transaction"]
    assert tx == {
        "date": "2026-12-08",
        "description": "SASOL KURUMAN",
        "direction": "debit",
        "amount": -237.29,
    }


def test_credit_is_positive(api):
    api["tx_override"] = [TRANSACTIONS[0]]
    tx = bs.get_investec_account_snapshot("DEMO-1042")["latest_transaction"]
    assert tx["direction"] == "credit"
    assert tx["amount"] == 25000.0


def test_no_transactions(api):
    api["tx_override"] = []
    out = bs.get_investec_account_snapshot("DEMO-1042")
    assert out["status"] == "ok"
    assert out["latest_transaction"] is None
    assert "no transactions" in out["message"]


def test_message_has_no_account_identifiers(api):
    msg = bs.get_investec_account_snapshot("DEMO-1042")["message"]
    for acc in ACCOUNTS:
        assert acc["accountId"] not in msg
        assert acc["accountNumber"] not in msg
    assert "R33,607.16" in msg
    assert "R237.29" in msg


def test_upstream_error(monkeypatch, api):
    def boom():
        raise ic.InvestecApiError(500, "server error")

    monkeypatch.setattr(ic, "list_accounts", boom)
    out = bs.get_investec_account_snapshot("DEMO-1042")
    assert out["status"] == "upstream_error"
    assert out["available_balance"] is None


def test_unexpected_error_never_raises(monkeypatch, api):
    monkeypatch.setattr(ic, "get_balance", lambda _id: {})  # missing availableBalance
    out = bs.get_investec_account_snapshot("DEMO-1042")
    assert out["status"] == "upstream_error"


def test_not_configured():
    out = bs.get_investec_account_snapshot("DEMO-1042")  # no creds in env
    assert out["status"] == "not_configured"


def test_date_window_is_7_days_in_sast():
    # 23:30 UTC on 9 Dec is 01:30 on 10 Dec in South Africa
    now = datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc)
    from_date, to_date = bs._date_window(now)
    assert to_date == "2026-12-10"
    assert from_date == "2026-12-03"
    assert (date.fromisoformat(to_date) - date.fromisoformat(from_date)).days == 7
