# Amazon Connect console setup (console-only for the MVP)

1. **Pick the region.** Open the Amazon Bedrock AgentCore console in **eu-west-2 (London)** and confirm you can create a Gateway. If not, use **eu-central-1 (Frankfurt)** for everything. Don't use eu-west-1: it lacks Connect AI agents. Set `AWS_REGION` in `.env` to match.
2. **Create the Connect instance** in that region. Note its URL: `https://<alias>.my.connect.aws`.
3. **Choose an Integration identifier**, e.g. `investec-banking-mcp`. It is permanent and must match exactly in steps 4 and 5.
4. **Deploy the stack:**
   ```bash
   python gateway.py deploy \
     --artifact-bucket <unique-bucket-name> \
     --connect-instance-url https://<alias>.my.connect.aws \
     --connect-integration-id investec-banking-mcp
   ```
   Then test the Lambda directly in the Lambda console with the event `{"account_alias": "DEMO-1042"}`.
5. **Connect console > Integrations > Add integration**: type **MCP server**, the SAME Integration identifier, select gateway `investec-voice-gw`, associate your instance.
6. **AI agent designer**: create an **Orchestration** agent copied from `SelfServiceOrchestrator`. Prompt = the default prompt + `connect/agent-instructions.txt`. First add a **Constant** test tool (e.g. returns "Your balance is R1,000.00") so you can prove the voice path before the real tool. Keep the `Complete` and `Escalate` tools.
7. **Security profile**: grant the MCP integration's tools and attach it to the agent.
8. **Publish** the agent and set it as the **default Self Service AI agent**.
9. **Routing > Flows > Conversational AI**: create a bot with the **Connect AI agent intent** enabled.
10. **Contact flow**: Set logging behavior > Set voice > Get customer input (the bot) > Check contact attributes (Lex session attribute `Tool`):
    - `Complete` -> Disconnect
    - `Escalate` -> Set working queue -> Transfer to queue
    - No match -> Disconnect
11. **Test via chat first** (test chat in the Connect console), then claim a phone number (UK or US), attach the flow and call it.
12. **Swap** the Constant tool for `investec___get_investec_account_snapshot` and **Publish** again.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Every tool call fails / 401 at the gateway | Integration identifier in Connect doesn't match the gateway's `AllowedAudience`, or the discovery URL is wrong |
| Connect can't use the gateway at all | Gateway MCP version isn't a 2025 version. It can't be changed: delete and recreate the gateway |
| Caller hears nothing | Agent replies not wrapped in `<message>` tags |
| Old behaviour persists | Agent not re-published, or not set as the default Self Service agent |
| Tool never offered to the model | Security profile missing the MCP tool |
| Call hangs then gives up | Tool call over 30 s. Check Lambda duration in CloudWatch |
| Tool returns `not_configured` | Secret still has `REPLACE_ME`; set credentials in `.env` and redeploy |
| Anything else | CloudWatch logs for the Lambda (`/aws/lambda/...`) and the gateway (`ExceptionLevel: DEBUG`) |
