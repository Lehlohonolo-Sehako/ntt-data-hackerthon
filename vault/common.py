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
