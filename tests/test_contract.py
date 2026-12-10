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


def _resources_of(template, rtype):
    return {k: v for k, v in template["Resources"].items() if v["Type"] == rtype}


def test_no_secret_values_in_any_lambda_environment():
    t = gw.template()
    for name, fn in _resources_of(t, "AWS::Lambda::Function").items():
        env = json.dumps(fn["Properties"].get("Environment", {}))
        for param in gw.INVESTEC_PARAMS:
            assert param not in env, f"{name} exposes {param}"
        assert "VpcConfig" not in fn["Properties"]


def test_only_wallet_is_public():
    t = gw.template()
    urls = _resources_of(t, "AWS::Lambda::Url")
    assert list(urls) == ["WalletUrl"]
    public = [k for k, v in _resources_of(t, "AWS::Lambda::Permission").items()
              if v["Properties"]["Principal"] == "*"]
    assert sorted(public) == ["WalletUrlInvokePermission", "WalletUrlPermission"]
    for k in public:
        assert t["Resources"][k]["Properties"]["FunctionName"] == {"Ref": "WalletFunction"}


def test_iam_gateway_and_targets():
    r = gw.template()["Resources"]
    assert r["IamGateway"]["Properties"]["AuthorizerType"] == "AWS_IAM"
    targets = {v["Properties"]["Name"] for v in _resources_of({"Resources": r},
                                                             "AWS::BedrockAgentCore::GatewayTarget").values()}
    assert targets == {gw.TARGET_NAME, gw.VAULT_TARGET_NAME}
    for name in targets:
        assert re.fullmatch(r"([0-9a-zA-Z][-]?){1,100}", name)
    # the agent's tool names must match <target>___<tool> on the gateway
    import voice_agent
    vault = json.loads((ROOT / "vault" / "tool-schema.json").read_text())
    exposed = {f"{gw.TARGET_NAME}___{t['name']}" for t in SCHEMA} | \
              {f"{gw.VAULT_TARGET_NAME}___{t['name']}" for t in vault}
    assert set(voice_agent.GATEWAY_TOOLS.values()) <= exposed


def test_lex_alias_hooks_voice_agent_and_flow_is_valid():
    r = gw.template()["Resources"]
    hook = r["AgentBotAlias"]["Properties"]["BotAliasLocaleSettings"][0]["BotAliasLocaleSetting"]
    assert hook["CodeHookSpecification"]["LambdaCodeHook"]["LambdaArn"] == {
        "Fn::GetAtt": ["VoiceAgentFunction", "Arn"]}
    intents = {i["Name"]: i for i in r["AgentBot"]["Properties"]["BotLocales"][0]["Intents"]}
    assert intents["FallbackIntent"]["FulfillmentCodeHook"]["Enabled"] is True
    content = r["VoiceFlow"]["Properties"]["Content"]["Fn::Sub"]
    flow = json.loads(content.replace("${AgentBotAlias.Arn}", "arn:x").replace("${EscalationQueueArn}", "arn:q"))
    ids = {a["Identifier"] for a in flow["Actions"]}
    for a in flow["Actions"]:
        t = a["Transitions"]
        targets = [t.get("NextAction")] + [c["NextAction"] for c in t.get("Conditions", [])] + \
                  [e["NextAction"] for e in t.get("Errors", [])]
        assert all(x in ids for x in targets if x), a["Identifier"]
    assert r["VoiceFlow"]["Condition"] == "HasConnect"


def test_gateway_role_can_invoke_both_tool_lambdas():
    r = gw.template()["Resources"]
    stmt = r["GatewayRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"][0]
    assert {"Fn::GetAtt": ["VaultIssuerFunction", "Arn"]} in stmt["Resource"]


def test_package_contains_every_handler_module():
    import zipfile
    names = set(zipfile.ZipFile(gw.package()).namelist())
    r = gw.template()["Resources"]
    for fn in _resources_of({"Resources": r}, "AWS::Lambda::Function").values():
        assert fn["Properties"]["Handler"].split(".")[0] + ".py" in names


def test_holder_pin_is_secret_and_flow_passes_call_metadata():
    t = gw.template()
    assert t["Parameters"]["HolderPin"]["NoEcho"] is True
    for fn in _resources_of(t, "AWS::Lambda::Function").values():
        assert "HolderPin" not in json.dumps(fn["Properties"].get("Environment", {}))
    flow = json.loads(t["Resources"]["VoiceFlow"]["Properties"]["Content"]["Fn::Sub"]
                      .replace("${AgentBotAlias.Arn}", "a").replace("${EscalationQueueArn}", "q"))
    agent = next(a for a in flow["Actions"] if a["Identifier"] == "agent")
    assert agent["Parameters"]["LexSessionAttributes"]["contactId"] == "$.ContactId"


def test_every_handler_imports_from_the_zip_alone(tmp_path):
    """Import each Lambda handler module with only the zip (plus boto3) on the path."""
    import subprocess
    import sys
    import zipfile
    zipfile.ZipFile(gw.package()).extractall(tmp_path)
    r = gw.template()["Resources"]
    for fn in _resources_of({"Resources": r}, "AWS::Lambda::Function").values():
        module = fn["Properties"]["Handler"].split(".")[0]
        code = (f"import sys; sys.path.insert(0, {str(tmp_path)!r}); import {module}; "
                f"assert {module}.__file__.startswith({str(tmp_path)!r})")
        proc = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True,
                              env={"AWS_DEFAULT_REGION": "eu-west-2", "PATH": ""})
        assert proc.returncode == 0, f"{module}: {proc.stderr[-300:]}"
    import voice_agent  # the agent's optional import must also resolve from the zip
    assert (tmp_path / "calls.py").exists() and voice_agent
