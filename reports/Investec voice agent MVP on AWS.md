# Ship the Investec voice agent laptop-first

The fastest route to a working demo is to build and test the whole tool layer on a laptop, and touch real AWS only for the two mandatory services. The tool layer is an Investec sandbox client, a stdlib-only Python Lambda handler, the AgentCore tool schema and a local FastMCP wrapper. The two mandatory services are an Amazon Connect instance running agentic self-service and one AgentCore Gateway with one Lambda target. The team does not need Investec credentials: the public sandbox accepts the shared credentials published in the Investec Developer Community repo, and every endpoint in the team's draft spec answered correctly in a live test on 2026-12-10. The draft one-shot prompt is mostly right about the Investec API, but it has about a dozen defects that would break or weaken the build on AWS. The most serious are: passing NoEcho secrets into plaintext Lambda environment variables, ignoring the `target___tool` name prefix, not specifying the 2025 MCP protocol version Connect requires (which cannot be changed later), allowing underscores in AgentCore names, treating transaction amounts as signed, and leaving the `<message>` tags out of the Connect prompt (without them the caller hears nothing). No emulator covers Amazon Connect. LocalStack now requires an auth token, and its AgentCore emulation is on paid plans only. So the local stack should be pytest with fixtures, moto, the FastMCP wrapper and MCP Inspector, with MiniStack as an optional token-free CloudFormation rehearsal. The one open question is region. AWS's own pages disagree on whether the AgentCore control plane exists in London (eu-west-2). Ireland (eu-west-1), the fallback the notes suggested, does not offer Connect AI agents, so Frankfurt (eu-central-1) is the real fallback.

## The Investec sandbox works today with no signup or Investec account

The draft's API facts hold up. A live run on 2026-12-10 against `https://openapisandbox.investec.com` got a token from `POST /identity/v2/oauth2/token`, using HTTP Basic `client_id:client_secret`, an `x-api-key` header and form body `grant_type=client_credentials`. The response was **`expires_in: 1799` as an integer, with no `scope` parameter needed**. The sandbox grants `accounts balances beneficiarypayments transactions transfers` by default ([Investec community README](https://github.com/Investec-Developer-Community/investec_open_api/blob/master/README.md)). The community wiki's own example shows `expires_in` as the *string* `"1799"` and tells developers to re-authenticate after 30 minutes ([Investec Community Wiki](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-authenticate)). Parsing with `int(...)` therefore handles both. The sandbox accepted token requests without `x-api-key`, but production documentation requires it, so keep sending it. The three GET endpoints, `/za/pb/v1/accounts`, `/accounts/{id}/balance` and `/accounts/{id}/transactions`, return JSON wrapped as `{"data": ..., "links": ..., "meta": {"totalPages": 1}}`. Transactions take **`fromDate`/`toDate` as `YYYY-MM-DD`, and the filter applies to `postingDate`** ([Community Wiki: transaction data](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-get-your-transaction-history)).

Four sandbox quirks matter for the code. First, **`amount` is always positive; direction comes only from `type` (`CREDIT`/`DEBIT`)**. A draft that reads the sign from the number reports every debit as money in. Second, **error bodies are not reliably JSON**: a bad bearer token returns 401 with an empty body, and a bad account ID returns a plain-text 400 (`The specified account is invalid. (Parameter 'accountId')`). An unguarded `response.json()` crashes on both. Third, the data is synthetic and rolling. Transactions cover roughly the 90 days ending today, and `postingDate` can run two days into the future, so tests must assert on shapes, not values. Fourth, the community wiki says to ignore transactions whose `postedOrder` is 0 ([Community FAQs](https://investec.gitbook.io/programmable-banking-community-wiki/feedback-and-support/community-faqs)). The first account returned is "Mr Smith", "Private Bank Account", with an available balance of **33,607.16 ZAR**, which is the natural target for the `DEMO-1042` alias.

The Investec Developer Community repo README publishes shared sandbox credentials under "Running in Sandbox mode" ([investec_open_api README](https://github.com/Investec-Developer-Community/investec_open_api/blob/master/README.md)). They worked in the live test. The repo is community-maintained and not endorsed by Investec, and nothing guarantees the values won't be rotated, so the team should copy them into an untracked `.env`, keep them out of code and prompts, and re-check them on demo morning. Investec's portal also has a Sandbox section with the same kind of values ([developer.investec.com](https://developer.investec.com/individuals)). Production keys need an Investec South Africa Private Banking main account holder, so they are out of scope for the hackathon. No IP allow-listing applies. The host sits behind Cloudflare and Apigee on an AWS eu-west-1 address, so a non-VPC Lambda in London or Frankfurt reaches it over default egress. No rate limit is published, and 15 back-to-back token calls all succeeded.

## Only Connect and AgentCore Gateway need real AWS

Connect reaches the tool through a specific chain. Connect acts as the MCP client and signs **its own JWT**. The gateway's inbound authorizer must therefore be `CUSTOM_JWT`, with the discovery URL set to `https://<instance>.my.connect.aws/.well-known/openid-configuration` and the allowed audience set to the Connect **Integration identifier**. Cognito is not involved. The gateway must declare a **2025 MCP protocol version (`2025-03-26`, `2025-06-18` or `2025-11-25`), and this setting cannot be changed after creation**. One gateway serves exactly one Connect instance ([Connect: integrate an MCP server](https://docs.aws.amazon.com/connect/latest/adminguide/3p-apps-mcp-server.html)). On the Connect side the team builds an Orchestration AI agent copied from `SelfServiceOrchestrator`, a security profile that grants the MCP tools, the default Self Service agent setting, a Conversational AI bot with the Connect AI agent intent, and a flow that calls that bot from a Get customer input block and branches on the `Tool` session attribute for `Complete` and `Escalate`. The orchestration prompt **must wrap replies in `<message>` tags, or customers see and hear nothing** ([Connect agentic self-service](https://docs.aws.amazon.com/connect/latest/adminguide/agentic-self-service.html)). **MCP tool calls time out at 30 seconds** ([Connect MCP tools](https://docs.aws.amazon.com/connect/latest/adminguide/ai-agent-mcp-tools.html)).

The gateway side fits in CloudFormation. `AWS::BedrockAgentCore::Gateway` requires `Name`, `AuthorizerType` and `RoleArn`, and the name pattern `^([0-9a-zA-Z][-]?){1,48}$` **forbids underscores** ([Gateway CFN](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-gateway.html)). `AWS::BedrockAgentCore::GatewayTarget` uses the same rule for target names, takes an inline `ToolSchema.InlinePayload` array of tool definitions, and accepts exactly one credential provider: `GATEWAY_IAM_ROLE` for Lambda targets ([GatewayTarget CFN](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-gatewaytarget.html)). The Lambda receives the tool arguments as a flat `event` dictionary. The tool name arrives in `context.client_context.custom['bedrockAgentCoreToolName']` as **`<target>___<tool>`, with three underscores, and the handler must strip the prefix**. AWS's own boilerplate has a bug here: it assigns `toolName` and then tests `tool_name`. Schemas support only `string`, `number`, `integer`, `boolean`, `array` and `object`, and **`enum`, `format`, `pattern` and `default` are not documented** for them ([AgentCore Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html); [tool naming](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-tool-naming.html)). The rest of the Connect setup should be done by hand in the console. The integration registration, security-profile tool grants, bot, default agent selection, flow and phone number have no reliable CloudFormation path. `AWS::Wisdom::AIAgent` lists inconsistent `Type` enum values (no `ORCHESTRATION`), so it is a stretch goal at best ([AWS::Wisdom::AIAgent](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-wisdom-aiagent.html)).

The local toolchain therefore has a clear boundary. **No emulator covers Connect contact flows, Lex voice or Connect AI agents.** moto implements only instance CRUD for `connect` and only Memory events for `bedrock-agentcore` ([moto connect](https://docs.getmoto.org/en/latest/docs/services/connect.html); [moto bedrock-agentcore](https://docs.getmoto.org/en/latest/docs/services/bedrock-agentcore.html)). LocalStack changed significantly this year. **Since 23 March 2026 (v2026.03.0) every LocalStack image needs an account auth token, including in CI.** The free Hobby plan is for non-commercial use only, which an NTT Data/Investec hackathon arguably is not ([LocalStack blog](https://blog.localstack.cloud/localstack-single-image-next-steps/); [LocalStack pricing](https://www.localstack.cloud/pricing)). LocalStack's AgentCore Gateway emulation, which handles `tools/list` and `tools/call` against inline-schema Lambda targets, arrived in v2026.11.0 on the **paid Base/Ultimate plans only**. It does not enforce inbound auth and offers only partial CloudFormation support ([LocalStack AgentCore docs](https://docs.localstack.cloud/aws/services/bedrock-agentcore/)). That is no closer to production than a free FastMCP wrapper, so skip LocalStack. For a token-free local CloudFormation and Lambda rehearsal, MiniStack (MIT, `ministackorg`) is the drop-in alternative on port 4566 ([PyPI ministack](https://pypi.org/project/ministack/)). SAM CLI cannot inject `ClientContext` ([aws-sam-cli #1177](https://github.com/aws/aws-sam-cli/issues/1177)), so test the handler with a fake `SimpleNamespace` context in pytest rather than with `sam local invoke`.

A FastMCP server that imports the same handler gives the team a functional stand-in for the gateway. Run it at `http://localhost:8000/mcp` and connect MCP Inspector with `npx @modelcontextprotocol/inspector --server-url http://localhost:8000/mcp --transport http` ([FastMCP quickstart](https://gofastmcp.com/getting-started/quickstart); [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector)). FastMCP's in-memory `Client(mcp)` also lets pytest exercise the MCP layer without a subprocess ([FastMCP testing](https://gofastmcp.com/patterns/testing)). Neither reproduces JWT auth, the `___` prefix or Connect's own tool-calling model, so those must be checked on real AWS. An optional Ollama chat loop using native tool calling (`qwen3` or `llama3.1`) can smoke-test the agent instructions locally ([Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling)). A local 8B model will not behave like Connect's model, though, so treat it as a schema check, not proof that the guardrails hold.

## London is the plan, but AWS documentation conflicts on AgentCore there

**Conflicting evidence, verify before building:** The Connect regions page lists **London (eu-west-2)** for both agent assist (Connect AI agents) and **agentic voice**. Cape Town is excluded from both ([Connect regions](https://docs.aws.amazon.com/connect/latest/adminguide/regions.html)). The AgentCore regions page lists London for Gateway and Identity ([AgentCore regions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html)). However, the AWS General Reference endpoint table lists the Gateway *data-plane* endpoint in eu-west-2 but the **AgentCore control-plane endpoints only in us-east-1/2, us-west-2, ap-southeast-1/2, ap-south-1, ap-northeast-1, eu-west-1 and eu-central-1. London is not among them** ([AgentCore endpoints and quotas](https://docs.aws.amazon.com/general/latest/gr/bedrock_agentcore.html)). Without the control plane, the team cannot create a gateway in London, whatever the data-plane table says. The research notes offered eu-west-1 as a fallback. That is wrong for this stack, because **Ireland does not appear in Connect's agent-assist or agentic-voice region lists**. **Frankfurt (eu-central-1) is the only European region that appears in all three tables.** Spend the first five minutes on real AWS opening the AgentCore Gateway console in eu-west-2, or running `aws bedrock-agentcore-control list-gateways --region eu-west-2`. If that fails, build everything, including the Connect instance, in eu-central-1. Keeping the gateway and Connect instance in the same region is the safe assumption, although no source confirms that cross-region integration is impossible. Either region works for a South African audience: Cape Town lacks the AI features, so the demo uses a UK or US number, or the Connect test chat and softphone.

Cost is negligible at hackathon scale. Connect's current plan charges **$0.038 per voice minute, including AI self-service and Nova Sonic, plus telephony**, and new instances get a two-month trial of 100,000 voice minutes per month ([Connect pricing](https://aws.amazon.com/connect/pricing); [pricing appendix](https://aws.amazon.com/products/connect/customer/pricing/appendix/)). Gateway calls cost **$0.005 per 1,000 invocations** ([AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)). The researchers estimate the full real-AWS footprint stays under about $20. Release the claimed phone number afterwards, because it is billed daily.

## Twelve defects in the draft one-shot prompt

The draft gets the Investec endpoints, Basic auth, `x-api-key`, token caching and output shape right. The table below lists what it gets wrong or leaves out, all of which the revised prompt fixes.

| # | Draft behaviour | Why it fails | Correction |
|---|---|---|---|
| 1 | NoEcho parameters passed into Lambda environment variables | NoEcho only masks CloudFormation output. Environment variables are plaintext to anyone with `lambda:GetFunctionConfiguration` | Create an `AWS::SecretsManager::Secret` from the NoEcho params. The Lambda gets only the secret ARN and reads it once per cold start |
| 2 | `REPLACE_ME` fallback used silently | Calls fail with an opaque 401 | Detect `REPLACE_ME` or a missing value and return `status: "not_configured"` with a spoken message |
| 3 | Tool name dispatched as-is | The gateway sends `investec___get_investec_account_snapshot` | Strip everything up to the first `___`, using one variable name |
| 4 | HTTP library unspecified | `requests` is not in the Lambda runtime ([AWS blog](https://aws.amazon.com/blogs/compute/upcoming-changes-to-the-python-sdk-in-aws-lambda)) | Use stdlib `urllib.request` with explicit timeouts, so no layer or build step is needed |
| 5 | Error bodies parsed as JSON | Investec returns an empty 401 body and a plain-text 400 body | Try JSON, fall back to text, and return a structured error dict. Never raise to the gateway |
| 6 | Amount sign taken from the number | Sandbox amounts are always positive | Set `direction` from `type`, and make `amount` negative for DEBIT |
| 7 | "Last 7 days" not mapped to parameters | Without dates the call fetches about 90 days of data | Send `fromDate`/`toDate` (YYYY-MM-DD, SAST). Skip `postedOrder == 0`, then pick the latest by `transactionDate` and `postedOrder` |
| 8 | No latency budget | Connect aborts MCP calls at 30 s | Use a 4 s per-request timeout, a 15 s Lambda timeout and no VPC. Cache the token globally and refresh it 60 s before expiry |
| 9 | Gateway or target names unconstrained | The AgentCore name regexes reject underscores | Use gateway `investec-voice-gw` and target `investec` |
| 10 | MCP version and authorizer unspecified | Connect needs a 2025 MCP version (immutable) and CUSTOM_JWT against the instance's OIDC discovery URL and Integration identifier | Make both explicit CloudFormation parameters and properties |
| 11 | Connect prompt lacks `<message>` tags | The caller hears nothing | Wrap every reply in `<message>` tags, refer to the tool by its prefixed name, and add filler phrasing |
| 12 | Edits files that don't exist and implies Connect is automated | The repo is empty, and the Connect AI agent, bot, flow and number are console-only | Create every file from scratch, including the local FastMCP wrapper, fixtures and tests, plus a console checklist |

Two smaller corrections round this out. `currency` should come from the balance response, falling back to `ZAR`, rather than being hard-coded. The tool schema must avoid `enum` and `default` and keep a single string input.

## Conclusion: the integration contract, not the code, is the risk

The Python here is perhaps 300 lines and the Investec API is already proven. What can sink the demo is a handful of one-way settings on the integration between Connect and AgentCore: the MCP protocol version, the JWT audience matching the Integration identifier, the region, and the `<message>` wrapper. None of them can be emulated, and the MCP version cannot be changed after creation. So the team should create the Connect instance and confirm the AgentCore region in the first hour, in parallel with local coding. They should also prove the voice path with a Connect Constant tool before attaching the MCP tool, so that speech problems and tool problems never have to be debugged together. The LocalStack licensing change is less of a loss than it looks: for this architecture, a FastMCP wrapper with contract tests gives more fidelity than any emulator, because the tool schema JSON is the one thing shared byte-for-byte between laptop and cloud.

## Recommended architecture and build plan

The architecture is: caller → Amazon Connect (eu-west-2, or eu-central-1 if AgentCore is missing) → contact flow → Get customer input (Conversational AI bot) → Orchestration AI agent → MCP tool `investec___get_investec_account_snapshot` → AgentCore Gateway `investec-voice-gw` (CUSTOM_JWT, Connect OIDC, MCP 2025-03-26) → Lambda target `investec` (GATEWAY_IAM_ROLE) → Python 3.12 Lambda (stdlib urllib, no VPC, credentials from Secrets Manager) → Investec sandbox. Locally, the same handler sits behind a FastMCP server and reads `.env`.

Run the two tracks in parallel. The real-AWS track has long lead times (instance creation, number claims, region checks), so one person should start it at minute zero while the others build locally.

**Local track (free, no AWS account needed)**

| Order | Step | Time (est.) |
|---|---|---|
| L1 | Install Python 3.12, uv, Node 22+ and the AWS CLI. Create `.env` from `.env.example` and paste in the shared sandbox values from the community README | 15 min |
| L2 | Paste the revised one-shot prompt into Claude Code to generate the client, tool, handler, schema, FastMCP wrapper, `gateway.py`, Connect prompt and tests | 20–40 min |
| L3 | Run `pytest` (offline, fixture-based), then `INVESTEC_LIVE=1 pytest -m live` against the real sandbox | 10 min |
| L4 | Run `python gateway/local_mcp.py` and call the tool from MCP Inspector | 10 min |
| L5 | Run `python gateway.py synth` and `cfn-lint build/template.json`, and confirm the property names with `aws cloudformation describe-type` | 15 min |
| L6 | Optional: an Ollama chat loop with the agent instructions, and a MiniStack CloudFormation rehearsal | 30–60 min |

**Real-AWS track (mandatory for the demo)**

| Order | Step | Time (est.) |
|---|---|---|
| A1 | Check whether the AgentCore Gateway console or CLI works in eu-west-2. If not, switch everything to eu-central-1 | 5 min |
| A2 | Create the Connect instance in that region and note its `https://<alias>.my.connect.aws` URL. Choose an Integration identifier such as `investec-banking-mcp` (permanent) | 15–30 min |
| A3 | Claim a UK DID, toll-free or 03xx number, or a US DID. Meanwhile, test with chat or the softphone | 10 min, plus any regulatory delay |
| A4 | Run `python gateway.py deploy` with the instance URL, Integration identifier and sandbox credentials, then invoke the Lambda directly with a test event | 15 min |
| A5 | In the Connect console, add an MCP server integration that selects the gateway, using the same Integration identifier | 10 min |
| A6 | Create an Orchestration agent from `SelfServiceOrchestrator`, first with a Constant tool, using the prompt plus `<message>` tags. Publish it and set it as the default Self Service agent | 20 min |
| A7 | Create the Conversational AI bot (Connect AI agent intent) and the flow (Get customer input, then branch on `Tool` for Complete/Escalate). Test via chat, then voice | 30 min |
| A8 | Add a security profile granting the MCP tool, swap the Constant tool for `investec___get_investec_account_snapshot`, and Publish | 15 min |
| A9 | Rehearse the persona scripts by chat and then phone, watching Lambda and gateway CloudWatch logs (`ExceptionLevel: DEBUG`) | 30 min |

## Revised one-shot build prompt for Claude Code

Paste the block below into Claude Code at the repository root. It contains no credentials. The team adds the sandbox values to `.env` by hand.

````text
You are building, from an EMPTY repository, the tool layer and AWS deployment for a hackathon MVP:
an Amazon Connect agentic-self-service voice agent ("Investec private banking assistant") that
calls ONE MCP tool exposed by Amazon Bedrock AgentCore Gateway. The tool is backed by a Python
Lambda that reads the Investec Open API SANDBOX. No files exist yet: create every file listed
below. Do not add features beyond this spec. Work top to bottom, then run the tests and fix
failures until they pass.

=== HARD CONSTRAINTS ===
1. Lambda runtime code uses ONLY the Python standard library plus boto3 (bundled in the Lambda
   runtime). No requests/httpx. Use urllib.request with an explicit timeout on every call.
2. NEVER hard-code Investec client IDs, secrets or API keys in any file, test, fixture or
   comment. Local code reads them from a .env file that a human fills in. Create .env.example
   with placeholder values only:
     INVESTEC_BASE_URL=https://openapisandbox.investec.com
     INVESTEC_CLIENT_ID=REPLACE_ME
     INVESTEC_CLIENT_SECRET=REPLACE_ME
     INVESTEC_API_KEY=REPLACE_ME
     DEMO_ACCOUNT_ALIAS=DEMO-1042
     AWS_REGION=eu-west-2
   Create .gitignore with: .env, .envrc, .DS_Store, .venv/, build/, *.zip, cassettes/,
   __pycache__/, .pytest_cache/.
3. Read-only. Only GET data endpoints. No payment, transfer or beneficiary tools.
4. AgentCore names: gateway names must match ^([0-9a-zA-Z][-]?){1,48}$ and target names
   ^([0-9a-zA-Z][-]?){1,100}$ (NO underscores). Use gateway name "investec-voice-gw" and target
   name "investec". The tool is therefore exposed to Connect as
   "investec___get_investec_account_snapshot" (three underscores).
5. Latency: Amazon Connect aborts MCP tool calls after 30 seconds. Use a 4-second timeout per
   HTTP request, a 15-second Lambda timeout, 256 MB memory, and NO VpcConfig.
6. The tool never raises to its caller. Every outcome is a JSON-serialisable dict with a
   "status" field and a short, speakable "message".

=== FILES TO CREATE ===

--- gateway/investec_client.py (stdlib + boto3 only) ---
- BASE_URL = os.environ.get("INVESTEC_BASE_URL", "https://openapisandbox.investec.com").rstrip("/")
- Exceptions: NotConfiguredError, InvestecApiError(status: int, detail: str).
- load_credentials() -> (client_id, client_secret, api_key), cached in a module global:
  * If INVESTEC_SECRET_ARN is set: boto3 secretsmanager.get_secret_value once, json.loads the
    SecretString with keys client_id, client_secret, api_key.
  * Else read INVESTEC_CLIENT_ID / INVESTEC_CLIENT_SECRET / INVESTEC_API_KEY from os.environ.
  * If any value is missing, empty or "REPLACE_ME", raise NotConfiguredError.
- get_token(): module-global cache {token, expires_at}. If still valid (expires_at - 60s), reuse.
  Otherwise POST {BASE_URL}/identity/v2/oauth2/token with headers:
    Authorization: "Basic " + base64(client_id + ":" + client_secret)
    x-api-key: api_key
    Accept: application/json
    Content-Type: application/x-www-form-urlencoded
  body: grant_type=client_credentials (NO scope parameter).
  Parse expires_in with int(...): the docs show it as a string, the sandbox returns an int.
  Default to 1799 if absent.
- _http(method, url, headers, data=None) -> (status, body_text): the ONLY function that touches
  the network (tests patch it). Uses urllib.request.urlopen(req, timeout=4). Catch
  urllib.error.HTTPError and return (e.code, e.read().decode(errors="replace")). Catch
  URLError/timeout and raise InvestecApiError(0, "network error").
- _parse(status, body_text): if 200 <= status < 300, return json.loads(body_text). Otherwise try
  json.loads for the detail and fall back to the raw text (Investec returns an EMPTY body on 401
  and PLAIN TEXT on 400 for an invalid accountId), then raise InvestecApiError(status, detail).
- _get(path, params=None): GET with Authorization: Bearer <token> and Accept: application/json.
  Build the query with urllib.parse.urlencode. URL-quote path segments. On 401, clear the
  cached token and retry exactly once.
- list_accounts() -> data["accounts"]                          (GET /za/pb/v1/accounts)
- get_balance(account_id) -> data                              (GET /za/pb/v1/accounts/{id}/balance)
- get_transactions(account_id, from_date, to_date) -> data["transactions"]
      (GET /za/pb/v1/accounts/{id}/transactions?fromDate=YYYY-MM-DD&toDate=YYYY-MM-DD;
       Investec filters these on postingDate)
- Log status codes and paths, never tokens or credentials.

--- gateway/banking_snapshot.py ---
- get_investec_account_snapshot(account_alias: str) -> dict
- Alias guardrail: normalise with .strip().upper(). Only the value of DEMO_ACCOUNT_ALIAS
  (default "DEMO-1042") is accepted, and it resolves to the FIRST account from list_accounts().
  Any other alias returns {"status": "not_found", ...} without calling the balance or
  transactions endpoints.
- Date window: SAST = timezone(timedelta(hours=2)) (South Africa has no DST; avoid zoneinfo).
  to_date = today in SAST, from_date = to_date - 7 days, both formatted YYYY-MM-DD.
- Latest transaction: drop items whose postedOrder == 0. Sort the rest by
  (transactionDate, postedOrder) descending and take the first. If none, latest_transaction is
  None.
- Sign and direction: the sandbox "amount" is ALWAYS positive. direction = "credit" if
  type == "CREDIT" else "debit". amount = +abs(amount) for credit, -abs(amount) for debit,
  rounded to 2 decimal places.
- description: collapse runs of whitespace into single spaces and strip.
- Success output (exact keys):
  {"status": "ok",
   "account_name": account.get("referenceName") or account.get("accountName"),
   "available_balance": float(balance["availableBalance"]),
   "currency": balance.get("currency") or "ZAR",
   "latest_transaction": {"date": ..., "description": ..., "direction": ..., "amount": ...} | None,
   "message": a one- or two-sentence voice-friendly summary, e.g. "Your available balance is
     R33,607.16. Your most recent transaction was a debit of R237.29 at SASOL KURUMAN on
     2026-09-10."}
  The message must NEVER contain accountId or accountNumber values. Format rand amounts as
  R12,345.67.
- Error outputs (same keys, with available_balance/latest_transaction None and account_name
  None):
    NotConfiguredError -> status "not_configured", message "Banking data isn't available right
      now."
    InvestecApiError or any other exception -> status "upstream_error", message "I couldn't
      reach the bank just now. Please try again shortly." Log the exception type and status,
      not secrets.
    unknown alias -> status "not_found", message "I couldn't find that account."
- TOOLS = {"get_investec_account_snapshot": get_investec_account_snapshot}

--- gateway/lambda_function.py ---
- lambda_handler(event, context):
  * event is the FLAT argument dict from the AgentCore Gateway (no MCP envelope); treat None as
    {}.
  * Read raw_name = context.client_context.custom["bedrockAgentCoreToolName"] defensively
    (client_context or custom may be None when invoked directly). Strip the target prefix:
    if "___" in raw_name, take raw_name.split("___", 1)[1]. Use ONE variable name throughout
    (the AWS sample has a toolName/tool_name bug). If no name is available, default to
    "get_investec_account_snapshot".
  * Unknown tool -> {"status": "error", "message": "Unknown tool"}.
  * Call TOOLS[name](**filtered_args), passing only parameters that are in the function
    signature, and return the dict.

--- gateway/tool-schema.json ---
A JSON ARRAY with one AgentCore ToolDefinition (camelCase keys, the AgentCore API format):
[{"name": "get_investec_account_snapshot",
  "description": "Read-only. Returns the customer's available balance and most recent
    transaction from the last 7 days for their demo Investec private bank account. Always pass
    account_alias DEMO-1042.",
  "inputSchema": {"type": "object",
    "properties": {"account_alias": {"type": "string",
      "description": "Demo account alias. Use DEMO-1042."}},
    "required": ["account_alias"]}}]
Use only type/properties/required/items/description. NO enum, format, pattern or default.

--- gateway/local_mcp.py (dev only, never packaged into the Lambda) ---
- Load .env with python-dotenv, then import lambda_handler.
- from fastmcp import FastMCP; mcp = FastMCP("investec-local").
- Register a tool named exactly "get_investec_account_snapshot"
  (signature account_alias: str = "DEMO-1042", docstring = the schema description) that calls
  lambda_handler({"account_alias": account_alias}, fake_ctx), where fake_ctx =
  SimpleNamespace(client_context=SimpleNamespace(custom={"bedrockAgentCoreToolName":
  "investec___get_investec_account_snapshot"})) so prefix stripping is exercised locally.
- if __name__ == "__main__": mcp.run(transport="http", host="127.0.0.1", port=8000)
  (MCP endpoint http://127.0.0.1:8000/mcp). Add a comment that the real gateway exposes the
  prefixed name and enforces Connect's JWT, which this wrapper does not.

--- gateway.py (repo root; stdlib + boto3) ---
CLI with subcommands:
  synth   -> writes build/template.json
  package -> zips gateway/investec_client.py, gateway/banking_snapshot.py and
             gateway/lambda_function.py (flat, at the zip root) into build/lambda.zip
  deploy  -> package + synth, uploads the zip to --artifact-bucket (create it if missing,
             in AWS_REGION), then boto3 CloudFormation create/update stack "investec-voice-mvp"
             with CAPABILITY_NAMED_IAM, waits, and prints the outputs. Reads InvestecClientId /
             InvestecClientSecret / InvestecApiKey from the environment (.env) and passes them
             as parameters; requires --connect-instance-url and --connect-integration-id.
  outputs -> prints the stack outputs
Region = AWS_REGION (default eu-west-2). Print a warning that AgentCore control-plane
availability in eu-west-2 is disputed in AWS docs and that eu-central-1 is the fallback
(eu-west-1 lacks Connect AI agents).

Template (generated as a Python dict):
Parameters:
  InvestecClientId, InvestecClientSecret, InvestecApiKey: Type String, NoEcho true,
    Default "REPLACE_ME".
  InvestecBaseUrl: Default https://openapisandbox.investec.com
  DemoAccountAlias: Default DEMO-1042
  ConnectInstanceUrl: e.g. https://my-instance.my.connect.aws (no trailing slash)
  ConnectIntegrationId: the Integration identifier that will be typed into Connect
    (letters, digits, - and _ ; permanent)
  ArtifactBucket, ArtifactKey
Resources:
  InvestecSecret: AWS::SecretsManager::Secret, SecretString = Fn::Sub JSON
    {"client_id":"${InvestecClientId}","client_secret":"${InvestecClientSecret}",
     "api_key":"${InvestecApiKey}"}.
    The NoEcho parameters MUST NOT appear in any Lambda Environment block: Lambda env vars are
    readable in plaintext by anyone with lambda:GetFunctionConfiguration.
  LambdaRole: trust lambda.amazonaws.com; AWSLambdaBasicExecutionRole managed policy;
    inline secretsmanager:GetSecretValue on Ref InvestecSecret only.
  SnapshotFunction: AWS::Lambda::Function, Runtime python3.12,
    Handler lambda_function.lambda_handler, Code from ArtifactBucket/ArtifactKey, Timeout 15,
    MemorySize 256, no VpcConfig, Environment: INVESTEC_SECRET_ARN (Ref InvestecSecret),
    INVESTEC_BASE_URL, DEMO_ACCOUNT_ALIAS.
  GatewayRole: trust bedrock-agentcore.amazonaws.com with Condition
    StringEquals aws:SourceAccount = ${AWS::AccountId}; inline lambda:InvokeFunction on
    SnapshotFunction.Arn.
  Gateway: AWS::BedrockAgentCore::Gateway
    Name investec-voice-gw, RoleArn GatewayRole.Arn, ProtocolType MCP,
    ProtocolConfiguration: Mcp: SupportedVersions ["2025-03-26"]
      (Connect requires a 2025 MCP version; it CANNOT be changed after creation),
    AuthorizerType CUSTOM_JWT,
    AuthorizerConfiguration: CustomJWTAuthorizer:
      DiscoveryUrl = ${ConnectInstanceUrl}/.well-known/openid-configuration,
      AllowedAudience = [ConnectIntegrationId]   (leave allowed clients/scopes empty),
    ExceptionLevel DEBUG.
  GatewayTarget: AWS::BedrockAgentCore::GatewayTarget
    Name investec, GatewayIdentifier = GetAtt Gateway.GatewayIdentifier,
    TargetConfiguration: Mcp: Lambda: LambdaArn SnapshotFunction.Arn,
      ToolSchema: InlinePayload = gateway/tool-schema.json converted to CloudFormation
      PascalCase (name->Name, description->Description, inputSchema->InputSchema,
      type->Type, properties->Properties, required->Required, items->Items; property NAMES
      such as account_alias stay unchanged),
    CredentialProviderConfigurations: [{CredentialProviderType: GATEWAY_IAM_ROLE}].
Outputs: GatewayUrl (GetAtt Gateway.GatewayUrl), GatewayId, FunctionName, SecretArn.
IMPORTANT: the sub-property names of AuthorizerConfiguration/CustomJWTAuthorizer and
ProtocolConfiguration/Mcp above are not verified. Before finalising, run
  aws cloudformation describe-type --type RESOURCE --type-name AWS::BedrockAgentCore::Gateway
and the same for AWS::BedrockAgentCore::GatewayTarget (if AWS credentials are available) and
cfn-lint build/template.json, and match the registry schema exactly if it differs.

--- connect/agent-instructions.txt ---
Text to ADD to a copy of Connect's default SelfServiceOrchestration prompt (do not drop the
default's tool and Complete/Escalate handling). Content:
- You are the Investec private banking voice assistant for a DEMO using sandbox data.
- EVERY reply to the customer MUST be wrapped in <message>...</message> tags. Text outside the
  tags is never spoken.
- Before calling a tool, say a short filler inside <message> tags, e.g.
  <message>One moment while I check that.</message>
- For balance or recent-activity questions, call investec___get_investec_account_snapshot with
  account_alias "DEMO-1042". Speak the tool's "message" field, or summarise it in at most two
  short sentences.
- If status is not "ok", apologise briefly and offer to transfer to a banker (Escalate).
- Never read out account numbers or IDs. Never give financial, investment or tax advice.
  Politely decline and offer a banker.
- You are read-only: you cannot make payments, transfers or changes. Say so and offer Escalate.
- If the customer reports a transaction they don't recognise, suspected fraud, or a lost card,
  reassure them briefly and use Escalate immediately.
- When the customer is done, use Complete.

--- connect/console-setup.md ---
A numbered console checklist (these steps are console-only for the MVP):
 1) Confirm AgentCore Gateway exists in the chosen region (eu-west-2, else eu-central-1).
 2) Create the Connect instance and note https://<alias>.my.connect.aws.
 3) Run python gateway.py deploy with that URL and the chosen Integration identifier.
 4) Connect console > Integrations > Add integration: type MCP server, the SAME Integration
    identifier, select gateway investec-voice-gw, associate the instance.
 5) AI agent designer: create an Orchestration agent copied from SelfServiceOrchestrator;
    prompt = default + connect/agent-instructions.txt; first add a CONSTANT test tool; keep
    Complete/Escalate.
 6) Create a security profile granting the MCP integration's tools and attach it to the agent.
 7) Publish the agent and set it as the default Self Service AI agent.
 8) Routing > Flows > Conversational AI: create a bot with the Connect AI agent intent.
 9) Flow: Set logging > Set voice > Get customer input (bot) > Check contact attributes
    (Lex session attribute "Tool"): Complete -> Disconnect, Escalate -> Set working queue +
    Transfer to queue, No match -> Disconnect.
10) Test via chat first, then claim a phone number (UK or US) and call it.
11) Swap the Constant tool for investec___get_investec_account_snapshot and Publish again.
Include a troubleshooting list: audience mismatch, non-2025 MCP version (recreate the
gateway), missing <message> tags, agent not published or not the default, security profile
missing the tool, tool call over 30 s, and checking CloudWatch logs for the Lambda and gateway.

--- tests (pytest; pytest-asyncio with asyncio_mode = "auto" in pyproject.toml) ---
tests/fixtures/accounts.json, balance.json, transactions.json: realistic sandbox shapes
  wrapped in {"data": ..., "links": {...}, "meta": {"totalPages": 1}}. Accounts include
  accountId, accountNumber, accountName, referenceName, productName, kycCompliant, profileId,
  profileName. Balance includes availableBalance, currentBalance and currency "ZAR".
  Transactions include type (CREDIT/DEBIT), transactionType, status, description (with extra
  spaces), postedOrder (one item with 0), postingDate, transactionDate, amount (positive) and
  runningBalance. Use obviously fake IDs.
tests/test_investec_client.py (patch _http): Basic header and x-api-key sent; no "scope" in
  the body; token cached across calls; expires_in as "1799" and as 1799 both work; 401 with an
  EMPTY body -> InvestecApiError; 400 with a PLAIN TEXT body -> InvestecApiError whose detail
  contains the text; the transactions URL contains fromDate= and toDate=; 401 triggers exactly
  one token refresh; REPLACE_ME credentials -> NotConfiguredError; the Secrets Manager path
  works using moto (@mock_aws).
tests/test_banking_snapshot.py (patch the client functions): DEMO-1042 (any case, padded)
  resolves to the first account; other aliases -> not_found with no balance call; a DEBIT
  gives a negative amount and direction "debit"; a CREDIT is positive; postedOrder 0 is
  skipped; no transactions -> latest_transaction None; the message contains no accountId or
  accountNumber; upstream errors -> upstream_error; the date window is 7 days in SAST.
tests/test_lambda_handler.py: the prefixed name "investec___get_investec_account_snapshot"
  dispatches; a missing client_context dispatches to the default tool; an unknown tool returns
  an error; the result is json.dumps-able.
tests/test_contract.py: tool names in gateway/tool-schema.json == TOOLS keys; required
  inputs are a subset of the function parameters; the schema uses only allowed keywords (no
  enum/format/pattern/default); gateway and target names match the AgentCore regexes; the
  synthesized template has NoEcho on all three Investec params, NO Lambda Environment value
  references them, SupportedVersions contains a 2025 version, AuthorizerType is CUSTOM_JWT,
  and Lambda Timeout <= 25.
tests/test_local_mcp.py: async with fastmcp.Client(local_mcp.mcp) lists the tool and calls it
  (client functions patched) and gets status "ok".
tests/test_live_sandbox.py: marked @pytest.mark.live and skipped unless INVESTEC_LIVE=1;
  loads .env, calls get_investec_account_snapshot("DEMO-1042"), and asserts status "ok" and
  the key and type shapes only. Do not assert exact values: sandbox data rolls daily.

--- requirements-dev.txt / pyproject.toml / Makefile ---
requirements-dev.txt: pytest, pytest-asyncio, fastmcp (pin the latest 2.x/3.x you resolve),
  python-dotenv, boto3, "moto[secretsmanager]", cfn-lint.
pyproject.toml: pytest config (asyncio_mode = "auto", markers: live), python >= 3.12.
Makefile targets: test, live, mcp (python gateway/local_mcp.py), inspect
  (npx @modelcontextprotocol/inspector --server-url http://127.0.0.1:8000/mcp --transport http),
  synth, lint (cfn-lint build/template.json), deploy.

=== FINISH ===
Run: pytest -q, then python gateway.py synth, then cfn-lint build/template.json. Fix all
failures. Finally print a short summary: files created, how to fill in .env, the exact deploy
command, and the remaining console-only steps from connect/console-setup.md. Do not run the
deploy yourself.
````
