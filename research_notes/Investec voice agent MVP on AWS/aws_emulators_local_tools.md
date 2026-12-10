# Local AWS Emulators and Open-Source Tools for a Serverless + Connect + AgentCore Stack (as of Dec 2026)

## LocalStack: licensing, editions and service coverage in 2026

### Takeaway
LocalStack no longer has a free, account-less Community image. Since 23 March 2026 (v2026.03.0) every image needs an auth token. The free "Hobby" plan is for non-commercial use only. It covers Lambda, CloudFormation, IAM, Secrets Manager and SSM, but not Bedrock or AgentCore. AgentCore emulation (Runtime, Gateway, GatewayTarget, Memory) arrived in v2026.11.0 on the paid Base/Ultimate plans and covers only part of the API. LocalStack does not emulate Amazon Connect or Amazon Q in Connect.

### Cited Findings
- **Single image and auth token (change in the last year):** LocalStack announced on 5 March 2026 that from 23 March 2026 "LocalStack for AWS" ships as a single image. The latest releases require an account and auth token, including in CI.
  - Community users can either authenticate or pin an older tag such as 4.12. LocalStack warns that pinning brings "parity drift, security debt".
  - Tokens are per user. Set one with `localstack auth set-token <token>` or `LOCALSTACK_AUTH_TOKEN`. CI uses a separate CI Auth Token. — [LocalStack blog: single image next steps](https://blog.localstack.cloud/localstack-single-image-next-steps/)
- From v2026.03.0 an auth token or CI auth token is required to start LocalStack. Third-party guides say the `LS_ACKNOWLEDGE_ACCOUNT_REQUIREMENT=1` bypass stopped working after 6 April 2026. — [LocalStack 2026.03.0 release](https://blog.localstack.cloud/localstack-for-aws-release-2026-03-0/); [dev.to guide](https://dev.to/peytongreen_dev/localstack-now-requires-an-account-heres-how-to-test-aws-in-python-without-one-in-2026-2153) (secondary source, not verified against LocalStack)
- **Free options:** There is a free plan for hobbyists and individual developers, linked to non-commercial use, and a Student Plan through the GitHub Student Developer Pack. — [LocalStack blog](https://blog.localstack.cloud/localstack-single-image-next-steps/)
- **Current plans** (from the pricing page):

  | Plan | Price | Services and limits |
  |---|---|---|
  | Trial | Free | |
  | Hobby | Free | 30+ services, "hobbyists & other non-commercial usage", "emulation similar to the legacy Community edition". Commercial development is not allowed. |
  | Base | $39/mo billed annually ($45 monthly) | 55+ services, basic IAM enforcement, local persistence |
  | Ultimate | $89/mo billed annually | 110+ services, advanced IAM policy testing |
  | Enterprise | Custom | |

  CI credits no longer separate the plans. — [LocalStack pricing](https://www.localstack.cloud/pricing)
- **Services by plan** (pricing page):
  - Lambda, CloudFormation, IAM, Secrets Manager and SSM: available on every plan, including Hobby.
  - Bedrock and Bedrock Runtime: Trial, Ultimate and Enterprise only. Not on Hobby or Base.
  - AgentCore and Amazon Connect: not listed. — [LocalStack pricing](https://www.localstack.cloud/pricing)
- **AgentCore emulation docs:**
  - **Plan:** AgentCore is included in Base and Ultimate. Persistence is not supported.
  - **Coverage:** 12 of 67 data-plane operations and 22 of 171 control-plane operations.
  - **Runtime:** create, get, list, delete and invoke. Runs Python/Node direct-code and container deployments in Docker, not Firecracker. Only V1 cold start is emulated.
  - **Gateway:** CRUD. MCP gateways support `tools/list` and `tools/call` over HTTP POST.
  - **GatewayTarget:** CRUD. Lambda targets work only with inline tool schemas. Most other target types are not implemented.
  - **Memory:** partial.
  - **Not enforced:** gateway inbound auth; many authorizer, network and outbound credential settings.
  - **Doc inconsistencies:** the coverage table marks `UpdateAgentRuntime`, `StopRuntimeSession` and `CreateAgentRuntimeEndpoint` as not implemented, but the examples use them.
  - **CloudFormation:** resource providers exist "only for a subset of AgentCore resources". The docs recommend the control-plane APIs or Terraform instead. — [LocalStack docs: Bedrock AgentCore](https://docs.localstack.cloud/aws/services/bedrock-agentcore/)
- **re:Invent 2026 announcement** (30 Nov / 1 Dec 2026):
  - Local Bedrock inference through Ollama, Apple on-device models, OpenAI/OpenRouter (bring your own key), or a mock mode.
  - Local testing of AgentCore agents, and an "App Inspector" that flags missing IAM permissions.
  - Available from v2026.11.0. — [StorageNewsletter](https://www.storagenewsletter.com/2026/12/01/aws-reinvent-2026-localstack-expands-localstack-for-aws/); [remio.ai analysis](https://www.remio.ai/post/localstack-agentcore-testing-moves-local)
- **Amazon Connect:** I found no source showing that LocalStack emulates Amazon Connect or Amazon Q in Connect / Connect AI agents. The pricing service table does not list Connect. — [LocalStack pricing](https://www.localstack.cloud/pricing); [LocalStack coverage page](https://docs.localstack.cloud/references/coverage) (not fully read)

### Inferences
- A hackathon team building for a company (NTT Data / Investec) is probably commercial use, so Hobby's terms may not strictly apply. A Base trial or licence, or OSS alternatives, would be safer.
- LocalStack's AgentCore Lambda-target path (inline schema, `tools/call`) is close to what the team needs. However, it needs Base ($39–45 per developer per month), and its auth model and CFN coverage differ from real AWS. For a hackathon it adds little beyond a local MCP wrapper (see below).
- The `AWS::BedrockAgentCore::*` CloudFormation types are only partly supported in LocalStack. Deploying the AgentCore template to real AWS is the only reliable validation.

### Gaps
- The exact list of AgentCore CloudFormation resource types that LocalStack supports was not enumerated in the docs I read.
- Student Plan terms and its included services were not described on the pricing page.
- There is a conflict on Bedrock tiers. The pricing page shows Bedrock as not on Base, while the AgentCore docs show AgentCore on Base. Mock or Ollama Bedrock inference may therefore need Ultimate.

## Alternatives: moto, SAM CLI, Lambda RIE, MiniStack, Floci, and others

### Takeaway
moto (MIT, no account needed) covers Lambda, CloudFormation, IAM, Secrets Manager, SSM, Bedrock and a sliver of `bedrock-agentcore` and `connect`. That makes it the best free unit-test mock. MiniStack is an MIT drop-in alternative to LocalStack and does not need an auth token. It executes real Lambdas and CloudFormation and has Bedrock/AgentCore stubs. SAM CLI remains the standard way to run Lambdas locally, with one important gap: it cannot pass ClientContext, which AgentCore Gateway uses to send the tool name. No tool emulates Amazon Connect contact flows or Q in Connect.

### Cited Findings
- **moto** "Implemented Services" lists `connect`, `bedrock`, `bedrock-agent`, `bedrock-agentcore`, `lambda`, `cloudformation`, `iam`, `secretsmanager` and `ssm`. It does not list `qconnect`. — [moto services index](https://docs.getmoto.org/en/latest/docs/services/index.html)
- moto's `bedrock-agentcore` implements only the Memory event operations (`create_event`, `delete_event`, `get_event`, `list_events`). It lists no Gateway or GatewayTarget operations, and the runtime invoke operations are not implemented. — [moto bedrock-agentcore](https://docs.getmoto.org/en/latest/docs/services/bedrock-agentcore.html)
- moto's `connect` implements 10 operations: instance CRUD and list, analytics data-set association, and tagging. It has no contact flows, phone numbers or AI agents. — [moto connect](https://docs.getmoto.org/en/latest/docs/services/connect.html)
- Third-party guides describe moto as "MIT-licensed, pure Python, no external service, no auth token, no account required". — [dev.to](https://dev.to/peytongreen_dev/localstack-killed-its-free-tier-heres-how-to-test-aws-in-python-for-free-in-2026-12me) (secondary)
- **MiniStack** (v1.6.0 on PyPI, MIT, project at `ministackorg/ministack`):
  - Calls itself a "drop-in LocalStack replacement" on port 4566.
  - **Lambda:** runs Python and Node code for real in a warm worker pool. Container functions run through the Lambda RIE in Docker.
  - **CloudFormation:** supports stacks, change sets and drift. SAM transforms need the `:full` image.
  - **IAM, Secrets Manager and SSM Parameter Store:** supported.
  - **Bedrock Runtime:** deterministic mock, or real completions through `MINISTACK_BEDROCK_PROXY_URL` pointed at Ollama, llama.cpp or vLLM.
  - **Bedrock AgentCore:** Runtime and Memory control- and data-plane operations. `InvokeAgentRuntime` runs the container in Docker (full image) or else returns an echo.
  - **Connect:** not mentioned in the part of the page I read.
  - **Install:** `pip install ministack && ministack`, or `docker run -p 4566:4566 ministackorg/ministack`. — [PyPI ministack](https://pypi.org/project/ministack/)
  - Caution: early MiniStack releases were published under a different author and Docker namespace, and a GitHub fork (`ridi/ministack`) is archived. Use `ministackorg`. — [PyPI ministack 1.4.10](https://pypi.org/project/ministack/1.4.10/); [github ministackorg](https://github.com/ministackorg/ministack)
- **MiniStack's self-reported footprint:** about 270 MB image and about 30 MB idle RAM, compared with LocalStack's roughly 1 GB and 500 MB. These figures are not independently verified. — [PyPI ministack 1.4.10](https://pypi.org/project/ministack/1.4.10/)
- **Floci** ("always free" AWS emulator) stores AgentCore Runtime, Gateway and GatewayTarget records but does not forward gateway calls or invoke targets. Runtime invoke returns a configured JSON body (default `{"output":"yes"}`). — [Floci AgentCore docs (Greptile mirror)](https://www.greptile.com/grepository/floci-io/floci/docs/svc-bedrock-agentcore)
- **Other projects:** LocalEmu (a fork of the archived LocalStack Community code) and fakecloud are other community alternatives that appeared after the LocalStack change. — [dev.to LocalEmu](https://dev.to/tarekcheikh/meet-localemu-the-free-successor-to-localstack-1hna); [dev.to fakecloud](https://dev.to/vieiralucas/migrating-from-localstack-to-fakecloud-in-10-minutes-1ij0)
- **Testcontainers:** the LocalStack token change broke Testcontainers-LocalStack CI pipelines that did not pass a token. — [dev.to: LocalStack broke your Testcontainers pipeline](https://dev.to/peytongreen_dev/localstack-broke-your-testcontainers-pipeline-heres-every-fix-path-1mdk)
- **SAM CLI and ClientContext:** GitHub issue #1177 (open since 2019) says `sam local` gives no way to set ClientContext. SAM maintainers said this was blocked on the Runtime Interface Emulator. An RIE PR merged in April 2024 passes client context in the `X-Amz-Client-Context` header, but I found no confirmation that SAM CLI has adopted it. `sam remote invoke` does accept ClientContext. — [aws-sam-cli #1177](https://github.com/aws/aws-sam-cli/issues/1177); [RIE PR #110](https://github.com/aws/aws-lambda-runtime-interface-emulator/pull/110); [sam remote invoke](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-remote-invoke.html)
- **Why ClientContext matters:** AgentCore Gateway passes the tool name to a Lambda target in `context.client_context.custom['bedrockAgentCoreToolName']`, in the form `${target_name}___${tool_name}`. The event body carries only the tool arguments. — [AgentCore docs: Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)

### Inferences
- **The Lambda handler should be testable without ClientContext.** Write a small `dispatch(tool_name, args)` core and keep a thin `lambda_handler` that reads `context.client_context.custom` and strips the `___` prefix. Unit-test `dispatch` with pytest and a fake context object, for example `SimpleNamespace(client_context=SimpleNamespace(custom={...}))`. This avoids the SAM ClientContext gap entirely.
- **Suggested split:**
  - moto (in-process `@mock_aws`, or `moto_server` on a port) for Secrets Manager, SSM and IAM in unit tests.
  - SAM CLI (`sam local invoke -e event.json`) to smoke-test packaging and dependencies in the Lambda container.
  - `cfn-lint` for static template checks.
- **Optional full-stack check:** MiniStack is the zero-cost, no-token choice for a local CloudFormation deploy and Lambda execution. Treat its AgentCore and Bedrock support as stubs.
- No emulator covers Amazon Connect contact flows, phone numbers, Lex/voice or Q in Connect / Connect AI agents. These must run on real AWS.

### Gaps
- I did not fetch current docs for cfn-lint, aws-lambda-powertools test utilities, or the Testcontainers LocalStack module. Strengths are inferred from general knowledge only:
  - cfn-lint validates against the CloudFormation resource spec.
  - Powertools gives typed event models and tracer/logger utilities, plus a `LambdaContext` stub pattern for tests.
  - The Testcontainers module needs `LOCALSTACK_AUTH_TOKEN` after March 2026.
- Whether cfn-lint's 2026 spec includes all `AWS::BedrockAgentCore::*` and `AWS::Connect::*` types (including AI-agent-related ones) was not verified.
- The MiniStack page was truncated, so its Connect support and full CloudFormation resource list are unknown.
- The current SAM CLI version and any ClientContext support added in 2025–2026 are unconfirmed.

## Can AgentCore Gateway be replaced locally by an open-source MCP server?

### Takeaway
Yes, for functional testing. AgentCore Gateway in front of a Lambda target exposes standard MCP `tools/list` and `tools/call`. The tool definition is a JSON-Schema-like `inputSchema`, and the Lambda receives only the arguments plus the tool name in ClientContext. A FastMCP or MCP Python SDK server that imports the same handler and exposes the same tool names and schemas can be exercised with MCP Inspector or a local LLM before deploying. What a local wrapper does not reproduce:
- Gateway auth (inbound Cognito/IAM JWT)
- target-name prefixing (`target___tool`)
- semantic tool search
- the Connect-to-AgentCore integration

### Cited Findings
- **Tool definition shape:** a Gateway Lambda tool definition has `name`, `description`, `inputSchema` (`type: object`, `properties`, `required`) and an optional `outputSchema`. The schema is given inline or in S3. — [AgentCore Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- **Lambda input and naming rules:**
  - The event is "a map of properties from the inputSchema to their values".
  - The context carries `bedrockAgentCoreToolName` and the gateway, target and message IDs.
  - Tool-name prefixes "will need to be manually stripped off" in the Lambda.
  - The Lambda must return valid JSON. — [AgentCore Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- **FastMCP minimal server:**
  ```python
  mcp = FastMCP("name")

  @mcp.tool
  def tool(...): ...

  mcp.run(transport="http", port=8000)
  ```
  Alternatively run `fastmcp run my_server.py:mcp --transport http --port 8000`. Clients connect at `http://localhost:8000/mcp`. — [FastMCP quickstart](https://gofastmcp.com/getting-started/quickstart)
- **MCP Inspector:**
  - Web UI: `npx @modelcontextprotocol/inspector`
  - Remote HTTP server: `npx @modelcontextprotocol/inspector --server-url http://localhost:8000/mcp --transport http`
  - CLI mode for CI: `--cli --method tools/call --tool-name ... --tool-arg k=v`
  - Requires Node.js 22.23.4+ / 24.22.1+ / 26.12.1+.
  - The current MCP protocol era is "2026-07-28". — [MCP Inspector docs](https://modelcontextprotocol.io/docs/tools/inspector)
- **AgentCore CLI scaffold:** the CLI has an `mcp-python-fastmcp` template, so AWS's own tooling uses FastMCP for MCP servers on AgentCore Runtime. — [AgentCore CLI get started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.md)
- **LocalStack Base/Ultimate alternative:** LocalStack's emulated gateway supports MCP `tools/list` and `tools/call` against Lambda targets with inline schemas. Inbound auth is not enforced. — [LocalStack AgentCore docs](https://docs.localstack.cloud/aws/services/bedrock-agentcore/)
- **Local agent runtime:** `agentcore dev` runs an agent Runtime locally with hot reload. `--mode browser` opens an Agent Inspector UI. MCP servers default to port 8000. Model API keys go in `agentcore/.env.local`. — [AgentCore CLI get started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.md); [AgentCore CLI runtime docs](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-cli.html)
- **Model choice for local agents:** the AgentCore CLI wizard supports Bedrock, Anthropic, OpenAI, Gemini, LiteLLM and OpenAI-compatible endpoints. An OpenAI-compatible endpoint such as Ollama's lets a local agent run without Bedrock. — [AgentCore CLI get started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.md)
- **Memory:** AgentCore Memory is unavailable in local dev because it needs deployed infrastructure. — [AgentCore starter toolkit quickstart](https://aws.github.io/bedrock-agentcore-starter-toolkit/user-guide/dev/quickstart.html)

### Inferences
- **Wrapper pattern:**
  1. Keep `tools.json`, the exact Gateway tool schemas, in the repo.
  2. Write `mcp_local.py`, which registers one FastMCP tool per schema entry. Each tool builds a fake context with `custom={'bedrockAgentCoreToolName': f'local___{name}'}` and calls `lambda_handler(args, ctx)`.
  3. Run `python mcp_local.py` and test it with `npx @modelcontextprotocol/inspector --server-url http://localhost:8000/mcp --transport http`.
- **Using a local LLM:** Ollama itself is not an MCP client. Pair it with an MCP-capable agent framework, such as Strands or the `agentcore dev` template pointed at Ollama's OpenAI-compatible endpoint (`http://localhost:11434/v1`), and connect that agent to the local MCP URL.
- **Tool-name caveat:** tool names seen by the LLM in production are prefixed (`target___tool`). Prompts and Connect AI agent configuration should be checked against the real gateway.

### Gaps
- I did not verify whether the Connect AI agent (Q in Connect) to AgentCore Gateway integration can call a non-AWS MCP endpoint, for example through an ngrok tunnel. Assume it requires a real AgentCore Gateway.
- No source tested a specific local model with the tool schema. Tool-calling reliability of small Ollama models is unverified.

## Recommended hybrid workflow, smallest real-AWS footprint, and cost

### Takeaway
Do almost everything locally:
- pytest with moto and mocked HTTP
- SAM or MiniStack for Lambda and CloudFormation smoke tests
- a FastMCP wrapper and MCP Inspector for tools
- `agentcore dev` with Ollama or Bedrock for agent logic

Only Amazon Connect (instance, phone number, contact flow, AI agent) and the AgentCore Gateway with its Lambda target, plus Bedrock model calls, need a real AWS account. At hackathon volumes those cost a few dollars, but there are region caveats for eu-west-2.

### Cited Findings
- **AgentCore pricing:**
  - **Gateway:** $0.005 per 1,000 API invocations (ListTools, InvokeTool, Ping), $0.025 per 1,000 Search calls, $0.02 per 100 tools indexed per month.
  - **Runtime:** consumption billing per second. ARM is $0.1276 per vCPU-hour and $0.0169 per GB-hour. I/O wait and idle time are free.
  - **Identity:** free through Runtime or Gateway.
  - **Free tier:** no AgentCore-specific free tier for Runtime or Gateway, but new AWS customers get up to $200 in Free Tier credits. — [AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/); [techloy](https://www.techloy.com/amazon-bedrock-agentcore-pricing-what-the-components-cost-to-run/)
- **Amazon Connect pricing:**
  - The current pricing page lists $0.038 per voice minute plus standard telephony.
  - It says "No minimums" and has no tokens or seat licences.
  - A customer quote says "all of the AI capability is included in that platform cost".
  - The older Customer Basic plan bills AI features separately. One third-party source cites $0.018/min on Basic and $0.008/voice minute for Q in Connect agent assistance.
  - Agents that call AgentCore Gateway or Knowledge Bases incur those services' charges separately. — [Amazon Connect pricing](https://aws.amazon.com/connect/pricing); [CloudTalk guide (Nov 2026)](https://www.cloudtalk.io/blog/amazon-connect-pricing/)
- **Connect free tier:** I found conflicting reports. One older review cites a 12-month free tier of 90 minutes per month. A 2026 guide cites 1,000 Customer Profiles and 500 chat messages per month. I could not verify either against the live AWS page. — [CloudTalk](https://www.cloudtalk.io/blog/amazon-connect-pricing/); [Capterra](https://www.capterra.com/p/234575/Amazon-Connect/pricing/)
- **eu-west-2 region availability:**
  - The AgentCore Gateway data-plane endpoint is listed for eu-west-2 (`{gatewayId}.gateway.bedrock-agentcore.eu-west-2.amazonaws.com`).
  - The same AWS General Reference page lists AgentCore control-plane and Runtime data-plane endpoints only in us-east-1/2, us-west-2, ap-southeast-1/2, ap-south-1, ap-northeast-1, eu-west-1 and eu-central-1. eu-west-2 is not among them.
  - The two tables disagree, so the page may be stale. Verify in the console before choosing London. — [AgentCore endpoints and quotas](https://docs.aws.amazon.com/general/latest/gr/bedrock_agentcore.html)
- **Deployment:** `agentcore deploy` uses AWS CDK (and so CloudFormation) to provision resources. The first deploy bootstraps CDK and takes a few minutes. Clean up with `agentcore remove all --yes && agentcore deploy --yes`. — [AgentCore CLI get started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.md)

### Inferences
- **Locally (free):**
  1. pytest, moto (`@mock_aws`) and `responses` or `respx` for HTTP mocking. Cover Secrets Manager/SSM reads, IAM-free logic and tool dispatch.
  2. `cfn-lint` on templates.
  3. `sam build && sam local invoke` for the packaging smoke test.
  4. A FastMCP wrapper with MCP Inspector for tool contract tests.
  5. `agentcore dev` (or Strands) against Ollama or Bedrock for agent behaviour.
  6. Optionally MiniStack for a token-free `aws cloudformation deploy --endpoint-url http://localhost:4566` rehearsal.
- **Real AWS (minimum footprint):**
  - One Connect instance with one claimed phone number (a UK DID if available in the chosen region) and one contact flow with the Connect AI agent.
  - One AgentCore Gateway with one Lambda GatewayTarget, plus the Lambda, a Secrets Manager secret or SSM parameters, and IAM roles, deployed with CloudFormation or SAM.
  - Bedrock model access for the Connect AI agent.
- **Rough cost:** at a few hundred test calls, Gateway costs are cents. Connect voice is about $0.038/min plus telephony and phone-number rental, which I did not find for the UK. Secrets Manager is about $0.40 per secret per month (general knowledge, not verified here). The whole real-AWS footprint likely stays under about $20 for a hackathon, and new accounts' $200 credits cover it. Tear down Connect phone numbers afterwards, since numbers are billed while claimed.
- **If eu-west-2 lacks AgentCore control plane or Connect AI agents,** the fallback is eu-west-1 (Ireland) or eu-central-1. A Connect instance and Gateway generally need to be in the same region for native integration (unverified).

### Gaps
- UK (eu-west-2) Connect phone-number rental and inbound telephony rates were not found on the pages I fetched.
- Availability of Connect AI agents / Q in Connect in eu-west-2 was not verified in this research. This is likely covered by another researcher.
- Bedrock model pricing for the Connect AI agent's LLM was not researched here.

## Setup commands and time-to-first-run on macOS

### Takeaway
On a Mac with Homebrew, Docker Desktop (or Colima, Podman or Finch), Python 3.10+ and Node 22+, the local toolchain takes roughly 15–30 minutes to install. Each tool runs its first local test in minutes. This estimate is an inference, not a benchmark.

### Cited Findings
- **AgentCore CLI:**
  - Install: `npm install -g @aws/agentcore`. Requires Node.js 20.12+, Python 3.10+ and `uv`.
  - Scaffold: `agentcore create --name MyProject --template agent-python-strands`, which installs CDK and Python dependencies.
  - Run: `agentcore dev --mode browser`.
  - A container engine is only needed for container templates.
  - A pip-installed `bedrock-agentcore-starter-toolkit` can shadow the npm `agentcore` command; uninstall it. — [AgentCore CLI get started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.md)
- **LocalStack:** create an account and token, then `localstack auth set-token <token>` (or `LOCALSTACK_AUTH_TOKEN`), then start. — [LocalStack blog](https://blog.localstack.cloud/localstack-single-image-next-steps/); [LocalStack auth token docs](https://docs.localstack.cloud/getting-started/api-key/)
- **MiniStack:** `pip install ministack && ministack` (port 4566), or `docker run -p 4566:4566 ministackorg/ministack`. — [PyPI ministack](https://pypi.org/project/ministack/)
- **FastMCP and MCP Inspector:** `fastmcp run my_server.py:mcp --transport http --port 8000`, then `npx @modelcontextprotocol/inspector --server-url http://localhost:8000/mcp --transport http`. — [FastMCP quickstart](https://gofastmcp.com/getting-started/quickstart); [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector)

### Inferences
- **Suggested macOS sequence** (standard package names; versions not verified here):
  ```bash
  brew install python@3.12 node uv awscli aws-sam-cli
  brew install --cask docker   # or: brew install colima && colima start
  uv tool install cfn-lint
  uv add --dev pytest "moto[all]" responses aws-lambda-powertools fastmcp
  npm install -g @aws/agentcore
  brew install ollama && ollama pull <tool-capable model>
  ```
- **Expected first-run times (estimates):**
  - moto and pytest: under 5 minutes.
  - FastMCP and Inspector: about 5 minutes.
  - `sam local invoke`: 5–10 minutes, mostly the Lambda image pull.
  - `agentcore create` and `dev`: about 10 minutes.
  - First `agentcore deploy` to real AWS: several minutes for the CDK bootstrap.
  - Connect instance creation and phone-number claim: roughly 15–30 minutes in the console, plus any account limits or quota requests.

### Gaps
- I did not verify current Homebrew formula names or versions for `aws-sam-cli` and `cfn-lint`, or SAM CLI's 2026 macOS install method (pkg installer vs brew).
- No measured time-to-first-run benchmarks were found. The figures above are estimates.
