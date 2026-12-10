# Amazon Connect voice AI agent -> AgentCore Gateway (MCP) -> Python Lambda -> external banking API (as of Dec 2026)

Research date: 2026-12-10. All sources are AWS primary docs unless noted. "Connect Customer" is the current AWS doc name for Amazon Connect, and "agent assist" / "Connect AI agents" is the former Amazon Q in Connect (the API and CFN namespace is still `wisdom` / `qconnect`).

## 1. How Connect AI agents (agentic self-service, voice) use MCP tools from AgentCore Gateway: exact setup steps

### Takeaway
Connect calls the gateway as an MCP client. It authenticates with a **JWT that Connect itself issues**, so the gateway's inbound authorizer must be `CUSTOM_JWT`, with the discovery URL set to the **Connect instance's own OIDC endpoint** and the allowed audience set to the Connect "Integration identifier". Cognito is not needed for this path. The flow then runs: register the gateway as an "MCP server" integration in Connect, build an **Orchestration** AI agent (copied from `SelfServiceOrchestrator`), give it a security profile that allows the tools, set it as the default Self Service agent, create a Conversational AI (Lex) bot with the Connect AI agent intent, and add a **Get customer input** block that invokes that bot.

### Cited Findings
**What it is and when it launched**
- Connect MCP support was announced on 30 Nov 2025 (re:Invent 2025). It lets AI agents for self-service and for employee assistance use MCP tools. There are three tool sources: out-of-the-box tools (contact attributes, Cases and so on), flow-module tools, and third-party MCP tools through AgentCore Gateway. — [What's New](https://aws.amazon.com/about-aws/whats-new/2025/11/amazon-connect-mcp-support); [Connect admin guide: MCP tools](https://docs.aws.amazon.com/connect/latest/adminguide/ai-agent-mcp-tools.html)
- **MCP tool invocations have a 30-second timeout.** If a tool runs longer, the request times out and does not complete. — [MCP tools doc](https://docs.aws.amazon.com/connect/latest/adminguide/ai-agent-mcp-tools.html)
- When you add a tool to an agent you can also add per-tool instructions, override input values, and filter output values. Connect reuses **security profiles** to govern which tools an AI agent can use. — [MCP tools doc](https://docs.aws.amazon.com/connect/latest/adminguide/ai-agent-mcp-tools.html)

**Gateway settings that Connect requires** (from [Integrate an MCP server with Connect](https://docs.aws.amazon.com/connect/latest/adminguide/3p-apps-mcp-server.html))
- "Each gateway supports one MCP server and one instance. The instance must use the gateway's Discovery URL."
- **Protocol version:** Connect supports only 2025 MCP versions. The gateway's Supported versions must include `2025-03-26`, `2025-06-18` or `2025-11-25`. You pick this under "Additional configurations" when you create the gateway, and **you can't change the version later.** If an existing gateway has no 2025 version, you have to create a new gateway.
- **Inbound auth:** choose "Use JSON Web Tokens (JWT)" and "Use existing Identity provider configurations". The **Discovery URL** must be `[connect instance URL]/.well-known/openid-configuration`, for example `https://my-instance.my.connect.aws/.well-known/openid-configuration`.
- **Allowed audiences:** enter the Connect **Integration identifier**. Connect sends a JWT whose `aud` claim is that identifier, and the gateway rejects tokens it doesn't list, which makes tool calls fail. "Allowed audiences is the only field that Connect Customer needs". Allowed clients, scopes and custom claims can stay empty.

**Registering the gateway in Connect** (console, AWS Console -> Connect -> Integrations -> Add integration) — [3p-apps-mcp-server](https://docs.aws.amazon.com/connect/latest/adminguide/3p-apps-mcp-server.html)
1. Fill in Display name (it appears on security profiles), Integration type = **MCP server**, and **Integration identifier**. The identifier takes letters, numbers, `-` and `_`, **can't be changed later**, and doesn't need to match the gateway ID, but it must equal the gateway's Allowed audience.
2. Select the AgentCore gateway, or choose "create a new one".
3. Optionally associate the Connect instance (this can be done later).
- **API equivalent:** AppIntegrations `CreateApplication` has `ApplicationType` with valid values `STANDARD | SERVICE | MCP_SERVER | A2A_SERVER` and an `AuthConfig` of `{AudienceOverride, AuthType, CredentialProviderIdentifier}`, with `ApplicationSourceConfig.ExternalUrlConfig.AccessUrl` required. — [AppIntegrations CreateApplication API](https://docs.aws.amazon.com/appintegrations/latest/APIReference/API_CreateApplication.html)

**Agentic self-service setup** (from [Use agentic self-service](https://docs.aws.amazon.com/connect/latest/adminguide/agentic-self-service.html))
1. In the admin website go to AI agent designer -> AI agents -> Create AI agent. Choose type **Orchestration** and copy from **SelfServiceOrchestrator**.
2. Create a **security profile** that grants the tools (the MCP integration's tools), then select it under the AI agent's "Security Profiles" section.
3. Add MCP tools from the connected namespaces and keep or configure the default **Return to Control** tools `Complete` and `Escalate`.
4. Create or attach an orchestration prompt. The default is `SelfServiceOrchestration`. **The prompt must make responses wrapped in `<message>` tags, otherwise customers won't see the AI agent's messages.**
5. On the AI Agents page -> Default AI Agent Configurations, set the agent in the **Self Service** row.
6. Go to Routing -> Flows -> **Conversational AI** and create a bot with the **Connect AI agent intent** enabled. (This is a Lex bot; see "Create an agent assist intent".)
7. Build the contact flow: [Set logging behavior] -> [Set voice] -> **Get customer input** (invokes the Conversational AI bot) -> **Check contact attributes** with namespace **Lex**, key **Session attributes**, session attribute key **Tool**. Branch on `Complete` -> Disconnect, `Escalate` -> Set working queue + Transfer to queue, and No match -> Disconnect.
- With Return to Control, the tool name and inputs go into Lex session attributes, the AI conversation ends, and control returns to the flow. MCP tools run *inside* the conversation without going back to the flow. — [agentic-self-service](https://docs.aws.amazon.com/connect/latest/adminguide/agentic-self-service.html)
- **Constant tools** return a static string. AWS recommends them for testing before wiring the real MCP tool, which makes a good hackathon fallback. Each tool or agent change needs **Publish**. — [agentic-self-service](https://docs.aws.amazon.com/connect/latest/adminguide/agentic-self-service.html)
- AWS recommends agentic self-service for new builds. Legacy self-service gets no new features. — via [search summary of the admin guide](https://docs.aws.amazon.com/connect/latest/adminguide/agentic-self-service.html)
- AWS workshop: "Building advanced, generative AI with AI agents" — [Workshop Studio](https://catalog.us-east-1.prod.workshops.aws/workshops/f77f49a2-1eae-4223-a9da-7044d6da51f8/en-US/01-introduction) (linked from the agentic-self-service doc)

### Inferences
- Fastest path: create the Connect instance first, because the gateway's discovery URL depends on the instance URL. Then deploy the gateway, target and Lambda with CFN, then do the Connect console steps (integration, AI agent, security profile, bot, flow, phone number).
- The gateway's own `CUSTOM_JWT` authorizer is all the auth needed between Connect and the gateway. Cognito is only useful if the team also wants to test the gateway from a laptop MCP client (for example MCP Inspector). A second gateway, or temporarily adding a Cognito-style discovery URL, would be needed for that. CUSTOM_JWT takes a single discovery URL, so the team can't use both on one gateway; this is an inference, not verified.
- Smoke-test order: (a) invoke the Lambda directly with a test event, (b) attach a Constant tool and confirm the voice flow works, (c) swap to the MCP tool.

### Gaps
- I didn't find official docs saying whether the AI agent tool list must be refreshed after adding gateway targets. Assume you must re-open the agent, add the tool, and Publish.
- I didn't find the exact security-profile permission names for MCP integration tools (the doc page "Assign security profile permissions to AI agents" exists but wasn't fetched).
- I didn't find a step-by-step for the `qconnect` API to create Orchestration agents with MCP tools via boto3. The CFN resource exists (see section 2).

## 2. CloudFormation support and IAM; console-only vs API/CFN

### Takeaway
`AWS::BedrockAgentCore::Gateway` and `AWS::BedrockAgentCore::GatewayTarget` are fully supported in CloudFormation, including CUSTOM_JWT auth, MCP protocol config, Lambda targets with an inline tool schema, and `GATEWAY_IAM_ROLE` credentials. On the Connect side, `AWS::Wisdom::AIAgent` has an `OrchestrationAIAgentConfiguration` with MCP `ToolConfigurations`. Even so, the MCP-server integration registration, security profile tool permissions, Conversational AI bot with the AI-agent intent, default-agent selection, and phone number are most reliably done in the **console** for a hackathon.

### Cited Findings
**AWS::BedrockAgentCore::Gateway** — [CFN reference](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-gateway.html)
- Required: `Name` (pattern `^([0-9a-zA-Z][-]?){1,48}$`, so no underscores), `AuthorizerType` (`CUSTOM_JWT | AWS_IAM | NONE | AUTHENTICATE_ONLY`) and `RoleArn`.
- Optional: `AuthorizerConfiguration`, `ProtocolType`, `ProtocolConfiguration` (GatewayProtocolConfiguration), `ExceptionLevel` (`DEBUG` only, useful for hackathon debugging), `InterceptorConfigurations` (1–2), `PolicyEngineConfiguration`, `KmsKeyArn`, `WafConfiguration`, `DomainOverride`, `WorkloadIdentityTemplateArn` and `Tags`.
- Return values: `Ref` gives the gateway id. `GetAtt` gives `GatewayArn`, `GatewayIdentifier`, `GatewayUrl`, `Status` and `StatusReasons`.

**AWS::BedrockAgentCore::GatewayTarget** — [CFN reference](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-gatewaytarget.html)
- Required: `TargetConfiguration`. Optional: `GatewayIdentifier` (replacement on change), `Name` (pattern `^([0-9a-zA-Z][-]?){1,100}$`, so **no underscores in the target name**), `CredentialProviderConfigurations` (exactly 1 item), `Description` (≤200), `MetadataConfiguration`, `PrivateEndpoint` and `CertificateConfigurations`.
- `Ref` returns `gatewayId|targetId`. `GetAtt` gives `TargetId`, `Status`, `StatusReasons` and `LastSynchronizedAt`.
- `ToolSchema.InlinePayload` is an **array of ToolDefinition** (Name, Description, InputSchema, optional OutputSchema). The alternative is `S3`. — [ToolSchema CFN](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-bedrockagentcore-gatewaytarget-toolschema.html); [ToolDefinition CFN](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-bedrockagentcore-gatewaytarget-tooldefinition.html). Note: the `McpToolSchemaConfiguration.InlinePayload` (used for MCP-server targets, not Lambda) is a **String** in [another CFN page](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-bedrockagentcore-gatewaytarget-mcptoolschemaconfiguration.md). Don't mix them up.
- The equivalent API/JSON shape of a Lambda target is shown below, from the [AgentCore Lambda target doc](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html):
  ```json
  {"name": "...", "targetConfiguration": {"mcp": {"lambda": {"lambdaArn": "arn:aws:lambda:...:function:...",
     "toolSchema": {"s3": {"uri": "s3://.../tool-schema.json"}}}}},
   "credentialProviderConfigurations": [{"credentialProviderType": "GATEWAY_IAM_ROLE"}]}
  ```
  In CFN this becomes `TargetConfiguration: {Mcp: {Lambda: {LambdaArn, ToolSchema: {InlinePayload: [ ... ]}}}}` and `CredentialProviderConfigurations: [{CredentialProviderType: GATEWAY_IAM_ROLE}]`. The PascalCase mapping is consistent with the CFN ToolSchema and ToolDefinition pages above.

**Connect AI agent in CFN** — [AWS::Wisdom::AIAgent](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-wisdom-aiagent.html); [OrchestrationAIAgentConfiguration](https://docs.aws.eu/AWSCloudFormation/latest/TemplateReference/aws-properties-wisdom-aiagent-orchestrationaiagentconfiguration.html); [ToolConfiguration](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-properties-wisdom-aiagent-toolconfiguration.html)
- `OrchestrationAIAgentConfiguration` has `ConnectInstanceArn`, `Locale`, `OrchestrationAIGuardrailId`, `OrchestrationAIPromptId` (required) and `ToolConfigurations`.
- `ToolConfiguration` requires `ToolName` and `ToolType` (`MODEL_CONTEXT_PROTOCOL | RETURN_TO_CONTROL | CONSTANT`). Optional fields include `ToolId` (for MCP, the tool name from the MCP server), `Instruction`, `InputSchema`, `OutputSchema`, `OutputFilters`, `OverrideInputValues` and `UserInteractionConfiguration`.
- **Conflict:** the indexed CFN page's `Type` allowed values were reported as `MANUAL_SEARCH | ANSWER_RECOMMENDATION | SELF_SERVICE` with no `ORCHESTRATION`, while the Orchestration config says it's "for AI Agents of type ORCHESTRATION". The doc may be stale, or the enum was extended. Verify with `aws cloudformation describe-type --type RESOURCE --type-name AWS::Wisdom::AIAgent` in the target region before relying on it. — [search summary of CFN pages](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-wisdom-aiagent.html)

### Inferences
- **Gateway IAM role** (not fetched this session; based on standard AgentCore patterns): trust principal `bedrock-agentcore.amazonaws.com`, ideally with `aws:SourceAccount` / `aws:SourceArn` conditions, and a policy allowing `lambda:InvokeFunction` on the tool Lambda ARN. Some guides also add a Lambda resource-based permission for the role. Check against the AgentCore "gateway service role permissions" page.
- CFN `CustomJWTAuthorizer` probably has the sub-fields `DiscoveryUrl` + `AllowedAudience` (list) [+ `AllowedClients`], and `ProtocolConfiguration.Mcp.SupportedVersions` should be set to e.g. `["2025-03-26"]`. These sub-property names were **not verified** this session. Confirm on the `aws-properties-bedrockagentcore-gateway-authorizerconfiguration` and `-gatewayprotocolconfiguration` pages. Because Connect needs a 2025 MCP version that can't be changed later, set it explicitly in CFN.
- Recommended split for the hackathon. **In CFN (Python-generated):** Lambda + execution role, gateway role, Gateway (CUSTOM_JWT pointing at the Connect instance's discovery URL, passed as a parameter), GatewayTarget, optional Secrets Manager secret. **Console:** Connect instance (or `AWS::Connect::Instance` in CFN), MCP integration, security profile, Orchestration AI agent + prompt + publish, default Self Service agent, Conversational AI bot, contact flow, phone number. Treat `AWS::Wisdom::AIAgent` via CFN as a stretch goal.

### Gaps
- I didn't verify whether CFN has a native resource for the AppIntegrations `MCP_SERVER` application, or for associating it with the instance. `AWS::AppIntegrations::Application` exists, but MCP_SERVER support in CFN wasn't confirmed. A boto3 `appintegrations.create_application(ApplicationType='MCP_SERVER', ...)` is the scripted fallback, but the exact `AccessUrl` and `AuthConfig` values for a gateway aren't documented in the pages I found.

## 3. Tool schema format and Lambda contract for gateway Lambda targets

### Takeaway
The tool schema is a restricted JSON Schema. Top-level `inputSchema` and `outputSchema` must be `type: object`. Property types are limited to string, number, integer, boolean, array (with `items`) and nested object (recursive `properties`/`required`), each with an optional `description`. The Lambda receives the tool arguments as the flat `event` dict, and the prefixed tool name `<target>___<tool>` in `context.client_context.custom['bedrockAgentCoreToolName']`.

### Cited Findings
(all from the [AgentCore Lambda target doc](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html) unless noted)
- A ToolDefinition has `name` (required), `description` (required), `inputSchema` (required) and `outputSchema` (optional).
- The top-level schema must have `type: "object"`, with optional `description`, `properties` and `required`.
- The property SchemaDefinition shapes are documented only for `string`, `number`, `integer`, `boolean`, `array` (`items`: SchemaDefinition) and `object` (recursive `properties`/`required`), each with `description`. Nested objects are explicitly allowed ("you will recursively add another SchemaDefinition"). `enum`, `format`, `pattern` and `default` are **not listed**.
- **Event** = a map of the inputSchema properties to their values, for example `{"keywords": "...", "category": "..."}`. There is no MCP envelope.
- **Context** (`context.client_context.custom`) holds `bedrockAgentCoreMessageVersion`, `bedrockAgentCoreAwsRequestId`, `bedrockAgentCoreMcpMessageId`, `bedrockAgentCoreGatewayId`, `bedrockAgentCoreTargetId` and `bedrockAgentCoreToolName`, plus optional propagated headers and query params.
- Tool names are prefixed with the target name and the delimiter `___` (three underscores). The Lambda must strip the prefix: `tool = name[name.index("___")+3:]`.
- **Doc bug:** AWS's boilerplate assigns `toolName` but then tests `tool_name`. Use one variable name.
- The Lambda "must return a valid JSON response that can be parsed by the gateway". The examples return a plain dict.
- If you use an existing Lambda, you have to change its code for the event and context schema. If headers are propagated and the runtime is strongly typed (Java), set `propagatedHeadersEncoding: JSON_STRING`. Python is fine either way.
- Connect has its own JSON-schema use for Return to Control tools: its example includes `enum` and `maxLength`. — [agentic-self-service](https://docs.aws.amazon.com/connect/latest/adminguide/agentic-self-service.html)

### Inferences
- Keep the tool schemas flat with string and number inputs (for example `get_account_balance(account_id: string)`, `get_recent_transactions(account_id: string, limit: integer)`). Put allowed values in the `description` instead of using `enum`, because enum isn't documented for gateway Lambda schemas.
- In the Connect AI agent UI the tool will likely appear with the gateway prefix (for example `bankapi___get_balance`). Keep target names short, hyphen-free if you like, and descriptive, because the LLM sees them.
- Return small, voice-friendly JSON (for example a pre-formatted `"summary"` string) so the orchestrator says less and responds faster.

### Gaps
- I found no official per-tool limits for description length, number of tools per target, or max response size.

## 4. Secrets handling and outbound HTTPS

### Takeaway
For a hackathon, store the banking API key or client secret in **AWS Secrets Manager**, created by CFN from a `NoEcho` parameter. The Lambda reads it once at cold start and caches it. Don't put the secret in Lambda environment variables in plain text. AgentCore Identity outbound credential providers apply when the *gateway* calls an OpenAPI or MCP target with an API key or OAuth. For a Lambda target the gateway uses `GATEWAY_IAM_ROLE` to invoke the Lambda, so the Lambda still handles the downstream bank credentials itself.

### Cited Findings
- Lambda targets use `credentialProviderConfigurations: [{"credentialProviderType": "GATEWAY_IAM_ROLE"}]`. — [AgentCore Lambda target doc](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- A target accepts exactly one CredentialProviderConfiguration. — [GatewayTarget CFN](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-gatewaytarget.html)
- AgentCore Identity is available in all listed AgentCore regions, including London. — [AgentCore regions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html)

### Inferences
- `NoEcho` only masks the value in console and describe output. If it is passed straight into a Lambda env var, it is visible in plaintext in the Lambda config. Secrets Manager (`AWS::SecretsManager::Secret` with `SecretString: !Ref NoEchoParam`) plus `secretsmanager:GetSecretValue` on the Lambda role is the clean pattern. It costs roughly $0.40 per secret-month (standard AWS pricing, not re-verified this session).
- An alternative design that avoids Lambda: if the banking API has an OpenAPI spec, use an **OpenAPI target** with an AgentCore Identity API-key credential provider. This is more moving parts for a hackathon, though, and the Lambda gives control over response shaping for voice.
- A Lambda outside a VPC has default internet egress, so no VPC or NAT is needed to call a public HTTPS banking API. Put the Lambda in a VPC only if the API requires a fixed egress IP allowlist, in which case it needs a NAT gateway with an EIP.
- Set the Lambda timeout to about 10 s and the HTTP client timeout to about 5 s, well under Connect's 30-second MCP tool timeout, so the agent can recover gracefully.

### Gaps
- I didn't fetch the AgentCore Identity outbound credential provider docs this session (resource `AWS::BedrockAgentCore::ApiKeyCredentialProvider` / OAuth2 credential provider), so its CFN support isn't verified.

## 5. Regional availability (eu-west-2 London, af-south-1 Cape Town), pricing and free tier, phone numbers

### Takeaway
**Use eu-west-2 (London).** It has Connect, agent assist (Connect AI agents), **Amazon Connect agentic voice**, and AgentCore Gateway and Identity, so the whole stack can sit in one region. **Cape Town (af-south-1) does NOT** list agent assist or agentic voice. The nearest full-stack region to South Africa is London or Frankfurt. On the Connect Customer plan, voice is $0.038 per minute including AI self-service, generative TTS and Nova Sonic, plus telephony. There is a 2-month trial of 100,000 voice minutes per month for new instances.

### Cited Findings
- Connect regions include eu-west-2 and af-south-1. **Agent assist** (Q in Connect / AI agents) regions: us-east-1, us-west-2, Seoul, Singapore, Sydney, Tokyo, Canada Central, **Frankfurt, London**. Cape Town is **not** listed. — [Connect regions](https://docs.aws.amazon.com/connect/latest/adminguide/regions.html)
- **Amazon Connect agentic voice** regions: N. Virginia, Oregon, Frankfurt, **London**, Sydney, Seoul, Tokyo, Singapore, Canada Central. Cape Town is not listed. — [Connect regions](https://docs.aws.amazon.com/connect/latest/adminguide/regions.html)
- **AgentCore Gateway and Identity** are available in Europe (London), Frankfurt, Ireland and others. No African region is listed. — [AgentCore regions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html)
- Connect Customer pricing: voice $0.038 per minute "plus standard telephony rates", chat $0.010 per message. — [Connect pricing](https://aws.amazon.com/connect/pricing)
- Pricing appendix:
  - Connect Customer voice at $0.038 per minute includes Polly generative TTS and **Amazon Nova Sonic**.
  - Under Connect Customer, end-customer self-service (including Lex) is included in the channel rate.
  - The Customer Basic plan is $0.018 per minute, plus self-service at $0.008 per minute, plus Lex. Nova Sonic is not offered on Basic.
  - **Free trial:** 100,000 voice minutes per month for the first 2 months (with conversational analytics).
  - Free tier (12 months): 1,000 Customer Profiles per month and 500 chat messages per month.
  - US DID $0.03 per day, inbound $0.0022 per minute.
  - UK and ZA number rates are **not** on the appendix page.
  — [Connect pricing appendix](https://aws.amazon.com/products/connect/customer/pricing/appendix/)
- A third-party guide (Nov 2026) says the plans were renamed in August 2026. Treat this with caution. — [CloudTalk](https://www.cloudtalk.io/blog/amazon-connect-pricing/)

### Inferences
- A one-day demo with tens of calls should cost well under $10 in Connect usage, plus a few cents of Lambda and AgentCore Gateway invocations, plus the daily phone-number fee. AgentCore Gateway pricing is per API invocation and was not verified this session.
- Phone numbers: a London instance can claim UK numbers. UK geographic DIDs usually require regulatory address documentation, while UK toll-free or "national" (03xx/0330) numbers are typically easier to claim. A South African number would require a Cape Town instance, which lacks AI agents. So for a ZA-audience demo, claim a UK number (or a US DID, which is instant) on the London instance, or call via the Connect softphone or test-chat UI. This is unverified; check "Phone number requirements by country" in the Connect admin guide.

### Gaps
- I didn't fetch UK and ZA DID and toll-free per-day rates, UK number regulatory requirements, or AgentCore Gateway per-call pricing.
- It's unclear whether the 100k-minute trial applies to all new instances or only to new accounts.

## 6. Known pitfalls, voice latency, and sample repos and workshops

### Takeaway
The main ways this fails are: the wrong MCP protocol version on the gateway (it is immutable), an audience mismatch between the Connect Integration identifier and the gateway's allowed audience, prompts that don't wrap replies in `<message>` tags (silence on the call), forgetting to Publish the AI agent or set it as the default Self Service agent, missing security profile tool permissions, and tool calls that exceed 30 seconds. No official aws-samples repo covers exactly Connect + AgentCore Gateway + Lambda. The closest are an AWS ML blog (restaurant telephony host), the AWS Workshop, and an aws-samples Nova Sonic + AgentCore Gateway repo that doesn't use Connect.

### Cited Findings
- 2025 MCP version is required and **can't be changed later**. — [3p-apps-mcp-server](https://docs.aws.amazon.com/connect/latest/adminguide/3p-apps-mcp-server.html)
- An audience mismatch means "the gateway rejects the token, and tool calls fail." — [3p-apps-mcp-server](https://docs.aws.amazon.com/connect/latest/adminguide/3p-apps-mcp-server.html)
- One gateway serves one Connect instance. — [3p-apps-mcp-server](https://docs.aws.amazon.com/connect/latest/adminguide/3p-apps-mcp-server.html)
- Without the `<message>` tag wrapper, "customers will not see messages from the AI agent". — [agentic-self-service](https://docs.aws.amazon.com/connect/latest/adminguide/agentic-self-service.html)
- 30-second MCP tool timeout. — [ai-agent-mcp-tools](https://docs.aws.amazon.com/connect/latest/adminguide/ai-agent-mcp-tools.html)
- The tool-name prefix must be stripped in the Lambda, and AWS's own sample has a variable-name bug. — [AgentCore Lambda target](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- The gateway and target name regexes forbid underscores. — [Gateway CFN](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-gateway.html); [GatewayTarget CFN](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-gatewaytarget.html)
- References to copy from:
  - AWS ML blog "Building a restaurant telephony AI host with Amazon Connect": Connect Agentic Voice for STT/TTS, an AI agent reasoning, and backend MCP tools via AgentCore Gateway with Lambda/API Gateway. I couldn't retrieve the article body or confirm a repo. — [AWS ML blog](https://aws.amazon.com/blogs/machine-learning/building-a-restaurant-telephony-ai-host-with-amazon-connect/)
  - AWS Contact Center blog "Voice-Activated AI Agent with Amazon Connect Customer and Amazon Bedrock". I couldn't retrieve the body. — [blog](https://aws.amazon.com/blogs/contact-center/voice-activated-ai-agent-with-amazon-connect-customer-and-amazon-bedrock/)
  - aws-samples `sample-omnichannel-ordering-with-amazon-bedrock-agentcore-and-nova-sonic`: Nova 2 Sonic on AgentCore Runtime with AgentCore Gateway exposing Lambda/API Gateway as MCP tools. **Not Connect**, but it has useful gateway and target IaC. — [AWS ML blog](https://aws.amazon.com/blogs/machine-learning/omnichannel-ordering-with-amazon-bedrock-agentcore-and-amazon-nova-2-sonic/)
  - Community: "I built a Nova Sonic phone agent twice: first with the AWS CLI, then with one cdk deploy", a Connect phone agent with three Lambda tools behind an AgentCore Gateway. — [builder.aws.com](https://builder.aws.com/content/3Mqp4KhruKRt7AcvQhAykkNo3Rw/i-built-a-nova-sonic-phone-agent-twice-first-with-the-aws-cli-then-with-one-cdk-deploy)
  - AWS Workshop "Building advanced, generative AI with AI agents". — [Workshop](https://catalog.us-east-1.prod.workshops.aws/workshops/f77f49a2-1eae-4223-a9da-7044d6da51f8/en-US/01-introduction)
  - Connect end-to-end agentic self-service chat walkthrough. Testing over chat first is faster than voice. — [setup-agentic-selfservice-end-to-end](https://docs.aws.amazon.com/connect/latest/adminguide/setup-agentic-selfservice-end-to-end.html)

### Inferences
- **Voice latency:** keep Lambda cold starts low (Python, small package, no VPC, set up the HTTP client at module level, optionally provisioned concurrency of 1 during the demo). Keep the bank API call under about 2 s, and return short pre-summarised fields. In the prompt, tell the agent to say a brief filler ("One moment while I check that") before calling tools, and to answer in one or two short sentences without reading out long account numbers.
- Test over **chat** (the Connect test-chat widget uses the same AI agent) before voice, to separate tool problems from speech problems.
- Use mock or sandbox banking data in a hackathon. Don't put real customer PII through the demo. For "authentication" in the demo, have the agent collect a demo customer ID or PIN and pass it as a tool argument, or use Connect contact attributes.
- Turn on `ExceptionLevel: DEBUG` on the gateway during development, and check CloudWatch logs for the Lambda and the gateway.
- Mark as **GA**: Connect MCP support (Nov 2025), agentic self-service, AgentCore Gateway (AgentCore went GA in Oct 2025, from training knowledge, not re-verified). No preview labels were found on the pages above.

### Gaps
- I couldn't retrieve the bodies of the restaurant-host and voice-activated-agent blogs, so I have no confirmed GitHub repo for a Connect + AgentCore Gateway sample.
- I found no official latency numbers for agentic voice turn time or gateway overhead.
