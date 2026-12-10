import json
from types import SimpleNamespace

import pytest

import banking_snapshot as bs
import lambda_function as lf


def ctx(name):
    return SimpleNamespace(client_context=SimpleNamespace(custom={"bedrockAgentCoreToolName": name}))


@pytest.fixture
def stub_tool(monkeypatch):
    seen = []

    def fake(account_alias: str = "DEMO-1042"):
        seen.append(account_alias)
        return {"status": "ok", "message": "hi"}

    monkeypatch.setitem(bs.TOOLS, "get_investec_account_snapshot", fake)
    return seen


def test_prefixed_name_dispatches(stub_tool):
    out = lf.lambda_handler({"account_alias": "DEMO-1042"},
                            ctx("investec___get_investec_account_snapshot"))
    assert out["status"] == "ok"
    assert stub_tool == ["DEMO-1042"]


def test_missing_client_context_uses_default(stub_tool):
    out = lf.lambda_handler({"account_alias": "DEMO-1042"}, SimpleNamespace(client_context=None))
    assert out["status"] == "ok"


def test_none_event_and_extra_args_ignored(stub_tool):
    lf.lambda_handler(None, None)
    lf.lambda_handler({"account_alias": "DEMO-1042", "junk": 1}, None)
    assert stub_tool == ["DEMO-1042", "DEMO-1042"]


def test_unknown_tool():
    out = lf.lambda_handler({}, ctx("investec___transfer_money"))
    assert out == {"status": "error", "message": "Unknown tool"}


def test_real_result_is_json_serialisable():
    out = lf.lambda_handler({"account_alias": "DEMO-1042"}, None)  # not_configured path
    json.dumps(out)
    assert out["status"] == "not_configured"
