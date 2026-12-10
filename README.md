# Investec private banking voice agent (hackathon MVP)

A conversational phone agent for Investec private banking (sandbox data). It answers balance
questions, refuses advice and payments, escalates fraud to a banker, and issues **verifiable
financial credentials** (SD-JWT VC, Tshepo format) into a web wallet.

**Demo line:** +1 440 691 1030 (Amazon Connect, London `investec-voice-mvp` instance)
**Wallet / verifier:** https://2ir3qyz6ihnsfuig2wd2gdolvi0vshrv.lambda-url.eu-west-2.on.aws/

## Architecture

```
Caller ─▶ Amazon Connect flow "Investec Voice MVP"
            └─ Get customer input ─▶ Lex V2 bot InvestecAgentBot (FallbackIntent code hook)
                                       └─▶ Lambda investec-voice-agent (gateway/voice_agent.py)
                                             ├─ Bedrock Converse (amazon.nova-pro-v1:0), multi-turn
                                             └─ MCP tools/call (SigV4) ─▶ AgentCore Gateway investec-voice-gw-iam
                                                   ├─ target investec ─▶ Lambda snapshot  ─▶ Investec sandbox
                                                   └─ target vault    ─▶ Lambda vault-issuer ─▶ Investec sandbox
                                                                              ├─ KMS ES256 sign (key never leaves KMS)
                                                                              └─ DynamoDB (wallet code ─▶ SD-JWT)
Holder ─▶ wallet page (enter code) ─▶ selective disclosure ─▶ QR/link ─▶ verifier page / POST /api/verify
```

The flow branches on the Lex session attribute `Tool`: `Escalate` transfers to BasicQueue and
`Complete` says goodbye.

## Quick start (local)

```bash
make setup                  # uv venv + dev deps (Python 3.12)
cp .env.example .env        # paste the shared sandbox credentials from
                            # github.com/Investec-Developer-Community/investec_open_api README
make test                   # offline tests (tool, handler, contract, MCP, SD-JWT, predicates)
make live                   # one live call to the Investec sandbox
make mcp                    # local MCP server on http://127.0.0.1:8000/mcp
python deploy/chat_test.py "What's my balance? Reference DEMO-1042."   # chat with the deployed flow
```

## Deploy

1. `python gateway.py deploy ...`: Investec secret, snapshot Lambda, and the JWT gateway for the
   Connect AI-agent path. See [`connect/console-setup.md`](connect/console-setup.md).
2. Create the IAM-auth gateway `investec-voice-gw-iam` with target `investec`. This was done by
   hand with boto3 for the MVP; see "Not yet in IaC".
3. `python vault/deploy_vault.py --gateway-id <iam-gateway-id>`: KMS key, table, issuer target,
   and the public wallet.
4. Deploy `gateway/voice_agent.py` as Lambda `investec-voice-agent`, setting the env vars
   `MODEL_ID` and `GATEWAY_URL`.
5. `python deploy/create_agent_bot.py`: Lex bot, wired to the agent Lambda and the Connect instance.
6. Apply `connect/flow.json` to the contact flow, and attach the phone number.

### Not yet in IaC (created with boto3 during the hackathon)

These were created by hand and are not in `gateway.py`:
- the IAM gateway and its `investec` target;
- the `investec-voice-agent` Lambda and its role;
- the Lex bots and the `investec-voice-lex-role` role;
- the Connect contact flow and phone number;
- the gateway log delivery.

The Amazon Q in Connect path (assistant `investec-voice-mvp`, AI agent `InvestecVoiceAgent`,
MCP integration `gateway_investec-banking-mcp`, bot `InvestecVoiceBot`) is also still deployed
but not in use. Connect's *Get customer input* failed before invoking that bot.

## Credentials (vault)

- **Format:** SD-JWT VC, ES256, issuer `did:web:<wallet host>`, with DID document and JWKS under
  `/.well-known/`. This matches [tshepo-vault](https://github.com/Lehlohonolo-Sehako/tshepo-vault).
- **Claims:** BALANCE, INFLOW, SALARY and NO_OVERDRAFT. Only claims that are met get issued.
- **Privacy:** raw transactions are evaluated in memory and discarded. Credentials carry
  thresholds, never amounts.
- **Demo marking:** every credential has `demo: true` and names its sandbox data source.

## Layout

| Path | What |
|---|---|
| `gateway/investec_client.py` | Stdlib OAuth + GET client: token cache, 401 retry, non-JSON errors |
| `gateway/banking_snapshot.py` | `get_investec_account_snapshot` tool, with the DEMO-1042 alias |
| `gateway/lambda_function.py` | Snapshot Lambda handler; strips the `<target>___` tool-name prefix |
| `gateway/voice_agent.py` | Lex code hook: Bedrock agent loop, plus MCP calls to AgentCore |
| `vault/` | Predicates, SD-JWT, KMS issuer tool, wallet/verifier site, deploy script |
| `gateway.py` | CloudFormation synth/package/deploy for the base stack |
| `connect/` | Flow JSON, agent prompt additions, console checklist |
| `deploy/` | Lex bot creation and chat test scripts |
| `reports/`, `research_notes/` | Background research |
