"""Call records for the wallet's live-call view.

One item per Connect contact in the vault table (key "call_<contactId>"), holding status,
masked caller number, transcript turns and the codes of credentials issued during the call.
Items expire with the table TTL. Stdlib + boto3 only.
"""

import os
import time

import common

CALL_PREFIX = "call_"
CALL_TTL_SECONDS = 7 * 24 * 3600
STALE_AFTER_SECONDS = 180      # no activity for this long => shown as ended (caller hung up)
MAX_TURNS = 60
HOLDER = os.environ.get("DEMO_ACCOUNT_ALIAS", "DEMO-1042").strip().upper()
HOLDER_INDEX = "holder-index"


def mask_number(number):
    digits = "".join(ch for ch in (number or "") if ch.isdigit())
    if len(digits) < 4:
        return None
    return f"•••• {digits[-4:]}"


def _key(call_id):
    return {"code": CALL_PREFIX + call_id}


def record_turn(call_id, user_text, reply, action=None, caller_number=None, channel=None):
    """Append a caller/agent turn pair, creating the call record on first use."""
    if not call_id:
        return
    now = int(time.time())
    turns = [{"role": "caller", "text": user_text or "(silence)", "t": now},
             {"role": "agent", "text": reply, "t": now}]
    status = {"Escalate": "transferred", "Complete": "ended"}.get(action or "", "active")
    common.table().update_item(
        Key=_key(call_id),
        UpdateExpression=(
            "SET turns = list_append(if_not_exists(turns, :empty), :turns), "
            "started_at = if_not_exists(started_at, :now), last_activity = :now, "
            "call_status = :status, holder = :holder, expires_at = :exp, "
            "channel = if_not_exists(channel, :channel), caller = if_not_exists(caller, :caller), "
            "credentials = if_not_exists(credentials, :empty)"),
        ExpressionAttributeValues={
            ":empty": [], ":turns": turns, ":now": now, ":status": status, ":holder": HOLDER,
            ":exp": now + CALL_TTL_SECONDS, ":channel": (channel or "VOICE").upper(),
            ":caller": mask_number(caller_number) or ("Chat" if (channel or "").upper() == "CHAT"
                                                       else "Unknown number"),
        },
    )


def attach_credential(call_id, code, ref, labels):
    if not call_id:
        return
    common.table().update_item(
        Key=_key(call_id),
        UpdateExpression="SET credentials = list_append(if_not_exists(credentials, :empty), :c)",
        ExpressionAttributeValues={":empty": [], ":c": [{"code": common.normalise_code(code),
                                                          "ref": ref, "labels": labels,
                                                          "t": int(time.time())}]},
    )


def _view(item, with_turns):
    now = time.time()
    status = item.get("call_status", "active")
    if status == "active" and now - int(item.get("last_activity", 0)) > STALE_AFTER_SECONDS:
        status = "ended"
    out = {
        "id": item["code"][len(CALL_PREFIX):],
        "status": status,
        "channel": item.get("channel", "VOICE"),
        "caller": item.get("caller"),
        "started_at": int(item.get("started_at", 0)),
        "last_activity": int(item.get("last_activity", 0)),
        "credentials": [{"code": c["code"], "ref": c.get("ref"), "labels": c.get("labels", []),
                         "t": int(c.get("t", 0))} for c in item.get("credentials", [])],
    }
    if with_turns:
        out["turns"] = [{"role": t["role"], "text": t["text"], "t": int(t["t"])}
                        for t in item.get("turns", [])[-MAX_TURNS:]]
    return out


def list_calls(holder=HOLDER, limit=20):
    from boto3.dynamodb.conditions import Key

    resp = common.table().query(IndexName=HOLDER_INDEX,
                                KeyConditionExpression=Key("holder").eq(holder),
                                ScanIndexForward=False, Limit=limit)
    return [_view(i, with_turns=False) for i in resp.get("Items", [])
            if i["code"].startswith(CALL_PREFIX)]


def get_call(call_id, holder=HOLDER):
    if not call_id or len(call_id) > 64:
        return None
    item = common.table().get_item(Key=_key(call_id)).get("Item")
    if not item or item.get("holder") != holder:
        return None
    return _view(item, with_turns=True)
