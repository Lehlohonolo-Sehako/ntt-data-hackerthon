"""Minimal read-only Investec Open API client (stdlib + boto3 only).

Credentials come from Secrets Manager (INVESTEC_SECRET_ARN) in Lambda, or from
environment variables (.env) locally. Never log tokens or credentials.
"""

import base64
import json
import logging
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

BASE_URL = os.environ.get(
    "INVESTEC_BASE_URL", "https://openapisandbox.investec.com"
).rstrip("/")
HTTP_TIMEOUT_SECONDS = 4
_PLACEHOLDER = "REPLACE_ME"

_credentials_cache = None
_token_cache = {"token": None, "expires_at": 0.0}


class NotConfiguredError(Exception):
    """Credentials are missing or still placeholders."""


class InvestecApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"Investec API error {status}: {detail}")
        self.status = status
        self.detail = detail


def _reset_caches():
    """Test helper: clear cached credentials and token."""
    global _credentials_cache
    _credentials_cache = None
    _token_cache["token"] = None
    _token_cache["expires_at"] = 0.0


def load_credentials():
    global _credentials_cache
    if _credentials_cache is not None:
        return _credentials_cache

    secret_arn = os.environ.get("INVESTEC_SECRET_ARN")
    if secret_arn:
        import boto3  # bundled in the Lambda runtime

        client = boto3.client("secretsmanager")
        secret = json.loads(client.get_secret_value(SecretId=secret_arn)["SecretString"])
        creds = (secret.get("client_id"), secret.get("client_secret"), secret.get("api_key"))
    else:
        creds = (
            os.environ.get("INVESTEC_CLIENT_ID"),
            os.environ.get("INVESTEC_CLIENT_SECRET"),
            os.environ.get("INVESTEC_API_KEY"),
        )

    if any(not v or v == _PLACEHOLDER for v in creds):
        raise NotConfiguredError("Investec credentials are not configured")
    _credentials_cache = creds
    return creds


def _http(method, url, headers, data=None):
    """The only function that touches the network. Returns (status, body_text)."""
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
        raise InvestecApiError(0, "network error") from e


def _parse(status, body_text):
    if 200 <= status < 300:
        return json.loads(body_text)
    try:
        detail = json.loads(body_text) if body_text else ""
    except ValueError:
        detail = body_text  # e.g. plain text 400 for an invalid accountId
    raise InvestecApiError(status, str(detail))


def get_token():
    now = time.time()
    if _token_cache["token"] and now < _token_cache["expires_at"] - 60:
        return _token_cache["token"]

    client_id, client_secret, api_key = load_credentials()
    basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    headers = {
        "Authorization": f"Basic {basic}",
        "x-api-key": api_key,
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    body = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode()
    status, text = _http("POST", f"{BASE_URL}/identity/v2/oauth2/token", headers, body)
    logger.info("token request status=%s", status)
    payload = _parse(status, text)

    try:
        expires_in = int(payload.get("expires_in", 1799))
    except (TypeError, ValueError):
        expires_in = 1799
    _token_cache["token"] = payload["access_token"]
    _token_cache["expires_at"] = now + expires_in
    return _token_cache["token"]


def _get(path, params=None):
    url = f"{BASE_URL}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)

    for attempt in range(2):
        headers = {"Authorization": f"Bearer {get_token()}", "Accept": "application/json"}
        status, text = _http("GET", url, headers)
        logger.info("GET %s status=%s", path, status)
        if status == 401 and attempt == 0:
            _token_cache["token"] = None
            _token_cache["expires_at"] = 0.0
            continue
        return _parse(status, text)
    raise InvestecApiError(401, "unauthorised")  # pragma: no cover


def _q(segment):
    return urllib.parse.quote(str(segment), safe="")


def list_accounts():
    return _get("/za/pb/v1/accounts")["data"]["accounts"]


def get_balance(account_id):
    return _get(f"/za/pb/v1/accounts/{_q(account_id)}/balance")["data"]


def get_transactions(account_id, from_date, to_date):
    data = _get(
        f"/za/pb/v1/accounts/{_q(account_id)}/transactions",
        {"fromDate": from_date, "toDate": to_date},
    )["data"]
    return data.get("transactions", [])
