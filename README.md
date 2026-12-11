# Tshepo: proof of funds from one phone call

A hackathon project (NTT DATA, December 2026). A caller phones their bank's AI voice assistant
and asks for proof, like "my balance is over R20,000". The assistant checks the account, issues
a **bank-attested verifiable credential**, and reads out a 4-digit code. The caller opens the
Tshepo wallet, picks which claims to share, and sends a landlord or lender a link. The verifier
sees *valid* and the shared claims. No statements, no amounts, no transactions.

*Tshepo* means trust and hope in Sesotho and Setswana. The bank callers hear, **Lebone Private
Bank**, is fictional. All account data comes from the **Investec Open API sandbox**, which is mock
data, and every credential is marked as a demo inside the signed payload.

> **Status:** the hackathon is over and the cloud demo was torn down on 2026-12-11. The phone
> line and wallet URL no longer work. Everything can be redeployed from this repo; see
> [Deploy from scratch](#deploy-from-scratch).

## Contents

- [What it does](#what-it-does)
- [Demo script](#demo-script)
- [Architecture](#architecture)
- [How a call works](#how-a-call-works)
- [Credentials](#credentials)
- [Wallet and verifier](#wallet-and-verifier)
- [Security and privacy](#security-and-privacy)
- [Repository layout](#repository-layout)
- [Local development and tests](#local-development-and-tests)
- [Deploy from scratch](#deploy-from-scratch)
- [Costs](#costs)
- [Teardown](#teardown)
- [Design decisions and lessons learned](#design-decisions-and-lessons-learned)
- [Known limitations](#known-limitations)

## What it does

| Capability | Detail |
|---|---|
| Conversational banking | The caller speaks freely; the assistant answers balance and recent-transaction questions from live sandbox data. |
| Guardrails | Read-only. It declines payments, transfers and financial advice and offers a banker. Fraud, lost cards or "I want a person" escalate to a queue. |
| Credential issuing | On request it proves BALANCE, INFLOW, SALARY or NO_OVERDRAFT against a threshold, signs an SD-JWT VC with a KMS key, and reads out a 4-digit code. |
| Wallet | "My calls" (PIN) shows the live call, its transcript and the credentials it produced; "Open with code" opens a credential with the 4-digit code. |
| Selective disclosure | The holder picks which claims to reveal; the rest are cryptographically removed. Shared as a short link or QR code. |
| Verification | Public verifier page and `POST /api/verify`, with `did:web` and JWKS so anyone can check the signature. |
| Landing page | Explains the product, the privacy model and how to try it. |

## Demo script

1. Call the demo line. "Welcome to Lebone Private Bank…"
2. "What's my balance? My reference is DEMO-1042." The assistant reads the available balance and the latest transaction.
3. "Can you move R500 to my savings?" It declines and offers a banker. "No thanks" keeps the call going.
4. "I'm applying for a flat. Can you prove my balance is over R20,000 and that I've had no overdraft?" It issues a credential and reads out a code like "1 7 3 2".
5. In the wallet, either sign in under **My calls** to watch the call live with the credential under it, or enter the code under **Open with code**.
6. Untick a claim, create the presentation, open the short link. The verifier shows **VALID** with only the shared claim and "Issued during a phone call".
7. Optional: "I don't recognise that last transaction". The call escalates to a banker.

## Architecture

```
Caller ──▶ Amazon Connect (eu-west-2) ── contact flow "<stack> voice agent"
             │  passes contactId, callerNumber, channel as Lex session attributes
             ▼
           Lex V2 bot (FallbackIntent → code hook)
             ▼
           Lambda VoiceAgentFunction  ── gateway/voice_agent.py
             ├─ Bedrock Converse (amazon.nova-pro-v1:0), multi-turn, tool use
             ├─ records each turn ──▶ DynamoDB (call_<contactId>)
             └─ MCP tools/call, SigV4 ──▶ AgentCore Gateway <stack>-gw-iam (AWS_IAM auth)
                    ├─ target investec ──▶ Lambda SnapshotFunction ──▶ Investec Open API sandbox
                    └─ target vault    ──▶ Lambda VaultIssuerFunction ──▶ Investec Open API sandbox
                                              ├─ predicates in memory (raw transactions dropped)
                                              ├─ KMS ECC_NIST_P256 sign (ES256 SD-JWT)
                                              └─ DynamoDB: credential (v_<ref>), 4-digit alias (c_<code>)

Holder / verifier ──▶ Lambda function URL (WalletFunction)
                        /           landing page
                        /wallet     My calls (PIN) · Open with code · share
                        /verify, /v/<id>, /api/verify, /.well-known/{did,jwks}.json
```

| Component | Resource | Purpose |
|---|---|---|
| Telephony | Amazon Connect instance, phone number, contact flow | Answers calls, sets the voice, hands the conversation to Lex, routes `Tool=Escalate` to BasicQueue |
| Speech | Lex V2 bot with a FallbackIntent code hook | Speech-to-text and text-to-speech; every utterance goes to the agent Lambda |
| Agent | `gateway/voice_agent.py` on Lambda | Bedrock tool-use loop, guardrails, escalation and end-call tools, call records |
| Tools | Bedrock AgentCore Gateway (MCP, AWS_IAM) | Exposes `investec___get_investec_account_snapshot` and `vault___issue_financial_credential` |
| Bank data | `gateway/investec_client.py` | Stdlib OAuth client-credentials client for the Investec sandbox |
| Issuer | `vault/issuer_tool.py` + KMS | Evaluates predicates, signs SD-JWT VCs, assigns 4-digit codes |
| Wallet | `vault/wallet.py`, `vault/landing.py` | Landing page, wallet, verifier, DID and JWKS, all on one function URL |
| Storage | DynamoDB (on demand, TTL) | Credentials, code aliases, presentations, call records, lockout counters |
| Secrets | Secrets Manager | Investec sandbox credentials; holder PIN plus a generated session-signing key |

Everything is one CloudFormation stack generated by `gateway.py`. The only step outside it is
attaching an existing phone number to the flow (`gateway.py attach-number`).

## How a call works

1. **Connect** answers, sets the Joanna neural voice and opens **Get customer input** with the Lex bot. It passes `$.ContactId`, `$.CustomerEndpoint.Address` and `$.Channel` as session attributes.
2. **Lex** transcribes the caller and, because every utterance lands on the FallbackIntent, invokes the agent Lambda.
3. **The agent** rebuilds the conversation from session attributes (last 12 messages), calls Bedrock Converse with three local tools (`escalate_to_banker`, `end_call`) and two gateway tools (`get_account_snapshot`, `issue_financial_credential`).
4. **Tool calls** go to AgentCore Gateway as SigV4-signed MCP JSON-RPC. The gateway invokes the target Lambda with the flat arguments and the tool name in `context.client_context.custom['bedrockAgentCoreToolName']` (`<target>___<tool>`, three underscores).
5. **The reply** goes back to Lex as `ElicitIntent`, keeping the call open, or `Close` with `Tool=Complete|Escalate`. The flow then says goodbye or transfers to BasicQueue.
6. **Every turn** is stored under `call_<contactId>` (masked caller number, 7-day TTL), so the wallet can show it live.

Guards in the agent:

| Guard | Rule |
|---|---|
| Escalation | Needs `confirmed: true`, meaning fraud, a lost card, a request for a human, or a yes to the banker offer. Otherwise the agent asks first. |
| Ending the call | Only after the agent has asked "anything else?" and the caller says no. |
| Invented codes | If a reply states a code that no tool returned on this turn, the agent is told to call the issuer. If it still doesn't, it says it couldn't issue and offers to retry. A fake code never reaches the caller. |
| Spoken output | Model reasoning tags such as `<thinking>` are stripped before anything is spoken. |

## Credentials

SD-JWT VC ([draft-ietf-oauth-selective-disclosure-jwt](https://datatracker.ietf.org/doc/draft-ietf-oauth-selective-disclosure-jwt/)),
the same format as [tshepo-vault](https://github.com/Lehlohonolo-Sehako/tshepo-vault).

| Property | Value |
|---|---|
| Signature | ES256 over SHA-256 via AWS KMS (`ECC_NIST_P256`, `SIGN_VERIFY`); DER is converted to raw r‖s |
| Issuer | `did:web:<wallet host>`, DID document at `/.well-known/did.json`, JWKS at `/.well-known/jwks.json` |
| Disclosures | `BASE64URL([salt, claim_name, claim_value])`; the JWT carries only `_sd` digests |
| Presentation | `<jwt>~<disclosure>~…~`, with only the chosen disclosures |
| Validity | 180 days |
| Demo marking | `demo: true`, `data_source: "Open-banking sandbox (mock data, demo only)"` |
| Call link | `evidence: [{type: "VoiceCallIssuance", channel: "Amazon Connect", call_id, time}]` |

Decoded payload of a real presentation:

```json
{
  "iss": "did:web:<wallet host>",
  "sub": "did:tshepo:holder:demo-1042",
  "vct": "https://<wallet host>/vct/financial-claims",
  "title": "Lebone financial claims",
  "demo": true,
  "evidence": [{"type": "VoiceCallIssuance", "channel": "Amazon Connect", "call_id": "…"}],
  "_sd": ["…", "…"], "_sd_alg": "sha-256"
}
// disclosed claim
{"type": "BALANCE", "operator": "GTE", "threshold": 20000, "currency": "ZAR", "met": true}
```

| Claim | Rule (over up to 180 days of sandbox data) |
|---|---|
| `BALANCE` | Available balance ≥ threshold (default R50,000) |
| `INFLOW` | Average monthly credits ≥ threshold (default R30,000) |
| `SALARY` | At least *n* months with a credit ≥ R20,000 (default 3) |
| `NO_OVERDRAFT` | Running balance never negative in the period |

Only claims that are met get issued; unmet ones are reported back to the caller.

## Wallet and verifier

| Method and path | Auth | Purpose |
|---|---|---|
| `GET /` | none | Landing page |
| `GET /wallet` | none | Wallet UI |
| `POST /api/holder/login` `{pin}` | PIN | Returns a 12-hour HMAC session token |
| `GET /api/calls`, `GET /api/calls/<id>` | session | Calls, transcript and credentials per call |
| `GET /api/credential?code=1234` | none, with lockout | Resolve an active 4-digit code |
| `GET /api/credential?ref=…` | ref | Credential by its unguessable reference |
| `POST /api/present` `{ref, disclose[]}` | ref | Selective-disclosure presentation plus a short link |
| `GET /v/<id>`, `GET /api/presentation/<id>` | link | Short link for QR codes (30 days) |
| `POST /api/verify` `{token}` | none | Signature, expiry, disclosure and issuer checks |
| `GET /verify` | none | Verifier UI |

The 4-digit code is a 24-hour alias for the credential's unguessable `ref`. Codes are unique
among active credentials. Five wrong codes from one IP block code lookups for 15 minutes.

## Security and privacy

- **No secrets in code or Lambda environment variables.** Investec credentials and the holder PIN come in as `NoEcho` parameters and live in Secrets Manager; Lambdas get only the ARN.
- **The signing key never leaves KMS.**
- **Raw transactions are evaluated in memory and dropped.** Credentials carry thresholds only.
- **Least-privilege IAM per function.** Only the wallet function URL is public, and a contract test enforces this.
- **Call records** keep the last 4 digits of the caller's number and expire after 7 days.
- **Read-only banking.** The agent has no payment tools at all.
- **Contract tests** check that no secret parameter appears in any Lambda environment, that the tool names match the gateway's `<target>___<tool>` names, that every flow transition resolves, and that every handler imports from the built zip in isolation.

## Repository layout

| Path | What |
|---|---|
| `gateway.py` | CloudFormation template generator and `synth` / `package` / `deploy` / `outputs` / `attach-number` CLI |
| `gateway/investec_client.py` | Stdlib Investec OAuth and GET client: token cache, 401 retry, non-JSON errors |
| `gateway/banking_snapshot.py` | Balance and latest-transaction tool with the `DEMO-1042` alias |
| `gateway/lambda_function.py` | Snapshot Lambda handler; strips the `<target>___` prefix |
| `gateway/voice_agent.py` | Lex code hook: Bedrock loop, guards, call recording, MCP client |
| `gateway/local_mcp.py` | FastMCP wrapper for local testing with MCP Inspector |
| `gateway/tool-schema.json`, `vault/tool-schema.json` | Gateway tool schemas |
| `vault/issuer_tool.py` | Credential issuer gateway target |
| `vault/predicates.py`, `vault/sdjwt.py` | Claim rules and SD-JWT issue, present and verify |
| `vault/common.py` | KMS, DynamoDB, codes, lockout, presentations, holder sessions |
| `vault/calls.py` | Call records for the live-call view |
| `vault/wallet.py`, `vault/landing.py` | Function URL handler, wallet and verifier UI, landing page |
| `connect/` | Notes from the Amazon Q in Connect AI-agent path (see lessons learned) |
| `deploy/chat_test.py` | Chat with the deployed flow from a terminal |
| `tests/` | 66 offline tests plus one live sandbox test |
| `reports/`, `research_notes/` | Background research behind the MVP plan |

## Local development and tests

```bash
make setup                  # uv venv (Python 3.12) + dev dependencies
cp .env.example .env        # fill in: shared Investec sandbox credentials from
                            # github.com/Investec-Developer-Community/investec_open_api README,
                            # HOLDER_PIN (wallet PIN), AWS_REGION=eu-west-2
make test                   # offline: tools, handlers, contract, MCP, SD-JWT, predicates, calls
make live                   # one live call to the Investec sandbox
make mcp                    # local MCP server on http://127.0.0.1:8000/mcp
make inspect                # MCP Inspector against it
make lint                   # synth the template + cfn-lint
```

Offline tests use moto for DynamoDB and Secrets Manager and a local P-256 key in place of KMS.

## Deploy from scratch

**Prerequisites**
- AWS account and CLI credentials; region `eu-west-2` (London has Connect, Lex, Bedrock and AgentCore).
- Bedrock access to `amazon.nova-pro-v1:0`. For Claude, submit Anthropic's use-case form in the Bedrock console and pass `--model-id`.
- An Amazon Connect instance and a claimed number. A US DID is reachable internationally; US toll-free numbers often aren't.

```bash
# 1. Connect instance + number (once)
aws connect create-instance --region eu-west-2 --identity-management-type CONNECT_MANAGED \
  --instance-alias <alias> --inbound-calls-enabled --outbound-calls-enabled
aws connect search-available-phone-numbers --region eu-west-2 --target-arn <instance-arn> \
  --phone-number-country-code US --phone-number-type DID
aws connect claim-phone-number --region eu-west-2 --target-arn <instance-arn> --phone-number <number>

# 2. Stack (creates the artifact bucket if needed)
python gateway.py deploy --artifact-bucket <unique-bucket> \
  --connect-instance-url https://<alias>.my.connect.aws --connect-integration-id investec-banking-mcp \
  --connect-instance-arn <instance-arn> --escalation-queue-arn <BasicQueue arn>

# 3. Point the number at the flow
python gateway.py attach-number --phone-number-id <phone-number-id>

# 4. Smoke test
python deploy/chat_test.py "What's my balance? Reference DEMO-1042." "Prove my balance is over R20,000."
python gateway.py outputs     # WalletUrl, gateway URLs, bot alias, flow ARN
```

A brand-new Connect instance's OIDC discovery document can take a few minutes to become
reachable from AgentCore. If the JWT gateway fails with "Failed to fetch discovery document",
delete the rolled-back stack and deploy again.

## Costs

Roughly a few US dollars for a short demo, mostly fixed monthly items:

| Item | Price |
|---|---|
| Phone number | Small monthly fee, plus per-minute telephony |
| Connect voice and chat | About $0.038 per voice minute |
| KMS keys | $1 per month each |
| Secrets Manager | $0.40 per month per secret |
| Lambda, Lex, DynamoDB on demand, AgentCore Gateway, Bedrock | Per request, pennies at demo volume |

## Teardown

```bash
aws cloudformation delete-stack --region eu-west-2 --stack-name investec-voice-mvp
aws connect release-phone-number --region eu-west-2 --phone-number-id <id>
aws s3 rb s3://<artifact-bucket> --force
# CloudWatch log groups and vended-log deliveries are retained; delete them if you want zero storage cost.
```

KMS keys enter a pending-deletion window (7 to 30 days) and stop costing money once deleted.

## Design decisions and lessons learned

- **Amazon Q in Connect AI agents versus Lex + Bedrock.** The first build used a Connect orchestration AI agent with the gateway registered as an MCP server.
  - Wiring worked through the API, with two undocumented details: the tool ID is `gateway_<namespace>__<target>___<tool>`, and the security profile must be attached to the agent's `:$SAVED` ARN.
  - Connect's *Get customer input* still failed before ever invoking the bot.
  - Switching to a Lex FallbackIntent code hook with our own Bedrock loop gave full control and worked first time. AgentCore stays in the call path through an IAM-auth gateway.
- **Two gateways.** The CUSTOM_JWT gateway (Connect-issued JWT) is kept for the AI-agent path. The voice agent uses the AWS_IAM gateway with SigV4.
- **Nova Pro.** Claude on Bedrock needs Anthropic's use-case form for the account. Nova Pro worked immediately, at about 1 to 4 seconds per turn.
- **The model invented a wallet code once.** The guard described above now enforces that codes come only from tool results.
- **4-digit codes.** Memorable over the phone. Safety comes from 24-hour aliases, uniqueness, the per-IP lockout and the PIN-gated call view.
- **One zip for every function** keeps packaging simple. A test imports each handler from the zip alone; it caught a missing module that had broken issuing.
- **Rebrand.** Callers hear a fictional bank so the demo never implies an Investec product. The data source is still labelled honestly inside every credential.

## Known limitations

- **No real telephony test was automated.** Testing used the Connect chat channel, which shares the flow, bot and agent.
- **The banker queue is unstaffed** unless someone signs into the Connect softphone.
- **The lockout is per IP,** so a shared network shares one 5-attempt budget.
- **Demo identity only.** A single demo holder (`DEMO-1042`) and PIN; there are no per-user accounts or caller authentication.
- **Self-issued credentials.** They're signed by this app's key rather than by the bank. As tshepo-vault notes, production should have the bank issue or countersign.
