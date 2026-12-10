"""AgentCore Gateway Lambda target: issue a verifiable financial credential.

Tool: issue_financial_credential(account_alias, claims=[{type, threshold?}], purpose?)
Evaluates the requested predicates over Investec sandbox data in memory, signs an
SD-JWT VC with the KMS issuer key, stores it under a short wallet code and returns
that code for the voice agent to read out. Never raises; always returns a dict.
"""

import json
import logging
import time
from datetime import datetime, timedelta, timezone

import banking_snapshot  # reuses the DEMO-1042 alias rule
import calls
import common
import investec_client as client
import predicates
import sdjwt

logger = logging.getLogger()
logger.setLevel(logging.INFO)

SAST = timezone(timedelta(hours=2))
HISTORY_DAYS = 180
VALIDITY_DAYS = 180


def _claim_name(c):
    return f"{c['type'].lower()}_{c['operator'].lower()}_{int(c['threshold'])}"


def issue_financial_credential(account_alias="DEMO-1042", claims=None, purpose="", call_id=None):
    if (account_alias or "").strip().upper() != banking_snapshot._demo_alias():
        return {"status": "not_found", "message": "I couldn't find that account."}
    requested = claims or [{"type": "BALANCE"}]
    try:
        account = client.list_accounts()[0]
        balance = client.get_balance(account["accountId"])
        today = datetime.now(SAST).date()
        txns = client.get_transactions(account["accountId"],
                                       (today - timedelta(days=HISTORY_DAYS)).isoformat(),
                                       today.isoformat())
        results = [predicates.evaluate(c.get("type", ""), c.get("threshold"), balance, txns)
                   for c in requested]
        del txns  # raw transactions are not kept
    except ValueError as e:
        return {"status": "invalid_claim", "message": str(e)}
    except client.NotConfiguredError:
        return {"status": "not_configured", "message": "Banking data isn't available right now."}
    except Exception as e:  # noqa: BLE001
        logger.warning("issue failed: %s", type(e).__name__)
        return {"status": "upstream_error",
                "message": "I couldn't reach the bank just now. Please try again shortly."}

    met = [r for r in results if r["met"]]
    unmet = [r["label"] for r in results if not r["met"]]
    if not met:
        return {"status": "not_met", "unmet_claims": unmet,
                "message": "Your account doesn't currently meet the requested claim, "
                           "so I can't issue that credential."}

    now = int(time.time())
    payload = {
        "iss": common.issuer_did(),
        "sub": "did:tshepo:holder:demo-1042",
        "iat": now,
        "exp": now + VALIDITY_DAYS * 86400,
        "vct": f"https://{common.WALLET_HOST}/vct/financial-claims",
        "title": "Investec financial claims",
        "purpose": (purpose or "")[:120],
        "demo": True,
        "data_source": "Investec Open API sandbox (mock data, demo only)",
    }
    if call_id:
        payload["evidence"] = [{"type": "VoiceCallIssuance", "channel": "Amazon Connect",
                                "call_id": call_id, "time": now}]
    disclosable = {_claim_name(c): {k: c[k] for k in ("type", "operator", "threshold", "currency", "met")}
                   for c in met}
    token = sdjwt.issue(payload, disclosable, common.kid(), common.sign_digest)
    try:
        code, ref = common.save_credential({
            "sd_jwt": token,
            "title": payload["title"],
            "purpose": payload["purpose"],
            "claims": json.dumps([{"name": _claim_name(c), "label": c["label"],
                                   "period_months": c["period_months"]} for c in met]),
            "issued_at": now,
            "valid_until": payload["exp"],
            "call_id": call_id or "",
        })
    except common.CodeSpaceExhausted:
        return {"status": "busy", "message": "I couldn't issue that right now. Please try again shortly."}
    if call_id:
        try:
            calls.attach_credential(call_id, code, ref, [c["label"] for c in met])
        except Exception as e:  # noqa: BLE001
            logger.warning("attach_credential failed: %s", type(e).__name__)
    logger.info("issued credential code=%s claims=%s", code, [c["type"] for c in met])
    return {
        "status": "ok",
        "wallet_code": code,
        "wallet_code_spoken": common.spoken(code),
        "wallet_url": f"https://{common.WALLET_HOST}/wallet",
        "issued_claims": [c["label"] for c in met],
        "unmet_claims": unmet,
        "message": (f"Your credential is ready. It proves: {'; '.join(c['label'] for c in met)}. "
                    + (f"I couldn't include: {'; '.join(unmet)}. " if unmet else "")
                    + f"Open the Tshepo wallet and enter the 4-digit code {common.spoken(code)}. "
                    + "The code works for 24 hours."),
    }


TOOLS = {"issue_financial_credential": issue_financial_credential}


def lambda_handler(event, context):
    custom = getattr(getattr(context, "client_context", None), "custom", None) or {}
    name = custom.get("bedrockAgentCoreToolName") or "issue_financial_credential"
    if "___" in name:
        name = name.split("___", 1)[1]
    tool = TOOLS.get(name)
    if tool is None:
        return {"status": "error", "message": "Unknown tool"}
    args = event if isinstance(event, dict) else {}
    return tool(**{k: v for k, v in args.items()
                   if k in ("account_alias", "claims", "purpose", "call_id")})
