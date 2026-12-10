import base64
import json
import urllib.parse

import boto3
import pytest
from moto import mock_aws

import investec_client as ic
from conftest import load_fixture


class FakeHttp:
    """Scripted replacement for investec_client._http."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, data=None):
        self.calls.append({"method": method, "url": url, "headers": headers, "data": data})
        return self.responses.pop(0)


def token(expires_in=1799):
    return 200, json.dumps({"access_token": "tok", "token_type": "Bearer", "expires_in": expires_in})


def test_token_request_headers_and_body(monkeypatch, fake_creds):
    http = FakeHttp([token(), (200, json.dumps(load_fixture("accounts.json")))])
    monkeypatch.setattr(ic, "_http", http)

    ic.list_accounts()

    tok = http.calls[0]
    expected = base64.b64encode(b"test-client:test-secret").decode()
    assert tok["method"] == "POST"
    assert tok["url"].endswith("/identity/v2/oauth2/token")
    assert tok["headers"]["Authorization"] == f"Basic {expected}"
    assert tok["headers"]["x-api-key"] == "test-api-key"
    body = urllib.parse.parse_qs(tok["data"].decode())
    assert body == {"grant_type": ["client_credentials"]}
    assert "scope" not in body
    assert http.calls[1]["headers"]["Authorization"] == "Bearer tok"


@pytest.mark.parametrize("expires_in", ["1799", 1799])
def test_token_cached_and_expires_in_string_or_int(monkeypatch, fake_creds, expires_in):
    accounts = (200, json.dumps(load_fixture("accounts.json")))
    http = FakeHttp([token(expires_in), accounts, accounts])
    monkeypatch.setattr(ic, "_http", http)

    ic.list_accounts()
    ic.list_accounts()

    token_calls = [c for c in http.calls if c["method"] == "POST"]
    assert len(token_calls) == 1


def test_401_empty_body_raises(monkeypatch, fake_creds):
    monkeypatch.setattr(ic, "_http", FakeHttp([(401, "")]))
    with pytest.raises(ic.InvestecApiError) as e:
        ic.get_token()
    assert e.value.status == 401


def test_400_plain_text_body_raises_with_detail(monkeypatch, fake_creds):
    monkeypatch.setattr(ic, "_http", FakeHttp([token(), (400, "Invalid accountId supplied")]))
    with pytest.raises(ic.InvestecApiError) as e:
        ic.get_balance("nope")
    assert e.value.status == 400
    assert "Invalid accountId" in e.value.detail


def test_transactions_url_has_date_params(monkeypatch, fake_creds):
    http = FakeHttp([token(), (200, json.dumps(load_fixture("transactions.json")))])
    monkeypatch.setattr(ic, "_http", http)

    txs = ic.get_transactions("FAKE-ACC-0001", "2026-12-03", "2026-12-10")

    url = http.calls[1]["url"]
    assert "fromDate=2026-12-03" in url and "toDate=2026-12-10" in url
    assert len(txs) == 3


def test_401_on_data_call_refreshes_token_once(monkeypatch, fake_creds):
    http = FakeHttp([
        token(), (401, ""),
        token(), (200, json.dumps(load_fixture("accounts.json"))),
    ])
    monkeypatch.setattr(ic, "_http", http)

    ic.list_accounts()

    assert [c["method"] for c in http.calls] == ["POST", "GET", "POST", "GET"]


def test_401_twice_raises(monkeypatch, fake_creds):
    http = FakeHttp([token(), (401, ""), token(), (401, "")])
    monkeypatch.setattr(ic, "_http", http)
    with pytest.raises(ic.InvestecApiError):
        ic.list_accounts()


def test_placeholder_credentials_not_configured(monkeypatch):
    monkeypatch.setenv("INVESTEC_CLIENT_ID", "REPLACE_ME")
    monkeypatch.setenv("INVESTEC_CLIENT_SECRET", "x")
    monkeypatch.setenv("INVESTEC_API_KEY", "y")
    with pytest.raises(ic.NotConfiguredError):
        ic.load_credentials()


def test_missing_credentials_not_configured():
    with pytest.raises(ic.NotConfiguredError):
        ic.load_credentials()


@mock_aws
def test_secrets_manager_path(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
    sm = boto3.client("secretsmanager", region_name="eu-west-2")
    arn = sm.create_secret(
        Name="investec-test",
        SecretString=json.dumps({"client_id": "a", "client_secret": "b", "api_key": "c"}),
    )["ARN"]
    monkeypatch.setenv("INVESTEC_SECRET_ARN", arn)

    assert ic.load_credentials() == ("a", "b", "c")
