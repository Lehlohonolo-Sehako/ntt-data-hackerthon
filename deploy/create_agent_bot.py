import json
import time

import boto3

R = "eu-west-2"
ACCT = "794038250758"
I = "64bf514f-5230-4d1a-b394-013d1b81c407"
FN_ARN = f"arn:aws:lambda:{R}:{ACCT}:function:investec-voice-agent"
lex = boto3.client("lexv2-models", region_name=R)
lam = boto3.client("lambda", region_name=R)
c = boto3.client("connect", region_name=R)
role_arn = boto3.client("iam").get_role(RoleName="investec-voice-lex-role")["Role"]["Arn"]


def wait(fn, ok, *a, **k):
    for _ in range(120):
        try:
            if ok(fn(*a, **k)):
                return
        except lex.exceptions.ResourceNotFoundException:
            pass
        time.sleep(3)
    raise TimeoutError(fn.__name__)


bot_id = lex.create_bot(botName="InvestecAgentBot", roleArn=role_arn,
                        dataPrivacy={"childDirected": False}, idleSessionTTLInSeconds=600)["botId"]
wait(lex.describe_bot, lambda r: r["botStatus"] == "Available", botId=bot_id)
lex.create_bot_locale(botId=bot_id, botVersion="DRAFT", localeId="en_US",
                      nluIntentConfidenceThreshold=0.99,
                      voiceSettings={"voiceId": "Joanna", "engine": "neural"})
wait(lex.describe_bot_locale, lambda r: r["botLocaleStatus"] in ("NotBuilt", "Built"),
     botId=bot_id, botVersion="DRAFT", localeId="en_US")

# Lex needs one custom intent; make it effectively unreachable so all speech hits Fallback.
lex.create_intent(botId=bot_id, botVersion="DRAFT", localeId="en_US", intentName="Unused",
                  sampleUtterances=[{"utterance": "zzqx placeholder utterance zzqx"}])
fb = [i for i in lex.list_intents(botId=bot_id, botVersion="DRAFT", localeId="en_US")["intentSummaries"]
      if i["intentName"] == "FallbackIntent"][0]
lex.update_intent(botId=bot_id, botVersion="DRAFT", localeId="en_US", intentId=fb["intentId"],
                  intentName="FallbackIntent", parentIntentSignature="AMAZON.FallbackIntent",
                  fulfillmentCodeHook={"enabled": True})
lex.build_bot_locale(botId=bot_id, botVersion="DRAFT", localeId="en_US")
wait(lex.describe_bot_locale, lambda r: r["botLocaleStatus"] in ("Built", "Failed"),
     botId=bot_id, botVersion="DRAFT", localeId="en_US")
st = lex.describe_bot_locale(botId=bot_id, botVersion="DRAFT", localeId="en_US")
print("build", st["botLocaleStatus"], st.get("failureReasons"))

bv = lex.create_bot_version(botId=bot_id,
                            botVersionLocaleSpecification={"en_US": {"sourceBotVersion": "DRAFT"}})["botVersion"]
wait(lex.describe_bot_version, lambda r: r["botStatus"] == "Available", botId=bot_id, botVersion=bv)
alias = lex.create_bot_alias(
    botId=bot_id, botAliasName="live", botVersion=bv,
    botAliasLocaleSettings={"en_US": {"enabled": True, "codeHookSpecification": {
        "lambdaCodeHook": {"lambdaARN": FN_ARN, "codeHookInterfaceVersion": "1.0"}}}},
)
alias_id = alias["botAliasId"]
wait(lex.describe_bot_alias, lambda r: r["botAliasStatus"] == "Available", botId=bot_id, botAliasId=alias_id)
alias_arn = f"arn:aws:lex:{R}:{ACCT}:bot-alias/{bot_id}/{alias_id}"

lam.add_permission(FunctionName="investec-voice-agent", StatementId=f"lex-{bot_id}",
                   Action="lambda:InvokeFunction", Principal="lexv2.amazonaws.com", SourceArn=alias_arn)
c.associate_bot(InstanceId=I, LexV2Bot={"AliasArn": alias_arn})
print("alias", alias_arn)
json.dump({"bot_id": bot_id, "alias_arn": alias_arn},
          open("build/agent_bot.json", "w"))
