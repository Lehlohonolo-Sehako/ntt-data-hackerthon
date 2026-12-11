import json
import time

import boto3
import pytest
from moto import mock_aws


@pytest.fixture
def aws(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
        import common
        monkeypatch.setattr(common, "_ddb", None)
        monkeypatch.setattr(common, "_holder_secret", None)
        boto3.client("dynamodb", region_name="eu-west-2").create_table(
            TableName=common.TABLE, BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "code", "AttributeType": "S"},
                                  {"AttributeName": "holder", "AttributeType": "S"},
                                  {"AttributeName": "started_at", "AttributeType": "N"}],
            KeySchema=[{"AttributeName": "code", "KeyType": "HASH"}],
            GlobalSecondaryIndexes=[{"IndexName": "holder-index",
                                     "KeySchema": [{"AttributeName": "holder", "KeyType": "HASH"},
                                                   {"AttributeName": "started_at", "KeyType": "RANGE"}],
                                     "Projection": {"ProjectionType": "ALL"}}])
        arn = boto3.client("secretsmanager", region_name="eu-west-2").create_secret(
            Name="holder", SecretString=json.dumps({"pin": "246810", "session_key": "k" * 48}))["ARN"]
        monkeypatch.setattr(common, "HOLDER_SECRET_ARN", arn)
        yield common


def test_mask_number():
    import calls
    assert calls.mask_number("+14406911030") == "•••• 1030"
    assert calls.mask_number(None) is None


def test_record_turns_and_attach_credential(aws):
    import calls
    calls.record_turn("c-1", "What's my balance?", "R33,607.16.", caller_number="+27821234567",
                      channel="VOICE")
    calls.record_turn("c-1", "Prove it", "Your credential is ready.")
    calls.attach_credential("c-1", "0471", "ref123", ["Available balance of at least R20,000"])
    call = calls.get_call("c-1")
    assert call["status"] == "active"
    assert call["caller"] == "•••• 4567"  # full number never stored
    assert [t["role"] for t in call["turns"]] == ["caller", "agent", "caller", "agent"]
    assert call["credentials"][0]["code"] == "0471"
    assert call["credentials"][0]["ref"] == "ref123"
    calls.record_turn("c-1", "No, that's all", "Goodbye.", action="Complete")
    assert calls.get_call("c-1")["status"] == "ended"
    assert [c["id"] for c in calls.list_calls()] == ["c-1"]
    assert calls.get_call("c-1", holder="SOMEONE-ELSE") is None


def test_stale_active_call_shows_ended(aws):
    import calls
    calls.record_turn("c-2", "hi", "hello", channel="CHAT")
    aws.table().update_item(Key={"code": "call_c-2"}, UpdateExpression="SET last_activity = :t",
                            ExpressionAttributeValues={":t": int(time.time()) - 600})
    call = calls.get_call("c-2")
    assert call["status"] == "ended" and call["caller"] == "Chat"


def test_holder_session(aws):
    assert aws.check_pin("246810") and not aws.check_pin("000000") and not aws.check_pin(None)
    token = aws.new_session("DEMO-1042")
    assert aws.session_holder(token) == "DEMO-1042"
    body, sig = token.rsplit(".", 1)
    assert aws.session_holder(body + "." + sig[:-2] + "AA") is None
    assert aws.session_holder("garbage") is None


def test_wallet_call_endpoints_require_pin(aws, monkeypatch):
    import calls
    import wallet
    monkeypatch.setattr(wallet.time, "sleep", lambda s: None)
    calls.record_turn("c-3", "hello", "hi there", caller_number="+14406911030")

    def call(method, path, body=None, token=None):
        ev = {"requestContext": {"http": {"method": method}, "domainName": "w.example"},
              "rawPath": path, "headers": {"authorization": f"Bearer {token}"} if token else {},
              "body": json.dumps(body) if body else None}
        r = wallet.lambda_handler(ev, None)
        return r["statusCode"], json.loads(r["body"])

    assert call("GET", "/api/calls")[0] == 401
    assert call("POST", "/api/holder/login", {"pin": "nope"})[0] == 401
    status, login = call("POST", "/api/holder/login", {"pin": "246810"})
    assert status == 200
    status, listing = call("GET", "/api/calls", token=login["session"])
    assert status == 200 and listing["calls"][0]["id"] == "c-3"
    status, detail = call("GET", "/api/calls/c-3", token=login["session"])
    assert detail["turns"][1]["text"] == "hi there" and detail["caller"] == "•••• 1030"
    assert call("GET", "/api/calls/unknown", token=login["session"])[0] == 404


def test_agent_passes_call_id_to_credential_tool(monkeypatch):
    import voice_agent
    seen = {}

    class FakeBedrock:
        def __init__(self):
            self.n = 0

        def converse(self, **kw):
            self.n += 1
            if self.n == 1:
                return {"output": {"message": {"role": "assistant", "content": [{"toolUse": {
                    "toolUseId": "t1", "name": "issue_financial_credential",
                    "input": {"claims": [{"type": "BALANCE", "threshold": 20000}]}}}]}}}
            return {"output": {"message": {"role": "assistant",
                                           "content": [{"text": "Your code is A B C."}]}}}

    def fake_gateway(name, args):
        seen["name"], seen["args"] = name, args
        return {"status": "ok", "wallet_code": "ABC-DEF"}

    monkeypatch.setattr(voice_agent, "_bedrock", FakeBedrock())
    monkeypatch.setattr(voice_agent, "call_gateway_tool", fake_gateway)
    monkeypatch.delenv("TABLE_NAME", raising=False)
    out = voice_agent.lambda_handler({"inputTranscript": "prove my balance", "sessionState": {
        "sessionAttributes": {"contactId": "contact-123", "channel": "VOICE"}}}, None)
    assert seen["name"] == "vault___issue_financial_credential"
    assert seen["args"]["call_id"] == "contact-123"
    assert seen["args"]["account_alias"] == "DEMO-1042"
    assert out["messages"][0]["content"] == "Your code is A B C."


def _cred(**extra):
    return dict({"sd_jwt": "jwt~d~", "title": "t", "purpose": "", "issued_at": 1,
                 "valid_until": int(time.time()) + 86400 * 180,
                 "claims": json.dumps([{"name": "x", "label": "X", "period_months": 1}])}, **extra)


def test_codes_are_unique_among_active_credentials(aws, monkeypatch):
    first, _ = aws.save_credential(_cred())
    picks = iter([first, first, "0042"])  # first two collide with the active code
    monkeypatch.setattr(aws, "new_code", lambda: next(picks))
    second, _ = aws.save_credential(_cred())
    assert second == "0042"


def test_expired_code_can_be_reused_and_ref_outlives_code(aws, monkeypatch):
    code, ref = aws.save_credential(_cred())
    aws.table().update_item(Key={"code": aws.CODE_PREFIX + code}, UpdateExpression="SET expires_at = :t",
                            ExpressionAttributeValues={":t": int(time.time()) - 1})
    assert aws.load_credential(code) is None          # code lapsed after 24h
    assert aws.load_by_ref(ref)["ref"] == ref         # credential still reachable by ref
    monkeypatch.setattr(aws, "new_code", lambda: code)
    again, ref2 = aws.save_credential(_cred())        # lapsed code may be handed out again
    assert again == code and aws.load_credential(code)["ref"] == ref2


def test_code_space_exhausted(aws, monkeypatch):
    code, _ = aws.save_credential(_cred())
    monkeypatch.setattr(aws, "new_code", lambda: code)
    with pytest.raises(aws.CodeSpaceExhausted):
        aws.save_credential(_cred(), attempts=3)


def test_wrong_codes_lock_out_after_five(aws):
    import wallet

    def lookup(code, ip="203.0.113.7"):
        ev = {"requestContext": {"http": {"method": "GET", "sourceIp": ip}, "domainName": "w"},
              "rawPath": "/api/credential", "queryStringParameters": {"code": code}}
        return wallet.lambda_handler(ev, None)["statusCode"]

    good, _ = aws.save_credential(_cred())
    wrong = "0000" if good != "0000" else "0001"
    assert [lookup(wrong) for _ in range(5)] == [404] * 5
    assert lookup(good) == 429                        # locked, even with the right code
    assert lookup(good, ip="198.51.100.9") == 200     # other callers unaffected
    aws.table().update_item(Key={"code": aws.LOCK_PREFIX + "203.0.113.7"},
                            UpdateExpression="SET expires_at = :t",
                            ExpressionAttributeValues={":t": int(time.time()) - 1})
    assert lookup(good) == 200                        # window over


def test_invented_wallet_codes_never_reach_the_caller(monkeypatch):
    import voice_agent

    replies = iter(["Your wallet code is 37147532.", "Your wallet code is 9999."])

    class LyingBedrock:
        def converse(self, **kw):
            return {"output": {"message": {"role": "assistant", "content": [{"text": next(replies)}]}}}

    monkeypatch.setattr(voice_agent, "_bedrock", LyingBedrock())
    reply, action = voice_agent.run_turn([], "prove my balance is over R20,000")
    assert reply == voice_agent.NO_CODE_REPLY and action is None


def test_invented_code_check_is_specific():
    import voice_agent as v
    assert v._invented_code("Enter the 4-digit code 1 7 3 2.", set())
    assert not v._invented_code("Enter the 4-digit code 1 7 3 2.", {"1732"})
    assert not v._invented_code("Your balance is R33,607.16 as of 2026-12-10.", set())
    assert not v._invented_code("Your code is ready: 1 7 3 2, issued 2026-12-10.", {"1732"})


def test_agent_retries_after_invented_code_then_uses_real_one(monkeypatch):
    import voice_agent
    steps = iter([
        {"content": [{"text": "Your wallet code is 5555."}]},
        {"content": [{"toolUse": {"toolUseId": "t1", "name": "issue_financial_credential",
                                  "input": {"claims": [{"type": "BALANCE"}]}}}]},
        {"content": [{"text": "Done. Enter the 4-digit code 1 7 3 2."}]},
    ])

    class Bedrock:
        def converse(self, **kw):
            return {"output": {"message": dict(role="assistant", **next(steps))}}

    monkeypatch.setattr(voice_agent, "_bedrock", Bedrock())
    monkeypatch.setattr(voice_agent, "call_gateway_tool",
                        lambda name, args: {"status": "ok", "wallet_code": "1732"})
    reply, _ = voice_agent.run_turn([], "prove my balance")
    assert reply == "Done. Enter the 4-digit code 1 7 3 2."
