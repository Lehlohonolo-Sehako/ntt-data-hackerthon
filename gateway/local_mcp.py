"""Local MCP server wrapping the Lambda handler (dev only, never packaged).

NOTE: the real AgentCore Gateway exposes the tool as
"investec___get_investec_account_snapshot" and enforces Connect's JWT.
This wrapper does neither; it exists for MCP Inspector / local LLM testing.

Run:  python gateway/local_mcp.py   -> http://127.0.0.1:8000/mcp
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gateway"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from fastmcp import FastMCP  # noqa: E402

from lambda_function import lambda_handler  # noqa: E402

_SCHEMA = json.loads((ROOT / "gateway" / "tool-schema.json").read_text())[0]

mcp = FastMCP("investec-local")

_FAKE_CTX = SimpleNamespace(
    client_context=SimpleNamespace(
        custom={"bedrockAgentCoreToolName": "investec___get_investec_account_snapshot"}
    )
)


@mcp.tool(name="get_investec_account_snapshot", description=_SCHEMA["description"])
def get_investec_account_snapshot(account_alias: str = "DEMO-1042") -> dict:
    return lambda_handler({"account_alias": account_alias}, _FAKE_CTX)


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8000)
