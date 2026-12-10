import importlib.util
from pathlib import Path

from fastmcp import Client

import banking_snapshot as bs

ROOT = Path(__file__).resolve().parent.parent


def _load_local_mcp():
    spec = importlib.util.spec_from_file_location("local_mcp", ROOT / "gateway" / "local_mcp.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def test_local_mcp_lists_and_calls_tool(monkeypatch):
    local_mcp = _load_local_mcp()
    monkeypatch.setitem(
        bs.TOOLS, "get_investec_account_snapshot",
        lambda account_alias="DEMO-1042": {"status": "ok", "message": f"alias {account_alias}"},
    )

    async with Client(local_mcp.mcp) as client:
        tools = await client.list_tools()
        assert [t.name for t in tools] == ["get_investec_account_snapshot"]

        result = await client.call_tool("get_investec_account_snapshot",
                                        {"account_alias": "DEMO-1042"})
        assert result.data["status"] == "ok"
