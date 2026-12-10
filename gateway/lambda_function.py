"""AWS Lambda entry point for the AgentCore Gateway Lambda target."""

import inspect
import logging

from banking_snapshot import TOOLS

logger = logging.getLogger()
logger.setLevel(logging.INFO)

DEFAULT_TOOL = "get_investec_account_snapshot"


def _tool_name(context):
    client_context = getattr(context, "client_context", None)
    custom = getattr(client_context, "custom", None) or {}
    tool_name = custom.get("bedrockAgentCoreToolName") or DEFAULT_TOOL
    if "___" in tool_name:  # strip "<target>___" prefix added by the gateway
        tool_name = tool_name.split("___", 1)[1]
    return tool_name


def lambda_handler(event, context):
    args = event if isinstance(event, dict) else {}
    tool_name = _tool_name(context)
    logger.info("tool=%s", tool_name)

    tool = TOOLS.get(tool_name)
    if tool is None:
        return {"status": "error", "message": "Unknown tool"}

    params = inspect.signature(tool).parameters
    return tool(**{k: v for k, v in args.items() if k in params})
