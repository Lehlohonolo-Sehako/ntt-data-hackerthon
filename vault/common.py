"""Shared AWS plumbing for the credential vault: KMS signing, DynamoDB storage, codes."""

import os
import secrets
import time

import boto3

import sdjwt

REGION = os.environ.get("AWS_REGION", "eu-west-2")
KMS_KEY_ID = os.environ.get("KMS_KEY_ID", "alias/investec-vault-issuer")
TABLE = os.environ.get("TABLE_NAME", "investec-vault-credentials")
WALLET_HOST = os.environ.get("WALLET_HOST", "localhost")
CODE_ALPHABET = "ACDEFGHJKMNPQRTUVWXY34679"  # no 0/O, 1/I/L, 2/Z, 5/S, 8/B: easy to say and hear
CODE_TTL_SECONDS = 7 * 24 * 3600
LINK_TTL_SECONDS = 30 * 24 * 3600
LINK_PREFIX = "p_"  # presentation links share the table; codes are 6 alphanumerics

_kms = None
_ddb = None
_jwk = None


def kms():
    global _kms
    if _kms is None:
        _kms = boto3.client("kms", region_name=REGION)
    return _kms


def table():
    global _ddb
    if _ddb is None:
        _ddb = boto3.resource("dynamodb", region_name=REGION).Table(TABLE)
    return _ddb


def issuer_did():
    return f"did:web:{WALLET_HOST}"


def kid():
    return f"{issuer_did()}#key-1"


def sign_digest(digest: bytes) -> bytes:
    return kms().sign(KeyId=KMS_KEY_ID, Message=digest, MessageType="DIGEST",
                      SigningAlgorithm="ECDSA_SHA_256")["Signature"]


def verify_digest(digest: bytes, der_signature: bytes) -> bool:
    try:
        return kms().verify(KeyId=KMS_KEY_ID, Message=digest, MessageType="DIGEST",
                            Signature=der_signature, SigningAlgorithm="ECDSA_SHA_256")["SignatureValid"]
    except kms().exceptions.KMSInvalidSignatureException:
        return False


def public_jwk():
    global _jwk
    if _jwk is None:
        spki = kms().get_public_key(KeyId=KMS_KEY_ID)["PublicKey"]
        _jwk = sdjwt.jwk_from_spki(spki, kid())
    return _jwk


def new_code():
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
    return f"{raw[:3]}-{raw[3:]}"


def spoken(code):
    return " ".join(ch for ch in code if ch != "-")


def normalise_code(code):
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def save_credential(item):
    item = dict(item)
    item["code"] = normalise_code(item["code"])
    item["expires_at"] = int(time.time()) + CODE_TTL_SECONDS
    table().put_item(Item=item)


def load_credential(code):
    item = table().get_item(Key={"code": normalise_code(code)}).get("Item")
    if item and int(item.get("expires_at", 0)) < time.time():
        return None
    return item


def save_presentation(token):
    """Store a presentation token under a short unguessable id; return the id."""
    link_id = secrets.token_urlsafe(8)  # ~64 bits
    table().put_item(Item={"code": LINK_PREFIX + link_id, "token": token,
                           "expires_at": int(time.time()) + LINK_TTL_SECONDS})
    return link_id


def load_presentation(link_id):
    if not link_id or len(link_id) > 32:
        return None
    item = table().get_item(Key={"code": LINK_PREFIX + link_id}).get("Item")
    if not item or int(item.get("expires_at", 0)) < time.time():
        return None
    return item["token"]


# --- Holder session (PIN-gated call history) -----------------------------------------------
HOLDER_SECRET_ARN = os.environ.get("HOLDER_SECRET_ARN", "")
SESSION_TTL_SECONDS = 12 * 3600
_holder_secret = None


def holder_secret():
    """{"pin": ..., "session_key": ...} from Secrets Manager, or None when not configured."""
    global _holder_secret
    if _holder_secret is None and HOLDER_SECRET_ARN:
        import json as _json
        raw = boto3.client("secretsmanager", region_name=REGION).get_secret_value(
            SecretId=HOLDER_SECRET_ARN)["SecretString"]
        _holder_secret = _json.loads(raw)
    if not _holder_secret or not _holder_secret.get("pin") or _holder_secret["pin"] == "REPLACE_ME":
        return None
    return _holder_secret


def _sign(data: bytes, key: str) -> str:
    import hmac
    import hashlib
    return sdjwt.b64url(hmac.new(key.encode(), data, hashlib.sha256).digest())


def check_pin(pin):
    import hmac
    secret = holder_secret()
    return bool(secret) and hmac.compare_digest(str(pin or ""), str(secret["pin"]))


def new_session(holder):
    import json as _json
    secret = holder_secret()
    body = sdjwt.b64url(_json.dumps({"h": holder, "exp": int(time.time()) + SESSION_TTL_SECONDS}).encode())
    return f"{body}.{_sign(body.encode(), secret['session_key'])}"


def session_holder(token):
    """Return the holder for a valid session token, else None."""
    import hmac
    import json as _json
    secret = holder_secret()
    if not secret or not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(sig, _sign(body.encode(), secret["session_key"])):
        return None
    try:
        claims = _json.loads(sdjwt.b64url_decode(body))
    except ValueError:
        return None
    return claims.get("h") if int(claims.get("exp", 0)) > time.time() else None
