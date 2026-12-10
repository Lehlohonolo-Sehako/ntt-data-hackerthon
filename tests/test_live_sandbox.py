"""Live call to the Investec sandbox. Run with: make live  (needs .env)."""

import os
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("INVESTEC_LIVE") != "1", reason="set INVESTEC_LIVE=1"),
]


def test_live_snapshot():
    from dotenv import dotenv_values

    import banking_snapshot as bs

    env = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
    for key in ("INVESTEC_CLIENT_ID", "INVESTEC_CLIENT_SECRET", "INVESTEC_API_KEY"):
        if env.get(key):
            os.environ[key] = env[key]

    out = bs.get_investec_account_snapshot("DEMO-1042")

    assert out["status"] == "ok", out
    assert isinstance(out["available_balance"], float)
    assert out["currency"] == "ZAR"
    assert isinstance(out["message"], str) and out["message"]
    tx = out["latest_transaction"]
    if tx is not None:  # sandbox data rolls daily: check shapes only
        assert set(tx) == {"date", "description", "direction", "amount"}
        assert tx["direction"] in {"credit", "debit"}
