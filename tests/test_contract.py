import inspect
import json
import re
from pathlib import Path

import gateway as gw  # root gateway.py (tests/conftest puts repo root first on sys.path)
from banking_snapshot import TOOLS

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "gateway" / "tool-schema.json").read_text())
ALLOWED_KEYS = {"type", "properties", "required", "items", "description"}


def _walk_schema_keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "properties":
                for prop in value.values():
                    yield from _walk_schema_keys(prop)
            else:
                yield key
                yield from _walk_schema_keys(value)


def test_schema_tools_match_implementation():
    assert {t["name"] for t in SCHEMA} == set(TOOLS)


def test_required_inputs_are_function_params():
    for tool in SCHEMA:
        params = set(inspect.signature(TOOLS[tool["name"]]).parameters)
        assert set(tool["inputSchema"].get("required", [])) <= params
        assert tool["inputSchema"]["type"] == "object"


def test_schema_uses_only_allowed_keywords():
    for tool in SCHEMA:
        keys = set(_walk_schema_keys(tool["inputSchema"]))
        assert keys <= ALLOWED_KEYS, keys - ALLOWED_KEYS


def test_agentcore_names():
    assert re.fullmatch(r"([0-9a-zA-Z][-]?){1,48}", gw.GATEWAY_NAME)
    assert re.fullmatch(r"([0-9a-zA-Z][-]?){1,100}", gw.TARGET_NAME)


def test_template_security_and_connect_requirements():
    t = gw.template()
    params, res = t["Parameters"], t["Resources"]

    for name in gw.INVESTEC_PARAMS:
        assert params[name]["NoEcho"] is True

    env = json.dumps(res["SnapshotFunction"]["Properties"]["Environment"])
    for name in gw.INVESTEC_PARAMS:
        assert name not in env

    gateway = res["Gateway"]["Properties"]
    versions = gateway["ProtocolConfiguration"]["Mcp"]["SupportedVersions"]
    assert any(v.startswith("2025-") for v in versions)
    assert gateway["AuthorizerType"] == "CUSTOM_JWT"
    assert res["SnapshotFunction"]["Properties"]["Timeout"] <= 25
    assert "VpcConfig" not in res["SnapshotFunction"]["Properties"]


def test_inline_schema_is_pascal_case_but_keeps_property_names():
    payload = gw.template()["Resources"]["GatewayTarget"]["Properties"]["TargetConfiguration"][
        "Mcp"]["Lambda"]["ToolSchema"]["InlinePayload"]
    tool = payload[0]
    assert tool["Name"] == "get_investec_account_snapshot"
    assert "account_alias" in tool["InputSchema"]["Properties"]
    assert tool["InputSchema"]["Required"] == ["account_alias"]
