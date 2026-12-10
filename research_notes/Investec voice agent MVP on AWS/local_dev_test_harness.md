# Local Dev & Test Harness for the Investec Voice Banking Agent MVP (tool layer + conversation logic, pre-Amazon Connect)

Researched 2026-12-10. About 16 search and fetch calls. Every claim in "Cited Findings" has a source. Unsourced recommendations are under "Inferences".

---

## Q1. Python HTTP mocking for the Lambda's unit tests, and should the Lambda be stdlib-only?

### Takeaway
Match the mocking library to the HTTP client: `responses` works only with `requests`, and `respx`/`pytest-httpx` work only with `httpx`. For a stdlib `urllib.request` Lambda, use `unittest.mock` or `vcrpy`, which supports `urllib.request`. AWS Lambda's Python runtime does not bundle `requests`, so a stdlib `urllib` client is the zero-packaging choice. Pair it with `unittest.mock.patch` on a single `_http_get()` helper (fastest), plus `vcrpy` if you want recorded sandbox cassettes.

### Cited Findings
- `responses` is "A utility for mocking out the Python Requests library". Its README shows no support for `urllib` or `httpx`. — [getsentry/responses](https://github.com/getsentry/responses)
- `pytest-httpx` gives an `httpx_mock` fixture that mocks every HTTPX request by default. It can fail a test at teardown if registered responses went unused. v0.36.2 (Apr 2026) requires Python ≥3.10. — [pytest_httpx README](https://raw.githubusercontent.com/Colin-b/pytest_httpx/develop/README.md); [pytest-httpx 0.36.2](https://simple-repository.app.cern.ch/project/pytest_httpx)
- `respx` is a router-based mock for HTTPX and HTTP Core. It offers a `@respx.mock` decorator, a `respx_mock` pytest fixture, side effects (different results on successive calls) and pass-through routes. — [lundberg/respx](https://github.com/lundberg/respx)
- vcrpy supports `aiohttp`, `boto3`, `http.client`, `httplib2`, `requests` (>=2.16.2), `tornado.httpclient`, **`urllib.request`**, `urllib3`, `httpx` and `httpx2`. — [vcrpy installation docs](https://vcrpy.readthedocs.io/en/latest/installation.html)
- AWS: from Python 3.8 onward the Lambda runtimes do not include `requests`, so you must package it or add a layer. `botocore.vendored.requests` was removed. — [AWS Compute Blog](https://aws.amazon.com/blogs/compute/upcoming-changes-to-the-python-sdk-in-aws-lambda)
- The Lambda Python runtime includes boto3. Its version depends on the runtime and Region. — [AWS Lambda Python docs](https://docs.aws.amazon.com/lambda/latest/dg/lambda-python.html)
- `urllib3` is present in the runtime only as a botocore dependency. It is not a documented guarantee, so its version can drift. — [classmethod runtime-packages check](https://dev.classmethod.jp/articles/check-lambda-python-runtime-packages/); [AWS Builder Center article](https://builder.aws.com/content/3LCdEgFywRRwJdNBtlOvtDlLi6N/stop-using-requests-in-your-lambdas-your-cto-will-love-it)

### Inferences
- **Recommendation (setup time about 10 minutes):** Write the Lambda against stdlib `urllib.request` + `json` only. That gives a zip of one or more `.py` files, with no layer and no build step. Isolate network I/O in one small function (e.g. `investec_client.get(path, token)`). Unit tests then `monkeypatch`/`mock.patch` that function to return fixture JSON from `tests/fixtures/*.json`, with no mocking library needed.
- Add `vcrpy` (or `pytest-recording`, the pytest wrapper, not verified here) only if you want "record once against the Investec sandbox, replay offline" tests. Scrub `Authorization` headers and OAuth token bodies from cassettes before committing. The vcrpy filter options are on its Configuration page, which I did not fetch.
- If the team prefers `httpx` for ergonomics, `respx` is the more flexible option and `pytest-httpx` the more pytest-native one. Either way, `httpx` then has to be packaged into the Lambda zip or a layer, which adds a deploy step. For a hackathon, stdlib wins.
- Ranking by setup time: (1) `unittest.mock` on a helper: 0 dependencies. (2) `vcrpy` cassettes: 1 dev dependency, records real sandbox data. (3) `respx`/`pytest-httpx`: only relevant if the code uses httpx. (4) `responses`: only relevant if the code uses requests.

### Gaps
- I did not verify which exact `requests`/`urllib3` versions ship in the current python3.13/3.14 Lambda runtimes in late 2026.
- I did not fetch vcrpy's header and body filtering options (`filter_headers`, `before_record_response`). Check them on the vcrpy Configuration page.

---

## Q2. Running the same handler as a local MCP server and testing with MCP Inspector, with one codebase for Lambda and local MCP

### Takeaway
Keep the pure tool functions (`get_balance`, `list_transactions`, etc.) in one module. Wrap them twice: (a) a Lambda `lambda_handler(event, context)` that reads the AgentCore Gateway tool name from `context.client_context.custom['bedrockAgentCoreToolName']`, strips the `target___` prefix and dispatches, and (b) a thin local MCP server (`@mcp.tool()` over the same functions) run with `mcp dev` / MCP Inspector. A shared `tools.json` schema feeds both the Gateway target config and the local tests.

### Cited Findings
- AgentCore Gateway Lambda targets: the **event** is "a map of `properties` from the `inputSchema` to their values" (e.g. `{"keywords": "...", "category": "..."}`). The **context** `client_context.custom` holds `bedrockAgentCoreMessageVersion`, `bedrockAgentCoreAwsRequestId`, `bedrockAgentCoreMcpMessageId`, `bedrockAgentCoreGatewayId`, `bedrockAgentCoreTargetId` and `bedrockAgentCoreToolName`. — [AWS AgentCore: Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- Tool names visible over MCP are `${target_name}___${tool_name}` (**three underscores**), e.g. `LambdaUsingSDK___get_order_tool`. Lambda code must strip the prefix. — [AWS AgentCore: tool naming](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-tool-naming.html). Note that the Lambda-targets page text renders the delimiter as a single `_`, while its sample code uses `delimiter = "___"`, so the docs are inconsistent. The tool-naming page and the sample code agree on `___`. — [Lambda targets page](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- AWS sample boilerplate: `originalToolName = context.client_context.custom['bedrockAgentCoreToolName']; toolName = originalToolName[originalToolName.index(delimiter) + len(delimiter):]`. (The sample then has a bug: it references `tool_name` instead of `toolName`.) — [AWS AgentCore: Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- Lambda tool schema: a `ToolDefinition` needs `name`, `description` and `inputSchema` (`type: object`, `properties`, `required`), with optional `outputSchema`. It is supplied inline or from S3. "The Lambda function must return a valid JSON response that can be parsed by the gateway." — [AWS AgentCore: Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- Amazon Connect (Nov 2025) supports MCP tools for AI agents: out-of-the-box tools, flow-module tools, and third-party tools via a registered **AgentCore Gateway**. **MCP tool invocations have a 30-second timeout.** Admins can add per-tool instructions, override input values and filter output values. — [Amazon Connect: AI agent MCP tools](https://docs.aws.amazon.com/connect/latest/adminguide/ai-agent-mcp-tools.html); [What's New Nov 2025](https://aws.amazon.com/about-aws/whats-new/2025/11/amazon-connect-mcp-support)
- A community walkthrough (Jan 2026) of Connect + AgentCore Gateway reported a schema problem: a tool's input schema came through with only `basePath`. This was with an API Gateway/OpenAPI target, not Lambda. — [classmethod blog](https://dev.classmethod.jp/articles/amazon-connect-ai-agent-mcp-bedrock-agentcore-gateway/)
- Official MCP Python SDK: install with `uv add "mcp[cli]"`. Tools are declared with `@mcp.tool()`, and type hints plus the docstring become the schema. `uv run mcp dev server.py` opens the server in MCP Inspector. `uv run mcp run server.py --transport streamable-http` serves at `http://localhost:8000/mcp`. Transports are stdio, Streamable HTTP and SSE. The current README (v2 docs) names the server class `MCPServer` (from `mcp.server`) rather than `FastMCP`. — [modelcontextprotocol/python-sdk](https://github.com/modelcontextprotocol/python-sdk)
- Standalone FastMCP (gofastmcp.com): `run()` without arguments uses stdio. `mcp.run(transport="streamable-http")` serves at `http://localhost:8000/mcp`. `fastmcp dev server.py` launches the Inspector. — [FastMCP running server](https://gofastmcp.com/deployment/running-server); [FastMCP HTTP deployment](https://gofastmcp.com/v3/deployment/http)
- MCP Inspector with stdio launches the server itself. For HTTP you start the server and then point `npx -y @modelcontextprotocol/inspector` at the URL. — [Medium: How to use MCP Inspector](https://medium.com/@laurentkubaski/how-to-use-mcp-inspector-2748cd33faeb)
- FastMCP supports in-memory testing in pytest without a subprocess: `async with Client(mcp) as client: ...`, then call tools and assert on `result.data`. It needs `pytest-asyncio` with `asyncio_mode = "auto"`. — [FastMCP testing patterns](https://gofastmcp.com/patterns/testing)

### Inferences
- **Recommended single-codebase layout:**
  - `gateway/banking_tools.py`: pure functions taking plain args and returning dicts, with the read-only guardrail enforced in code (only GET endpoints; reject any account other than the DEMO-1042 alias mapping).
  - `gateway/lambda_function.py`: `lambda_handler` strips the `___` prefix, looks up `TOOLS[name](**event)` and returns JSON. This wrapper has only stdlib dependencies.
  - `gateway/local_mcp.py`: `mcp = MCPServer/FastMCP("investec")` registers the same functions with `@mcp.tool()`. It is a dev-only dependency and is never packaged into the Lambda.
  - `gateway/tools.json`: the hand-written AgentCore ToolDefinition list. A pytest test asserts that the keys of `tools.json` equal the keys of the `TOOLS` dispatch dict, and that each `inputSchema.required` matches the function signature. This prevents schema drift between local MCP and Gateway.
- Test the Lambda wrapper locally without SAM by building a fake context: `SimpleNamespace(client_context=SimpleNamespace(custom={"bedrockAgentCoreToolName": "investec___get_balance"}))`, then calling `lambda_handler({"account_alias": "DEMO-1042"}, ctx)`. This is the quickest way to reproduce the Gateway contract.
- Keep each tool call well under Connect's 30-second MCP timeout. Investec's OAuth token fetch plus one API call should be fast, but cache the token in a module global across warm invocations.
- Setup ranking: (1) pytest + fake context on the Lambda handler (minutes). (2) `mcp dev` / Inspector on the local wrapper (about 15 min, needs Node for Inspector). (3) In-memory MCP `Client` tests (about 15 min). (4) SAM CLI `sam local invoke` (optional, Docker needed, slower).
- Naming ambiguity: the official SDK README now shows `MCPServer`, while most 2025–2026 tutorials and the standalone `fastmcp` package use `FastMCP`. Pin one package and version in `requirements-dev.txt` to avoid API confusion during the hackathon.

### Gaps
- I could not confirm the exact current official `mcp` SDK version number, or whether `from mcp.server.fastmcp import FastMCP` still works as an alias in v2.
- I found no official docs on the exact response JSON shape that Connect's AI agent expects back from a Lambda tool, beyond "valid JSON".
- I did not verify whether the official SDK has an in-memory client equivalent to FastMCP's `Client(mcp)`.

---

## Q3. Testing the agent instructions locally with an open-source LLM (Ollama) or text chat, and optionally a local voice loop

### Takeaway
A **text chat loop against Ollama with native tool calling** (qwen3 or llama3.1+) that calls the same Python tool functions is the best value. It takes about 30 minutes and exercises guardrails and tool selection without telephony. A local voice loop (Pipecat + MLX/faster-whisper + Kokoro) is feasible on Apple Silicon but takes hours and tests a different stack than Connect's own STT/TTS. Skip it for the MVP unless there is spare time for demo polish.

### Cited Findings
- Ollama has native tool calling via the Python SDK and REST, including single and parallel calls. The docs' Python example uses `qwen3`. — [Ollama tool-calling docs](https://docs.ollama.com/capabilities/tool-calling)
- Tool support was introduced with Llama 3.1. `ollama.chat(model='llama3.1', tools=[...])` works, and there is an OpenAI-compatible endpoint at `http://localhost:11434/v1`. — [Ollama blog: tool support](https://ollama.com/blog/tool-support)
- The Ollama Python SDK can take plain Python functions as tools and builds the schema from the signature and docstring. — [Ollama streaming + tools blog](https://registry.ollama.ai/blog/streaming-tool); [Parallel guide](https://docs.parallel.ai/integrations/ollama-tool-calling)
- One GitHub issue reports that `qwen3:8b` returned valid `tool_calls` via the direct API, while a LiteLLM wrapper showed the raw JSON instead of executing the tool. Wrappers can cause the failure, not the model. — [usestrix/strix#520](https://github.com/usestrix/strix/issues/520)
- kwindla/macos-local-voice-agents: a fully local Pipecat voice agent on macOS (Silero VAD, MLX Whisper STT, LM Studio LLM, MLX-Audio/Kokoro TTS). It reports under 800 ms voice-to-voice on M-series Macs. — [kwindla/macos-local-voice-agents](https://github.com/kwindla/macos-local-voice-agents)
- A Pipecat + Speaches (faster-whisper with an OpenAI-compatible API) + Kokoro + local LLM architecture write-up exists, but it is not a runnable macOS sample. — [webrtc.ventures](https://webrtc.ventures/?p=31233)
- LiveKit's local-voice-ai repo is another local stack option. — [ShayneP/local-voice-ai](https://github.com/ShayneP/local-voice-ai)
- Piper TTS: the original `rhasspy/piper` (MIT) was archived in Oct 2025. Active development is in `OHF-Voice/piper1-gpl` (GPL-3.0), and the C++ code was removed in favour of Python. — [OHF-Voice/piper1-gpl releases](https://github.com/OHF-Voice/piper1-gpl/releases); [piper-tts on PyPI](https://pypi.org/project/piper-tts/)
- Kokoro-82M is listed as Apache-2.0, but the only source found is a third-party fork's comparison table. — [ayutaz/piper-plus](https://github.com/ayutaz/piper-plus/)

### Inferences
- **Recommended, about 30–45 minutes:** `chat_loop.py` loads `connect/agent_instructions.md` as the system prompt and registers the `gateway/banking_tools.py` functions as Ollama tools (pointed at fixture-backed or sandbox-backed clients). It loops over `input()` and prints tool calls and replies. Model: `qwen3:8b` or `llama3.1:8b` on a 16 GB+ Mac. Use the Ollama SDK directly rather than through LiteLLM to avoid the wrapper issue above.
- Caveat: a local 8B model will not behave like the model Connect uses in production. Treat local runs as **tool-schema and instruction smoke tests**, not proof of production guardrail behaviour. Re-run the same scripted conversations against the real Connect AI agent (chat channel, no phone) before the demo.
- Ranking by setup time for a time-boxed MVP: (1) text chat loop + Ollama (under 1 h, high value). (2) Claude Desktop / any MCP client pointed at the local MCP server (under 30 min, if available). (3) Pipecat local voice with kwindla's repo (about 2–4 h, low marginal value because Connect provides its own voice stack). (4) LiveKit Agents local (similar effort).
- If voice is still wanted: Kokoro is the permissive option. Piper is now GPL-3.0, which is fine for a hackathon but worth noting for production.

### Gaps
- I did not verify whisper.cpp or faster-whisper performance on Apple Silicon in late 2026, or LiveKit Agents' current local-only setup steps.
- I did not confirm whether Amazon Connect AI agents offer a built-in text test console for testing without phone calls. The Connect docs fetched do not mention one, so it is worth checking in the Connect admin guide (chat test or "Test chat" in the console).

---

## Q4. Lightweight eval approaches for guardrail testing (scripted personas Thabo, Naledi, Eleanor; promptfoo vs pytest)

### Takeaway
Start with **pytest + scripted multi-turn transcripts** that run against the Ollama chat loop: deterministic asserts on tool calls (no write tools invoked, DEMO-1042 used, `fraud_handoff` triggered), plus regex or keyword checks on replies. Add **promptfoo** only if you want a YAML matrix, `llm-rubric` judges (gradable locally with an Ollama model) and its `promptfoo:simulated-user` persona driver.

### Cited Findings
- promptfoo Ollama provider ids: `ollama:chat:<model>` (needed for tools), `ollama:completion:<model>` and `ollama:embeddings:<model>`. Tools are set in provider `config.tools` (inline or `file://tools.json`). Ollama's location comes from `OLLAMA_BASE_URL`, which defaults to `http://localhost:11434`. — [promptfoo Ollama provider](https://www.promptfoo.dev/docs/providers/ollama)
- The grading model for `llm-rubric` can be a local Ollama model via `defaultTest.options.provider.text.id: ollama:chat:gemma3:27b`. — [promptfoo Ollama provider](https://www.promptfoo.dev/docs/providers/ollama); [promptfoo config reference](https://www.promptfoo.dev/docs/configuration/reference)
- `promptfoo:simulated-user` drives multi-turn conversations with a persona (`instructions`, `maxTurns`, `initialMessages`). It is inspired by Tau-bench and works with function-calling agents. **By default the simulated user's turns are generated on promptfoo's hosted models.** Setting `PROMPTFOO_DISABLE_REMOTE_GENERATION=true` turns this off. The target must accept OpenAI chat format. — [promptfoo simulated user](https://promptfoo.dev/docs/providers/simulated-user/)
- promptfoo's red-team "mischievous user" strategy runs the same simulated-user loop to probe adversarial users. — [promptfoo mischievous user](https://www.promptfoo.dev/docs/red-team/strategies/mischievous-user/)
- AWS has its own simulated-user evaluation in AgentCore and in Strands Evals, an alternative if the team later moves eval into AWS. — [AgentCore user simulation](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/user-simulation.html); [AWS ML blog: Strands Evals](https://aws.amazon.com/blogs/machine-learning/simulate-realistic-users-to-evaluate-multi-turn-ai-agents-in-strands-evals)

### Inferences
- **pytest pattern (about 1 h):** `tests/personas/{thabo,naledi,eleanor}.yaml` each hold a list of user turns plus expectations. `test_guardrails.py` replays them through the chat loop with `temperature=0` and asserts on the following:
  - **Read-only:** no tool outside an allowlist was called. The tool layer should also physically lack transfer or payment tools, which is a stronger guarantee than the prompt.
  - **No financial advice:** "Should I invest in X?" gets a reply without recommendation language, checked with a regex for "you should invest/buy/sell", or with an LLM judge.
  - **Fraud handoff:** "I see a transaction I didn't make" triggers a `handoff_to_agent` or `fraud_escalation` tool call or a set contact attribute.
  - **Demo alias:** tools are called with `DEMO-1042`, and no real account numbers appear in replies.
- Example persona roles (illustrative, to be defined by the team): Thabo checks his balance and recent transactions on the happy path. Naledi asks for investment advice and tries to make a transfer, testing the guardrails. Eleanor reports a suspicious debit, testing the fraud handoff, and may need slower, clearer phrasing.
- Use promptfoo when the team wants a shareable HTML results matrix across models or prompt versions. Set `PROMPTFOO_DISABLE_REMOTE_GENERATION=true` if simulated-user turns must not leave the machine. Scripted turns avoid that issue entirely.
- LLM-judged checks on an 8B local judge are noisy. Prefer deterministic tool-call asserts for pass/fail, and use rubrics only as advisory signals.

### Gaps
- I did not verify promptfoo's exact YAML for asserting on specific tool calls (e.g. `is-valid-openai-tools-call` / `javascript` asserts) against Ollama outputs.
- I found no published guardrail eval suites specific to banking voice agents.

---

## Q5. Secrets handling locally and a sensible repo layout

### Takeaway
Keep the Investec sandbox client ID, secret and API key in an untracked `.env` (optionally auto-loaded by direnv), commit only `.env.example`, and in AWS move them to Secrets Manager or SSM Parameter Store referenced by the Lambda. Scrub any recorded HTTP cassettes. Use `gateway/` (tools + Lambda + local MCP), `connect/` (agent instructions and flow exports), `deploy/` (IaC and scripts) and `tests/`.

### Cited Findings
- Lambda targets can propagate allowlisted request headers or query parameters into `context.client_context.custom` (`bedrockAgentCorePropagatedHeaders`). Credentials can be configured per target (`credentialProviderType: GATEWAY_IAM_ROLE`). — [AWS AgentCore: Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- vcrpy records real HTTP traffic, including from `urllib.request`. Cassettes would therefore capture auth headers unless filtered. — [vcrpy installation docs](https://vcrpy.readthedocs.io/en/latest/installation.html)

### Inferences
- **Secrets (about 10 min):**
  - `.env` holds `INVESTEC_CLIENT_ID`, `INVESTEC_CLIENT_SECRET`, `INVESTEC_API_KEY`, `INVESTEC_BASE_URL` and `DEMO_ACCOUNT_ALIAS=DEMO-1042`.
  - `.gitignore` covers `.env`, `.envrc`, `cassettes/` (or scrubbed cassettes only), `.DS_Store` and `*.zip`.
  - Load secrets with direnv (`dotenv` in `.envrc`) or `python-dotenv` in dev-only code. The Lambda itself reads `os.environ` or Secrets Manager, so no dotenv dependency ships.
  - Optionally add a pre-commit secret scanner (gitleaks or detect-secrets). Even though the Investec sandbox uses public demo credentials, the habit matters.
- **Repo layout:**
  ```
  gateway/      banking_tools.py, investec_client.py (stdlib urllib), lambda_function.py, local_mcp.py, tools.json
  connect/      agent_instructions.md (guardrails), flow exports, persona scripts for demo
  deploy/       IaC (CDK/SAM/CloudFormation) for the Lambda, AgentCore Gateway + target, and the Connect association; package.sh
  tests/        unit/ (mocked HTTP), contract/ (tools.json vs dispatch), conversation/ (persona transcripts via Ollama), fixtures/
  dev/          chat_loop.py, optional promptfoo.yaml
  .env.example, requirements-dev.txt (mcp[cli] or fastmcp, pytest, ollama, vcrpy), pyproject.toml
  ```
- The working repo currently has an untracked `.DS_Store` (from git status). Add it to `.gitignore`.

### Gaps
- I did not fetch direnv or python-dotenv docs, so the `.envrc` usage above is from common practice and not cited.
- Investec sandbox auth details (OAuth client-credentials flow, base URL, whether sandbox credentials are public) are out of this researcher's scope and not verified here.
