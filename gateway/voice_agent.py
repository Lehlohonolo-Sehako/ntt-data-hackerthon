"""Conversational voice agent: Lex V2 code hook -> Claude on Bedrock -> AgentCore Gateway (MCP).

Every caller utterance reaches this Lambda (via the Lex FallbackIntent). Claude decides
whether to call the banking tool, which is invoked through the IAM-authenticated AgentCore
Gateway with SigV4-signed MCP JSON-RPC. Normal turns keep the conversation open
(ElicitIntent); the complete/escalate tools close it and set the `Tool` session attribute
that the Connect flow branches on.

Stdlib + boto3 only (both in the Lambda runtime).
"""

import json
import logging
import os
import re
import urllib.request

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REGION = os.environ.get("AWS_REGION", "eu-west-2")
MODEL_ID = os.environ.get("MODEL_ID", "eu.anthropic.claude-haiku-4-5-20251001-v1:0")
GATEWAY_URL = os.environ.get("GATEWAY_URL", "")
GATEWAY_TOOLS = {  # Bedrock tool name -> AgentCore Gateway tool name (<target>___<tool>)
    "get_account_snapshot": "investec___get_investec_account_snapshot",
    "issue_financial_credential": "vault___issue_financial_credential",
}
MAX_HISTORY = 12

SYSTEM_PROMPT = """You are the Lebone Private Bank voice assistant on a live phone call.
Lebone Private Bank is a fictional demo bank. This is a DEMO using open-banking sandbox
(mock) data, not real customer accounts. Never mention any other bank by name.

Speak naturally and briefly: one or two short sentences per reply, no lists, no markdown,
no emojis. Amounts are South African rand; say them like "R33,607.16".

For balance or recent-transaction questions, call get_account_snapshot with
account_alias "DEMO-1042". If the caller hasn't given a reference, you may offer
DEMO-1042 as the demo reference. Use only facts returned by the tool; never guess an amount.
If the tool status is not "ok", apologise briefly and offer to transfer to a banker.

If the caller wants proof of funds, proof of income or a credential for a landlord, lender
or similar, call issue_financial_credential with account_alias "DEMO-1042" and the claims that
fit (BALANCE, INFLOW, SALARY, NO_OVERDRAFT, with a rand threshold if they gave one). Then read
the wallet code slowly, character by character, and tell them to open the Tshepo wallet and
enter it. Mention any claims that were not met. Never state their actual balance in the
credential flow; the credential only proves thresholds.

You do not know any wallet code until issue_financial_credential returns one. Never make up,
guess or repeat an old code: every time the caller asks for proof, call the tool and read
back exactly the wallet_code it returns.

Never read out account numbers or account IDs.
Never give financial, investment or tax advice; politely decline and offer a banker.
You are read-only: you cannot make payments, transfers or changes. Say so and offer a banker.
If the caller reports an unrecognised transaction, suspected fraud, or a lost or stolen card,
reassure them briefly and call escalate_to_banker immediately.
If the caller asks for a human, call escalate_to_banker.
Never say you are transferring the caller unless you call escalate_to_banker in that same
reply; put what you want to say in its "message" field. For payments or advice, decline and
ASK whether they would like a banker; only escalate once they say yes.
Only call end_call after you have asked "Is there anything else I can help with?" and the
caller has clearly said there is nothing else. Declining a banker is NOT the end of the call."""

TOOLS = [
    {"toolSpec": {
        "name": "get_account_snapshot",
        "description": "Read-only. Returns the available balance and most recent transaction "
                       "(last 7 days) for the caller's demo Lebone account.",
        "inputSchema": {"json": {
            "type": "object",
            "properties": {"account_alias": {"type": "string",
                                             "description": "Demo account alias. Use DEMO-1042."}},
            "required": ["account_alias"],
        }},
    }},
    {"toolSpec": {
        "name": "issue_financial_credential",
        "description": "Issue a bank-attested verifiable credential proving financial claims "
                       "(thresholds only, no amounts) and return a wallet code for the caller.",
        "inputSchema": {"json": {
            "type": "object",
            "properties": {
                "account_alias": {"type": "string", "description": "Use DEMO-1042."},
                "claims": {"type": "array", "items": {"type": "object", "properties": {
                    "type": {"type": "string",
                             "description": "BALANCE, INFLOW, SALARY or NO_OVERDRAFT"},
                    "threshold": {"type": "number",
                                  "description": "Rand amount (or months for SALARY); optional."}},
                    "required": ["type"]}},
                "purpose": {"type": "string", "description": "e.g. rental application"},
            },
            "required": ["account_alias", "claims"],
        }},
    }},
    {"toolSpec": {
        "name": "escalate_to_banker",
        "description": "Transfer the caller to a human banker (fraud, lost card, human requested, "
                       "or a request you cannot handle).",
        "inputSchema": {"json": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Short reason for the transfer."},
                "message": {"type": "string",
                            "description": "What to say to the caller before transferring."},
                "confirmed": {"type": "boolean",
                              "description": "true ONLY if the caller reported fraud, an unrecognised "
                                             "transaction, a lost/stolen card, asked for a human, or "
                                             "said yes to your offer of a banker in this turn."},
            },
            "required": ["reason", "message", "confirmed"],
        }},
    }},
    {"toolSpec": {
        "name": "end_call",
        "description": "End the call when the caller has nothing else they need.",
        "inputSchema": {"json": {
            "type": "object",
            "properties": {"message": {"type": "string", "description": "Short goodbye."}},
            "required": ["message"],
        }},
    }},
]

_bedrock = None

try:  # call records live in the vault table; optional so the agent still runs without it
    import calls
except ImportError:  # pragma: no cover
    calls = None


def _bedrock_client():
    global _bedrock
    if _bedrock is None:
        _bedrock = boto3.client("bedrock-runtime", region_name=REGION)
    return _bedrock


def call_gateway_tool(name, arguments):
    """Call an MCP tool on the IAM-authenticated AgentCore Gateway. Returns a dict."""
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": arguments}})
    req = AWSRequest(method="POST", url=GATEWAY_URL, data=body,
                     headers={"Content-Type": "application/json",
                              "Accept": "application/json, text/event-stream"})
    creds = boto3.Session().get_credentials().get_frozen_credentials()
    SigV4Auth(creds, "bedrock-agentcore", REGION).add_auth(req)
    http_req = urllib.request.Request(GATEWAY_URL, data=body.encode(), headers=dict(req.headers),
                                      method="POST")
    with urllib.request.urlopen(http_req, timeout=15) as resp:
        payload = json.loads(resp.read().decode())
    if "error" in payload:
        raise RuntimeError(payload["error"].get("message", "gateway error"))
    result = payload["result"]
    text = "".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
    try:
        return json.loads(text)
    except ValueError:
        return {"status": "error" if result.get("isError") else "ok", "message": text}


def _speakable(text):
    """Remove model reasoning tags and markup so only words meant for the caller remain."""
    text = re.sub(r"<thinking>.*?</thinking>", "", text or "", flags=re.S | re.I)
    text = re.sub(r"</?[a-zA-Z_]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


_CODE_CLAIM = re.compile(r"\bcode\b", re.I)


def _digit_runs(text):
    """Digit sequences of 4+ digits, allowing spoken spacing like '1 7 3 2'."""
    return {re.sub(r"\D", "", m) for m in re.findall(r"\d(?:[\s-]?\d){3,}", text or "")}


def _invented_code(text, issued_codes):
    """True if the reply states a code (digits right after the word 'code') no tool returned."""
    for m in _CODE_CLAIM.finditer(text or ""):
        first = re.search(r"\d(?:[\s-]?\d){3,}", text[m.end():m.end() + 40])
        if first and re.sub(r"\D", "", first.group()) not in issued_codes:
            return True
    return False


NO_CODE_REPLY = ("Sorry, I couldn't issue that credential just now. "
                 "Would you like me to try again?")


def run_turn(history, user_text, call_id=None):
    """Run one caller turn. Returns (reply_text, action) where action is None/Complete/Escalate."""
    messages = [{"role": m["role"], "content": [{"text": m["text"]}]} for m in history]
    messages.append({"role": "user", "content": [{"text": user_text or "(silence)"}]})

    issued_codes, corrected = set(), False
    for _ in range(5):  # bounded tool loop
        resp = _bedrock_client().converse(
            modelId=MODEL_ID,
            system=[{"text": SYSTEM_PROMPT}],
            messages=messages,
            toolConfig={"tools": TOOLS},
            inferenceConfig={"maxTokens": 300, "temperature": 0.2},
        )
        out = resp["output"]["message"]
        messages.append(out)
        tool_uses = [c["toolUse"] for c in out["content"] if "toolUse" in c]
        text = _speakable(" ".join(c["text"] for c in out["content"] if "text" in c))

        if not tool_uses:
            if _invented_code(text, issued_codes):
                # The model stated a code no tool returned: never let a fake code reach the caller.
                logger.warning("blocked invented wallet code")
                if corrected:
                    return NO_CODE_REPLY, None
                corrected = True
                messages.append({"role": "user", "content": [{"text": (
                    "System check: that reply contained a wallet code that issue_financial_credential "
                    "did not return. Do not say any code you did not get from the tool. If the caller "
                    "wants proof, call issue_financial_credential now.")}]})
                continue
            return text or "Sorry, could you say that again?", None

        results = []
        for tu in tool_uses:
            name, args = tu["name"], tu.get("input") or {}
            if name == "escalate_to_banker":
                logger.info("escalate reason=%s confirmed=%s", args.get("reason"), args.get("confirmed"))
                if args.get("confirmed") is not True:
                    # Not confirmed: keep the conversation open and ask instead of transferring.
                    return ("Sorry, I can't help with that myself. "
                            "Would you like me to transfer you to a banker?"), None
                return args.get("message") or "Let me transfer you to a banker.", "Escalate"
            if name == "end_call":
                return args.get("message") or "Thank you for calling Lebone Private Bank. Goodbye.", "Complete"
            try:
                if name not in GATEWAY_TOOLS:
                    raise ValueError(f"unknown tool {name}")
                args.setdefault("account_alias", "DEMO-1042")
                if name == "issue_financial_credential" and call_id:
                    args["call_id"] = call_id  # links the credential to this call in the wallet
                data = call_gateway_tool(GATEWAY_TOOLS[name], args)
                if name == "issue_financial_credential" and data.get("wallet_code"):
                    issued_codes.add(str(data["wallet_code"]))
            except Exception as e:  # noqa: BLE001
                logger.warning("gateway call failed: %s", type(e).__name__)
                data = {"status": "upstream_error",
                        "message": "The banking system could not be reached."}
            results.append({"toolResult": {"toolUseId": tu["toolUseId"],
                                           "content": [{"json": data}]}})
        messages.append({"role": "user", "content": results})

    return "Sorry, I'm having trouble right now. Let me transfer you to a banker.", "Escalate"


def lambda_handler(event, context):
    state = event.get("sessionState", {})
    attrs = state.get("sessionAttributes") or {}
    intent = state.get("intent") or {"name": "FallbackIntent"}
    user_text = event.get("inputTranscript", "")
    try:
        history = json.loads(attrs.get("history", "[]"))
    except ValueError:
        history = []

    call_id = attrs.get("contactId") or event.get("sessionId")
    try:
        reply, action = run_turn(history, user_text, call_id)
    except Exception as e:  # noqa: BLE001
        logger.exception("turn failed: %s", e)
        reply, action = "Sorry, I'm having trouble right now. Let me transfer you to a banker.", \
            "Escalate"

    history += [{"role": "user", "text": user_text or "(silence)"},
                {"role": "assistant", "text": reply}]
    attrs["history"] = json.dumps(history[-MAX_HISTORY:])
    logger.info("turn call=%s user=%r reply=%r action=%s", call_id, user_text, reply, action)
    if calls and os.environ.get("TABLE_NAME"):
        try:
            calls.record_turn(call_id, user_text, reply, action,
                              caller_number=attrs.get("callerNumber"), channel=attrs.get("channel"))
        except Exception as e:  # noqa: BLE001 - never break the call for the wallet view
            logger.warning("record_turn failed: %s", type(e).__name__)

    if action:
        attrs["Tool"] = action
        return {
            "sessionState": {"sessionAttributes": attrs,
                             "dialogAction": {"type": "Close"},
                             "intent": {"name": intent["name"], "state": "Fulfilled"}},
            "messages": [{"contentType": "PlainText", "content": reply}],
        }
    return {
        "sessionState": {"sessionAttributes": attrs, "dialogAction": {"type": "ElicitIntent"}},
        "messages": [{"contentType": "PlainText", "content": reply}],
    }
