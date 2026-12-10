# Investec private banking voice agent (hackathon MVP)

Caller -> Amazon Connect -> Orchestration AI agent -> MCP tool via AgentCore Gateway -> Python Lambda -> Investec Open API **sandbox** (read-only).

## Quick start (local, no AWS needed)

```bash
make setup                  # uv venv + dev deps (Python 3.12)
cp .env.example .env        # then paste the shared sandbox credentials from
                            # github.com/Investec-Developer-Community/investec_open_api README
make test                   # offline unit/contract/MCP tests
make live                   # one live call to the Investec sandbox
make mcp                    # local MCP server on http://127.0.0.1:8000/mcp
make inspect                # MCP Inspector (in another terminal)
make lint                   # synth CloudFormation + cfn-lint
```

## Deploy (real AWS)

Follow [`connect/console-setup.md`](connect/console-setup.md). The deploy command:

```bash
make deploy BUCKET=<unique-bucket> \
  CONNECT_URL=https://<alias>.my.connect.aws \
  INTEGRATION_ID=investec-banking-mcp
```

Credentials go into Secrets Manager via NoEcho parameters. The Lambda only gets the secret ARN.

## Layout

| Path | What |
|---|---|
| `gateway/investec_client.py` | Stdlib OAuth + GET client (token cache, 401 retry, non-JSON errors) |
| `gateway/banking_snapshot.py` | `get_investec_account_snapshot` tool (DEMO-1042 alias, speakable message) |
| `gateway/lambda_function.py` | Lambda handler; strips the `investec___` tool-name prefix |
| `gateway/tool-schema.json` | AgentCore tool definition |
| `gateway/local_mcp.py` | FastMCP wrapper for local testing (dev only) |
| `gateway.py` | `synth` / `package` / `deploy` / `outputs` |
| `connect/` | Agent prompt additions and console checklist |
| `reports/`, `research_notes/` | Background research |
