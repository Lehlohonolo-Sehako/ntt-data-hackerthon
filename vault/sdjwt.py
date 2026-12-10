"""Minimal SD-JWT VC (ES256) helpers, compatible with tshepo-vault's format.

Format: <issuer-jwt>~<disclosure-1>~...~  where each disclosure is
BASE64URL(JSON([salt, claim_name, claim_value])) and the JWT payload carries only
their SHA-256 digests in `_sd`. Signing is delegated to a callable (AWS KMS in
production) so the private key never leaves the HSM.

Stdlib only.
"""

import base64
import hashlib
import json
import secrets


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _json(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()


def make_disclosure(name, value, salt=None):
    salt = salt or b64url(secrets.token_bytes(16))
    return b64url(_json([salt, name, value]))


def disclosure_digest(disclosure: str) -> str:
    return b64url(hashlib.sha256(disclosure.encode()).digest())


def parse_disclosure(disclosure: str):
    salt, name, value = json.loads(b64url_decode(disclosure))
    return salt, name, value


# --- ECDSA signature encoding (KMS returns DER; JWS ES256 needs raw r||s) ---------------

def der_to_raw(der: bytes, size: int = 32) -> bytes:
    if der[0] != 0x30:
        raise ValueError("not a DER sequence")
    idx = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    out = b""
    for _ in range(2):
        if der[idx] != 0x02:
            raise ValueError("expected DER integer")
        length = der[idx + 1]
        value = der[idx + 2: idx + 2 + length].lstrip(b"\x00")
        if len(value) > size:
            raise ValueError("integer too large")
        out += value.rjust(size, b"\x00")
        idx += 2 + length
    return out


def raw_to_der(raw: bytes) -> bytes:
    half = len(raw) // 2

    def enc_int(b: bytes) -> bytes:
        b = b.lstrip(b"\x00") or b"\x00"
        if b[0] & 0x80:
            b = b"\x00" + b
        return b"\x02" + bytes([len(b)]) + b

    body = enc_int(raw[:half]) + enc_int(raw[half:])
    return b"\x30" + bytes([len(body)]) + body


def jwk_from_spki(spki_der: bytes, kid: str) -> dict:
    """P-256 SubjectPublicKeyInfo ends with the uncompressed point 04||X||Y."""
    point = spki_der[-65:]
    if point[0] != 0x04:
        raise ValueError("expected uncompressed EC point")
    return {"kty": "EC", "crv": "P-256", "x": b64url(point[1:33]), "y": b64url(point[33:65]),
            "kid": kid, "use": "sig", "alg": "ES256"}


# --- Issue / present / verify ----------------------------------------------------------

def issue(payload: dict, claims: dict, kid: str, sign_digest) -> str:
    """Build an SD-JWT with every entry of `claims` selectively disclosable.

    sign_digest(sha256_digest_bytes) -> DER ECDSA signature.
    Returns the full issuance: <jwt>~<d1>~<d2>~...~
    """
    disclosures = [make_disclosure(name, value) for name, value in claims.items()]
    body = dict(payload)
    body["_sd"] = sorted(disclosure_digest(d) for d in disclosures)
    body["_sd_alg"] = "sha-256"
    header = {"alg": "ES256", "typ": "vc+sd-jwt", "kid": kid}
    signing_input = f"{b64url(_json(header))}.{b64url(_json(body))}"
    der = sign_digest(hashlib.sha256(signing_input.encode()).digest())
    jwt = f"{signing_input}.{b64url(der_to_raw(der))}"
    return "~".join([jwt, *disclosures]) + "~"


def split(token: str):
    parts = token.strip().split("~")
    jwt, disclosures = parts[0], [p for p in parts[1:] if p]
    return jwt, disclosures


def present(issuance: str, disclose_names) -> str:
    """Keep only the disclosures whose claim name is in `disclose_names`."""
    jwt, disclosures = split(issuance)
    keep = [d for d in disclosures if parse_disclosure(d)[1] in set(disclose_names)]
    return "~".join([jwt, *keep]) + "~"


def verify(token: str, verify_digest, now: int) -> dict:
    """Verify signature, expiry and disclosures.

    verify_digest(sha256_digest_bytes, der_signature) -> bool.
    Returns {"valid": bool, "reason": str, "payload": {...}, "claims": {...}}.
    """
    try:
        jwt, disclosures = split(token)
        h64, p64, s64 = jwt.split(".")
        header = json.loads(b64url_decode(h64))
        payload = json.loads(b64url_decode(p64))
    except Exception:  # noqa: BLE001
        return {"valid": False, "reason": "malformed token", "payload": {}, "claims": {}}

    if header.get("alg") != "ES256":
        return {"valid": False, "reason": "unsupported alg", "payload": payload, "claims": {}}
    digest = hashlib.sha256(f"{h64}.{p64}".encode()).digest()
    try:
        sig_ok = verify_digest(digest, raw_to_der(b64url_decode(s64)))
    except Exception:  # noqa: BLE001
        sig_ok = False
    if not sig_ok:
        return {"valid": False, "reason": "bad signature", "payload": payload, "claims": {}}
    if payload.get("exp") and now > payload["exp"]:
        return {"valid": False, "reason": "expired", "payload": payload, "claims": {}}

    allowed = set(payload.get("_sd", []))
    claims = {}
    for d in disclosures:
        if disclosure_digest(d) not in allowed:
            return {"valid": False, "reason": "unknown disclosure", "payload": payload, "claims": {}}
        _, name, value = parse_disclosure(d)
        claims[name] = value
    return {"valid": True, "reason": "ok", "payload": payload, "claims": claims}
