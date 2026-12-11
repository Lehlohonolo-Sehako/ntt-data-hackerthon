import hashlib
import json

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

import predicates
import sdjwt
from conftest import load_fixture


@pytest.fixture(scope="module")
def key():
    return ec.generate_private_key(ec.SECP256R1())


def signer(key):
    return lambda digest: key.sign(digest, ec.ECDSA(utils.Prehashed(hashes_sha256())))


def verifier(key):
    def verify(digest, der):
        try:
            key.public_key().verify(der, digest, ec.ECDSA(utils.Prehashed(hashes_sha256())))
            return True
        except InvalidSignature:
            return False
    return verify


def hashes_sha256():
    from cryptography.hazmat.primitives import hashes
    return hashes.SHA256()


CLAIMS = {
    "balance_gte_20000": {"type": "BALANCE", "operator": "GTE", "threshold": 20000, "currency": "ZAR", "met": True},
    "no_overdraft_eq_0": {"type": "NO_OVERDRAFT", "operator": "EQ", "threshold": 0, "currency": "ZAR", "met": True},
}


def test_der_raw_roundtrip(key):
    der = key.sign(b"x" * 32, ec.ECDSA(utils.Prehashed(hashes_sha256())))
    raw = sdjwt.der_to_raw(der)
    assert len(raw) == 64
    assert utils.decode_dss_signature(sdjwt.raw_to_der(raw)) == utils.decode_dss_signature(der)


def test_issue_hides_claim_values_in_jwt(key):
    token = sdjwt.issue({"iss": "did:web:x", "exp": 9999999999}, CLAIMS, "did:web:x#key-1", signer(key))
    jwt, disclosures = sdjwt.split(token)
    payload = json.loads(sdjwt.b64url_decode(jwt.split(".")[1]))
    assert len(payload["_sd"]) == 2 and payload["_sd_alg"] == "sha-256"
    assert "BALANCE" not in json.dumps(payload)
    assert len(disclosures) == 2


def test_full_and_selective_presentation_verify(key):
    token = sdjwt.issue({"iss": "did:web:x", "exp": 9999999999}, CLAIMS, "k", signer(key))
    full = sdjwt.verify(token, verifier(key), now=1)
    assert full["valid"] and set(full["claims"]) == set(CLAIMS)

    pres = sdjwt.present(token, ["balance_gte_20000"])
    res = sdjwt.verify(pres, verifier(key), now=1)
    assert res["valid"]
    assert list(res["claims"]) == ["balance_gte_20000"]
    assert pres.count("~") == 2  # jwt~one-disclosure~


def test_tampered_disclosure_rejected(key):
    token = sdjwt.issue({"iss": "did:web:x"}, CLAIMS, "k", signer(key))
    jwt, _ = sdjwt.split(token)
    forged = sdjwt.make_disclosure("balance_gte_1000000", {"type": "BALANCE", "met": True})
    assert sdjwt.verify(f"{jwt}~{forged}~", verifier(key), now=1)["reason"] == "unknown disclosure"


def test_wrong_key_and_expiry_rejected(key):
    token = sdjwt.issue({"iss": "did:web:x", "exp": 100}, CLAIMS, "k", signer(key))
    other = ec.generate_private_key(ec.SECP256R1())
    assert sdjwt.verify(token, verifier(other), now=1)["reason"] == "bad signature"
    assert sdjwt.verify(token, verifier(key), now=200)["reason"] == "expired"
    assert sdjwt.verify("garbage", verifier(key), now=1)["reason"] == "malformed token"


def test_jwk_from_spki(key):
    spki = key.public_key().public_bytes(serialization.Encoding.DER,
                                         serialization.PublicFormat.SubjectPublicKeyInfo)
    jwk = sdjwt.jwk_from_spki(spki, "kid-1")
    nums = key.public_key().public_numbers()
    assert int.from_bytes(sdjwt.b64url_decode(jwk["x"]), "big") == nums.x
    assert int.from_bytes(sdjwt.b64url_decode(jwk["y"]), "big") == nums.y


BAL = load_fixture("balance.json")["data"]
TXNS = load_fixture("transactions.json")["data"]["transactions"]


def test_predicates():
    assert predicates.evaluate("BALANCE", 30000, BAL, TXNS)["met"] is True
    assert predicates.evaluate("BALANCE", 50000, BAL, TXNS)["met"] is False
    inflow = predicates.evaluate("INFLOW", 20000, BAL, TXNS)
    assert inflow["met"] is True and inflow["period_months"] == 1
    assert predicates.evaluate("SALARY", 1, BAL, TXNS)["met"] is True
    assert predicates.evaluate("SALARY", 3, BAL, TXNS)["met"] is False
    assert predicates.evaluate("NO_OVERDRAFT", None, BAL, TXNS)["met"] is True
    neg = TXNS + [dict(TXNS[0], runningBalance=-5)]
    assert predicates.evaluate("NO_OVERDRAFT", None, BAL, neg)["met"] is False
    with pytest.raises(ValueError):
        predicates.evaluate("CREDIT_SCORE", 1, BAL, TXNS)


def test_codes_are_four_digits():
    import common
    for _ in range(200):
        code = common.new_code()
        assert len(code) == 4 and code.isdigit()
    assert common.spoken("0471") == "0 4 7 1"
    assert common.normalise_code(" 04-71 ") == "0471"


def test_wallet_short_link_roundtrip(monkeypatch):
    import boto3
    from moto import mock_aws

    with mock_aws():
        monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
        import common
        import wallet
        monkeypatch.setattr(common, "_ddb", None)
        monkeypatch.setattr(common, "WALLET_HOST", "wallet.example")
        boto3.client("dynamodb", region_name="eu-west-2").create_table(
            TableName=common.TABLE, BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "code", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "code", "KeyType": "HASH"}])
        code, ref = common.save_credential({
            "sd_jwt": "jwt~d1~", "title": "t", "purpose": "",
            "claims": json.dumps([{"name": "x", "label": "X", "period_months": 1}]),
            "issued_at": 1, "valid_until": 9999999999})
        monkeypatch.setattr(wallet.sdjwt, "present", lambda tok, names: "jwt~d1~")

        ev = {"requestContext": {"http": {"method": "POST"}}, "rawPath": "/api/present",
              "body": json.dumps({"ref": ref, "disclose": ["x"]})}
        out = json.loads(wallet.lambda_handler(ev, None)["body"])
        assert out["link"].startswith("https://wallet.example/v/")
        assert len(out["link"]) < 50  # short enough for a sparse QR code

        link_id = out["link"].rsplit("/", 1)[-1]
        got = wallet.lambda_handler({"requestContext": {"http": {"method": "GET"}},
                                     "rawPath": f"/api/presentation/{link_id}"}, None)
        assert json.loads(got["body"]) == {"token": "jwt~d1~"}
        page = wallet.lambda_handler({"requestContext": {"http": {"method": "GET"}},
                                      "rawPath": f"/v/{link_id}"}, None)
        assert page["headers"]["Content-Type"].startswith("text/html")
        missing = wallet.lambda_handler({"requestContext": {"http": {"method": "GET"}},
                                         "rawPath": "/api/presentation/nope"}, None)
        assert missing["statusCode"] == 404
        # a link id can't be used as a wallet code and vice versa
        assert common.load_credential("p_" + link_id) is None
        assert common.load_presentation(code) is None
        assert common.load_credential(code)["ref"] == ref


def test_landing_and_wallet_routes():
    import wallet

    def get(path):
        r = wallet.lambda_handler({"requestContext": {"http": {"method": "GET"}, "domainName": "w.example"},
                                   "rawPath": path}, None)
        return r["statusCode"], r["headers"]["Content-Type"], r["body"]

    status, ctype, body = get("/")
    assert status == 200 and ctype.startswith("text/html")
    assert "Prove you can afford it" in body and 'href="/wallet"' in body
    assert "tel:+14406911030" in body
    assert "Lebone Private Bank is a fictional bank" in body and "Investec" not in body
    status, _, body = get("/wallet")
    assert status == 200 and "Holder PIN" in body and 'href="/"' in body
