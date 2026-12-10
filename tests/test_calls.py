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
    calls.attach_credential("c-1", "ABC-DEF", ["Available balance of at least R20,000"])
    call = calls.get_call("c-1")
    assert call["status"] == "active"
    assert call["caller"] == "•••• 4567"  # full number never stored
    assert [t["role"] for t in call["turns"]] == ["caller", "agent", "caller", "agent"]
    assert call["credentials"][0]["code"] == "ABCDEF"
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
