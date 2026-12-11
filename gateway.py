#!/usr/bin/env python3
"""Synthesize, package and deploy the Investec voice MVP tool stack.

Usage:
  python gateway.py synth
  python gateway.py package
  python gateway.py deploy --artifact-bucket BUCKET \
      --connect-instance-url https://<alias>.my.connect.aws \
      --connect-integration-id investec-banking-mcp
  python gateway.py outputs
"""

import argparse
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
GATEWAY_DIR = ROOT / "gateway"
STACK_NAME = "investec-voice-mvp"
GATEWAY_NAME = "investec-voice-gw"
TARGET_NAME = "investec"
VAULT_TARGET_NAME = "vault"
VAULT_DIR = ROOT / "vault"
# One flat zip for every function; each function picks its module via Handler.
LAMBDA_FILES = [
    GATEWAY_DIR / "investec_client.py", GATEWAY_DIR / "banking_snapshot.py",
    GATEWAY_DIR / "lambda_function.py", GATEWAY_DIR / "voice_agent.py",
    VAULT_DIR / "issuer_tool.py", VAULT_DIR / "wallet.py", VAULT_DIR / "common.py",
    VAULT_DIR / "sdjwt.py", VAULT_DIR / "predicates.py", VAULT_DIR / "calls.py",
    VAULT_DIR / "landing.py",
]
IAM_GATEWAY_SUFFIX = "gw-iam"  # IAM-auth gateway name = <stack>-gw-iam
DEFAULT_MODEL_ID = "amazon.nova-pro-v1:0"
INVESTEC_PARAMS = {
    "InvestecClientId": "INVESTEC_CLIENT_ID",
    "InvestecClientSecret": "INVESTEC_CLIENT_SECRET",
    "InvestecApiKey": "INVESTEC_API_KEY",
}

_PASCAL = {
    "name": "Name",
    "description": "Description",
    "inputSchema": "InputSchema",
    "outputSchema": "OutputSchema",
    "type": "Type",
    "properties": "Properties",
    "required": "Required",
    "items": "Items",
}


def _load_dotenv():
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _region():
    return os.environ.get("AWS_REGION", "eu-west-2")


def to_cfn_schema(node):
    """Convert AgentCore API camelCase schema keys to CloudFormation PascalCase.

    Keys inside "properties" are user-defined property names and stay unchanged.
    """
    if isinstance(node, list):
        return [to_cfn_schema(n) for n in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key == "properties":
            out["Properties"] = {k: to_cfn_schema(v) for k, v in value.items()}
        else:
            out[_PASCAL.get(key, key)] = to_cfn_schema(value)
    return out


def _lambda_trust(service="lambda.amazonaws.com"):
    return {"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Principal": {"Service": service}, "Action": "sts:AssumeRole"}]}


def _policy(name, statements):
    return {"PolicyName": name,
            "PolicyDocument": {"Version": "2012-10-17", "Statement": statements}}


def _code():
    return {"S3Bucket": {"Ref": "ArtifactBucket"}, "S3Key": {"Ref": "ArtifactKey"}}


BASIC_EXEC = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"


def flow_content(bot_alias_arn="${AgentBotAlias.Arn}", queue_arn="${EscalationQueueArn}"):
    """Connect flow: greet -> Lex/Bedrock agent loop -> branch on the Tool session attribute."""
    err = [{"NextAction": "goodbye", "ErrorType": "NoMatchingError"}]
    actions = [
        {"Identifier": "log", "Type": "UpdateFlowLoggingBehavior",
         "Parameters": {"FlowLoggingBehavior": "Enabled"}, "Transitions": {"NextAction": "voice"}},
        {"Identifier": "voice", "Type": "UpdateContactTextToSpeechVoice",
         "Parameters": {"TextToSpeechVoice": "Joanna", "TextToSpeechEngine": "Neural",
                        "TextToSpeechStyle": "None"},
         "Transitions": {"NextAction": "agent"}},
        {"Identifier": "agent", "Type": "ConnectParticipantWithLexBot",
         "Parameters": {
             "Text": "Welcome to Lebone Private Bank. This is a demo line using sandbox "
                     "data. How can I help you today?",
             "LexV2Bot": {"AliasArn": bot_alias_arn},
             # Call metadata for the wallet's live-call view (masked before storage).
             "LexSessionAttributes": {"contactId": "$.ContactId",
                                      "callerNumber": "$.CustomerEndpoint.Address",
                                      "channel": "$.Channel"}},
         "Transitions": {"NextAction": "route", "Errors": [
             {"NextAction": "route", "ErrorType": "NoMatchingCondition"},
             {"NextAction": "goodbye", "ErrorType": "NoMatchingError"}]}},
        {"Identifier": "route", "Type": "Compare",
         "Parameters": {"ComparisonValue": "$.Lex.SessionAttributes.Tool"},
         "Transitions": {"NextAction": "goodbye", "Conditions": [
             {"NextAction": "goodbye", "Condition": {"Operator": "Equals", "Operands": ["Complete"]}},
             {"NextAction": "escalate_msg",
              "Condition": {"Operator": "Equals", "Operands": ["Escalate"]}}],
             "Errors": [{"NextAction": "goodbye", "ErrorType": "NoMatchingCondition"}]}},
        {"Identifier": "escalate_msg", "Type": "MessageParticipant",
         "Parameters": {"Text": "I'm transferring you to a banker now."},
         "Transitions": {"NextAction": "set_queue", "Errors": err}},
        {"Identifier": "set_queue", "Type": "UpdateContactTargetQueue",
         "Parameters": {"QueueId": queue_arn},
         "Transitions": {"NextAction": "transfer", "Errors": err}},
        {"Identifier": "transfer", "Type": "TransferContactToQueue", "Parameters": {},
         "Transitions": {"NextAction": "goodbye", "Errors": [
             {"NextAction": "goodbye", "ErrorType": "QueueAtCapacity"},
             {"NextAction": "goodbye", "ErrorType": "NoMatchingError"}]}},
        {"Identifier": "goodbye", "Type": "MessageParticipant",
         "Parameters": {"Text": "Thank you for calling Lebone Private Bank. Goodbye."},
         "Transitions": {"NextAction": "end",
                         "Errors": [{"NextAction": "end", "ErrorType": "NoMatchingError"}]}},
        {"Identifier": "end", "Type": "DisconnectParticipant", "Parameters": {}, "Transitions": {}},
    ]
    return {"Version": "2019-10-30", "StartAction": "log", "Actions": actions}


def _voice_and_vault(investec_tools):
    """IAM gateway + voice agent (Lex/Bedrock) + Connect flow + credential vault."""
    vault_tools = json.loads((VAULT_DIR / "tool-schema.json").read_text())
    params = {
        "ModelId": {"Type": "String", "Default": DEFAULT_MODEL_ID,
                    "Description": "Bedrock model for the voice agent"},
        "ConnectInstanceArn": {"Type": "String", "Default": "",
                               "Description": "Connect instance ARN; empty skips the Connect bot "
                                              "association and contact flow"},
        "HolderPin": {"Type": "String", "NoEcho": True, "Default": "REPLACE_ME",
                      "Description": "Demo holder PIN for the wallet's call history"},
        "EscalationQueueArn": {"Type": "String", "Default": "",
                               "Description": "Queue ARN for banker escalation (e.g. BasicQueue)"},
    }
    conditions = {"HasConnect": {"Fn::Not": [{"Fn::Equals": [{"Ref": "ConnectInstanceArn"}, ""]}]}}
    iam_gateway_arn = {"Fn::GetAtt": ["IamGateway", "GatewayArn"]}
    wallet_host = {"Fn::Select": [2, {"Fn::Split": ["/", {"Fn::GetAtt": ["WalletUrl", "FunctionUrl"]}]}]}
    lambda_target = lambda fn, tools: {"Mcp": {"Lambda": {  # noqa: E731
        "LambdaArn": {"Fn::GetAtt": [fn, "Arn"]},
        "ToolSchema": {"InlinePayload": to_cfn_schema(tools)}}}}
    gateway_creds = [{"CredentialProviderType": "GATEWAY_IAM_ROLE"}]

    r = {
        # --- AgentCore Gateway with IAM auth (used by the voice agent Lambda) ---------------
        "IamGateway": {"Type": "AWS::BedrockAgentCore::Gateway", "Properties": {
            "Name": {"Fn::Sub": "${AWS::StackName}-" + IAM_GATEWAY_SUFFIX},
            "Description": "IAM-auth gateway for the Lex/Bedrock voice agent",
            "RoleArn": {"Fn::GetAtt": ["GatewayRole", "Arn"]},
            "ProtocolType": "MCP",
            "ProtocolConfiguration": {"Mcp": {"SupportedVersions": ["2025-03-26"]}},
            "AuthorizerType": "AWS_IAM",
            "ExceptionLevel": "DEBUG"}},
        "IamGatewayInvestecTarget": {"Type": "AWS::BedrockAgentCore::GatewayTarget", "Properties": {
            "Name": TARGET_NAME,
            "GatewayIdentifier": {"Fn::GetAtt": ["IamGateway", "GatewayIdentifier"]},
            "TargetConfiguration": lambda_target("SnapshotFunction", investec_tools),
            "CredentialProviderConfigurations": gateway_creds}},
        "IamGatewayVaultTarget": {"Type": "AWS::BedrockAgentCore::GatewayTarget", "Properties": {
            "Name": VAULT_TARGET_NAME,
            "GatewayIdentifier": {"Fn::GetAtt": ["IamGateway", "GatewayIdentifier"]},
            "TargetConfiguration": lambda_target("VaultIssuerFunction", vault_tools),
            "CredentialProviderConfigurations": gateway_creds}},
        "IamGatewayLogGroup": {"Type": "AWS::Logs::LogGroup", "Properties": {
            "LogGroupName": {"Fn::Sub": "/aws/vendedlogs/bedrock-agentcore/gateway/${AWS::StackName}-gw-iam"},
            "RetentionInDays": 14}},
        "IamGatewayLogSource": {"Type": "AWS::Logs::DeliverySource", "Properties": {
            "Name": {"Fn::Sub": "${AWS::StackName}-gw-iam-logs"},
            "ResourceArn": iam_gateway_arn, "LogType": "APPLICATION_LOGS"}},
        "IamGatewayLogDestination": {"Type": "AWS::Logs::DeliveryDestination", "Properties": {
            "Name": {"Fn::Sub": "${AWS::StackName}-gw-iam-logs-dest"},
            "DestinationResourceArn": {"Fn::GetAtt": ["IamGatewayLogGroup", "Arn"]}}},
        "IamGatewayLogDelivery": {"Type": "AWS::Logs::Delivery", "Properties": {
            "DeliverySourceName": {"Ref": "IamGatewayLogSource"},
            "DeliveryDestinationArn": {"Fn::GetAtt": ["IamGatewayLogDestination", "Arn"]}}},

        # --- Credential vault -------------------------------------------------------------
        "VaultKey": {"Type": "AWS::KMS::Key", "Properties": {
            "Description": "Investec voice MVP credential issuer (ES256); private key stays in KMS",
            "KeySpec": "ECC_NIST_P256", "KeyUsage": "SIGN_VERIFY",
            "KeyPolicy": {"Version": "2012-10-17", "Statement": [{
                "Sid": "AccountAdmin", "Effect": "Allow",
                "Principal": {"AWS": {"Fn::Sub": "arn:aws:iam::${AWS::AccountId}:root"}},
                "Action": "kms:*", "Resource": "*"}]}}},
        "VaultKeyAlias": {"Type": "AWS::KMS::Alias", "Properties": {
            "AliasName": {"Fn::Sub": "alias/${AWS::StackName}-vault-issuer"},
            "TargetKeyId": {"Ref": "VaultKey"}}},
        "VaultTable": {"Type": "AWS::DynamoDB::Table", "Properties": {
            "BillingMode": "PAY_PER_REQUEST",
            "AttributeDefinitions": [{"AttributeName": "code", "AttributeType": "S"},
                                     {"AttributeName": "holder", "AttributeType": "S"},
                                     {"AttributeName": "started_at", "AttributeType": "N"}],
            "KeySchema": [{"AttributeName": "code", "KeyType": "HASH"}],
            "GlobalSecondaryIndexes": [{
                "IndexName": "holder-index",
                "KeySchema": [{"AttributeName": "holder", "KeyType": "HASH"},
                              {"AttributeName": "started_at", "KeyType": "RANGE"}],
                "Projection": {"ProjectionType": "ALL"}}],
            "TimeToLiveSpecification": {"AttributeName": "expires_at", "Enabled": True}}},
        "HolderSecret": {"Type": "AWS::SecretsManager::Secret", "Properties": {
            "Description": "Wallet holder PIN + generated session-signing key",
            "GenerateSecretString": {
                "SecretStringTemplate": {"Fn::Sub": '{"pin":"${HolderPin}"}'},
                "GenerateStringKey": "session_key", "PasswordLength": 48,
                "ExcludePunctuation": True}}},
        "WalletRole": {"Type": "AWS::IAM::Role", "Properties": {
            "AssumeRolePolicyDocument": _lambda_trust(), "ManagedPolicyArns": [BASIC_EXEC],
            "Policies": [_policy("wallet", [
                {"Effect": "Allow", "Action": ["kms:Verify", "kms:GetPublicKey"],
                 "Resource": {"Fn::GetAtt": ["VaultKey", "Arn"]}},
                {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem",
                                               "dynamodb:UpdateItem", "dynamodb:Query"],
                 "Resource": [{"Fn::GetAtt": ["VaultTable", "Arn"]},
                              {"Fn::Sub": "${VaultTable.Arn}/index/*"}]},
                {"Effect": "Allow", "Action": "secretsmanager:GetSecretValue",
                 "Resource": {"Ref": "HolderSecret"}}])]}},
        "WalletFunction": {"Type": "AWS::Lambda::Function", "Properties": {
            "Description": "Tshepo demo wallet + verifier + did:web",
            "Runtime": "python3.12", "Handler": "wallet.lambda_handler", "Code": _code(),
            "Role": {"Fn::GetAtt": ["WalletRole", "Arn"]}, "Timeout": 10, "MemorySize": 256,
            "Environment": {"Variables": {"KMS_KEY_ID": {"Ref": "VaultKey"},
                                          "TABLE_NAME": {"Ref": "VaultTable"},
                                          "HOLDER_SECRET_ARN": {"Ref": "HolderSecret"},
                                          "DEMO_ACCOUNT_ALIAS": {"Ref": "DemoAccountAlias"}}}}},
        "WalletUrl": {"Type": "AWS::Lambda::Url", "Properties": {
            "TargetFunctionArn": {"Fn::GetAtt": ["WalletFunction", "Arn"]}, "AuthType": "NONE"}},
        "WalletUrlPermission": {"Type": "AWS::Lambda::Permission", "Properties": {
            "FunctionName": {"Ref": "WalletFunction"}, "Action": "lambda:InvokeFunctionUrl",
            "Principal": "*", "FunctionUrlAuthType": "NONE"}},
        "WalletUrlInvokePermission": {"Type": "AWS::Lambda::Permission", "Properties": {
            "FunctionName": {"Ref": "WalletFunction"}, "Action": "lambda:InvokeFunction",
            "Principal": "*", "InvokedViaFunctionUrl": True}},
        "VaultIssuerRole": {"Type": "AWS::IAM::Role", "Properties": {
            "AssumeRolePolicyDocument": _lambda_trust(), "ManagedPolicyArns": [BASIC_EXEC],
            "Policies": [_policy("issuer", [
                {"Effect": "Allow", "Action": ["kms:Sign", "kms:GetPublicKey"],
                 "Resource": {"Fn::GetAtt": ["VaultKey", "Arn"]}},
                {"Effect": "Allow", "Action": ["dynamodb:PutItem", "dynamodb:UpdateItem"],
                 "Resource": {"Fn::GetAtt": ["VaultTable", "Arn"]}},
                {"Effect": "Allow", "Action": "secretsmanager:GetSecretValue",
                 "Resource": {"Ref": "InvestecSecret"}}])]}},
        "VaultIssuerFunction": {"Type": "AWS::Lambda::Function", "Properties": {
            "Description": "AgentCore tool: issue SD-JWT financial credentials",
            "Runtime": "python3.12", "Handler": "issuer_tool.lambda_handler", "Code": _code(),
            "Role": {"Fn::GetAtt": ["VaultIssuerRole", "Arn"]}, "Timeout": 20, "MemorySize": 256,
            "Environment": {"Variables": {
                "KMS_KEY_ID": {"Ref": "VaultKey"}, "TABLE_NAME": {"Ref": "VaultTable"},
                "WALLET_HOST": wallet_host, "INVESTEC_SECRET_ARN": {"Ref": "InvestecSecret"},
                "INVESTEC_BASE_URL": {"Ref": "InvestecBaseUrl"},
                "DEMO_ACCOUNT_ALIAS": {"Ref": "DemoAccountAlias"}}}}},

        # --- Voice agent: Bedrock loop behind a Lex code hook ---------------------------------
        "VoiceAgentRole": {"Type": "AWS::IAM::Role", "Properties": {
            "AssumeRolePolicyDocument": _lambda_trust(), "ManagedPolicyArns": [BASIC_EXEC],
            "Policies": [_policy("agent", [
                {"Effect": "Allow",
                 "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                 "Resource": ["arn:aws:bedrock:*::foundation-model/*",
                              {"Fn::Sub": "arn:aws:bedrock:${AWS::Region}:${AWS::AccountId}:inference-profile/*"}]},
                {"Effect": "Allow", "Action": "bedrock-agentcore:InvokeGateway",
                 "Resource": iam_gateway_arn},
                {"Effect": "Allow", "Action": "dynamodb:UpdateItem",
                 "Resource": {"Fn::GetAtt": ["VaultTable", "Arn"]}}])]}},
        "VoiceAgentFunction": {"Type": "AWS::Lambda::Function", "Properties": {
            "Description": "Lex code hook: Bedrock agent calling AgentCore Gateway tools",
            "Runtime": "python3.12", "Handler": "voice_agent.lambda_handler", "Code": _code(),
            "Role": {"Fn::GetAtt": ["VoiceAgentRole", "Arn"]}, "Timeout": 25, "MemorySize": 512,
            "Environment": {"Variables": {
                "MODEL_ID": {"Ref": "ModelId"},
                "GATEWAY_URL": {"Fn::GetAtt": ["IamGateway", "GatewayUrl"]},
                "TABLE_NAME": {"Ref": "VaultTable"},
                "DEMO_ACCOUNT_ALIAS": {"Ref": "DemoAccountAlias"}}}}},
        "LexRole": {"Type": "AWS::IAM::Role", "Properties": {
            "AssumeRolePolicyDocument": _lambda_trust("lexv2.amazonaws.com"),
            "Policies": [_policy("lex", [{"Effect": "Allow", "Action": "polly:SynthesizeSpeech",
                                          "Resource": "*"}])]}},
        "AgentBot": {"Type": "AWS::Lex::Bot", "Properties": {
            "Name": {"Fn::Sub": "${AWS::StackName}-agent-bot"},
            "Description": "Routes every utterance (FallbackIntent) to the voice agent Lambda",
            "RoleArn": {"Fn::GetAtt": ["LexRole", "Arn"]},
            "DataPrivacy": {"ChildDirected": False}, "IdleSessionTTLInSeconds": 600,
            "AutoBuildBotLocales": True,
            "BotLocales": [{
                "LocaleId": "en_US", "NluConfidenceThreshold": 0.99,
                "VoiceSettings": {"VoiceId": "Joanna", "Engine": "neural"},
                "Intents": [
                    {"Name": "Unused",
                     "Description": "Lex needs one custom intent; unreachable on purpose",
                     "SampleUtterances": [{"Utterance": "zzqx placeholder utterance zzqx"}]},
                    {"Name": "FallbackIntent", "ParentIntentSignature": "AMAZON.FallbackIntent",
                     "FulfillmentCodeHook": {"Enabled": True}},
                ]}]}},
        "AgentBotVersion": {"Type": "AWS::Lex::BotVersion", "Properties": {
            "BotId": {"Ref": "AgentBot"},
            "BotVersionLocaleSpecification": [{"LocaleId": "en_US", "BotVersionLocaleDetails": {
                "SourceBotVersion": "DRAFT"}}]}},
        "AgentBotAlias": {"Type": "AWS::Lex::BotAlias", "Properties": {
            "BotId": {"Ref": "AgentBot"}, "BotAliasName": "live",
            "BotVersion": {"Fn::GetAtt": ["AgentBotVersion", "BotVersion"]},
            "BotAliasLocaleSettings": [{"LocaleId": "en_US", "BotAliasLocaleSetting": {
                "Enabled": True, "CodeHookSpecification": {"LambdaCodeHook": {
                    "LambdaArn": {"Fn::GetAtt": ["VoiceAgentFunction", "Arn"]},
                    "CodeHookInterfaceVersion": "1.0"}}}}]}},
        "VoiceAgentLexPermission": {"Type": "AWS::Lambda::Permission", "Properties": {
            "FunctionName": {"Ref": "VoiceAgentFunction"}, "Action": "lambda:InvokeFunction",
            "Principal": "lexv2.amazonaws.com",
            "SourceArn": {"Fn::GetAtt": ["AgentBotAlias", "Arn"]}}},

        # --- Amazon Connect (only when ConnectInstanceArn is set) -----------------------------
        "ConnectBotAssociation": {"Type": "AWS::Connect::IntegrationAssociation",
                                  "Condition": "HasConnect", "Properties": {
            "InstanceId": {"Ref": "ConnectInstanceArn"}, "IntegrationType": "LEX_BOT",
            "IntegrationArn": {"Fn::GetAtt": ["AgentBotAlias", "Arn"]}}},
        "VoiceFlow": {"Type": "AWS::Connect::ContactFlow", "Condition": "HasConnect",
                      "DependsOn": "ConnectBotAssociation", "Properties": {
            "InstanceArn": {"Ref": "ConnectInstanceArn"},
            "Name": {"Fn::Sub": "${AWS::StackName} voice agent"},
            "Description": "Lex + Bedrock voice agent with AgentCore tools; escalates on Tool=Escalate",
            "Type": "CONTACT_FLOW",
            "Content": {"Fn::Sub": json.dumps(flow_content())}}},
    }
    outputs = {
        "IamGatewayUrl": {"Value": {"Fn::GetAtt": ["IamGateway", "GatewayUrl"]}},
        "WalletUrl": {"Value": {"Fn::GetAtt": ["WalletUrl", "FunctionUrl"]}},
        "VoiceAgentFunctionName": {"Value": {"Ref": "VoiceAgentFunction"}},
        "AgentBotAliasArn": {"Value": {"Fn::GetAtt": ["AgentBotAlias", "Arn"]}},
        "VoiceFlowArn": {"Condition": "HasConnect",
                         "Value": {"Fn::GetAtt": ["VoiceFlow", "ContactFlowArn"]}},
    }
    return params, conditions, r, outputs


def template():
    tools = json.loads((GATEWAY_DIR / "tool-schema.json").read_text())
    params = {
        name: {"Type": "String", "NoEcho": True, "Default": "REPLACE_ME"}
        for name in INVESTEC_PARAMS
    }
    params.update(
        {
            "InvestecBaseUrl": {"Type": "String", "Default": "https://openapisandbox.investec.com"},
            "DemoAccountAlias": {"Type": "String", "Default": "DEMO-1042"},
            "ConnectInstanceUrl": {
                "Type": "String",
                "Description": "e.g. https://my-instance.my.connect.aws (no trailing slash)",
            },
            "ConnectIntegrationId": {
                "Type": "String",
                "Description": "Integration identifier typed into Connect (permanent)",
            },
            "ArtifactBucket": {"Type": "String"},
            "ArtifactKey": {"Type": "String"},
        }
    )

    resources = {
        "InvestecSecret": {
            "Type": "AWS::SecretsManager::Secret",
            "Properties": {
                "Description": "Investec Open API sandbox credentials",
                "SecretString": {
                    "Fn::Sub": '{"client_id":"${InvestecClientId}",'
                    '"client_secret":"${InvestecClientSecret}",'
                    '"api_key":"${InvestecApiKey}"}'
                },
            },
        },
        "LambdaRole": {
            "Type": "AWS::IAM::Role",
            "Properties": {
                "AssumeRolePolicyDocument": {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {"Service": "lambda.amazonaws.com"},
                            "Action": "sts:AssumeRole",
                        }
                    ],
                },
                "ManagedPolicyArns": [
                    "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
                ],
                "Policies": [
                    {
                        "PolicyName": "read-investec-secret",
                        "PolicyDocument": {
                            "Version": "2012-10-17",
                            "Statement": [
                                {
                                    "Effect": "Allow",
                                    "Action": "secretsmanager:GetSecretValue",
                                    "Resource": {"Ref": "InvestecSecret"},
                                }
                            ],
                        },
                    }
                ],
            },
        },
        "SnapshotFunction": {
            "Type": "AWS::Lambda::Function",
            "Properties": {
                "Runtime": "python3.12",
                "Handler": "lambda_function.lambda_handler",
                "Role": {"Fn::GetAtt": ["LambdaRole", "Arn"]},
                "Code": {"S3Bucket": {"Ref": "ArtifactBucket"}, "S3Key": {"Ref": "ArtifactKey"}},
                "Timeout": 15,
                "MemorySize": 256,
                # Secret values are NOT placed here: env vars are readable in plaintext.
                "Environment": {
                    "Variables": {
                        "INVESTEC_SECRET_ARN": {"Ref": "InvestecSecret"},
                        "INVESTEC_BASE_URL": {"Ref": "InvestecBaseUrl"},
                        "DEMO_ACCOUNT_ALIAS": {"Ref": "DemoAccountAlias"},
                    }
                },
            },
        },
        "GatewayRole": {
            "Type": "AWS::IAM::Role",
            "Properties": {
                "AssumeRolePolicyDocument": {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
                            "Action": "sts:AssumeRole",
                            "Condition": {
                                "StringEquals": {"aws:SourceAccount": {"Ref": "AWS::AccountId"}}
                            },
                        }
                    ],
                },
                "Policies": [
                    {
                        "PolicyName": "invoke-snapshot-lambda",
                        "PolicyDocument": {
                            "Version": "2012-10-17",
                            "Statement": [
                                {
                                    "Effect": "Allow",
                                    "Action": "lambda:InvokeFunction",
                                    "Resource": [
                                        {"Fn::GetAtt": ["SnapshotFunction", "Arn"]},
                                        {"Fn::GetAtt": ["VaultIssuerFunction", "Arn"]},
                                    ],
                                }
                            ],
                        },
                    }
                ],
            },
        },
        # Property names checked against the AWS::BedrockAgentCore::Gateway registry schema
        # bundled with cfn-lint (which also lists the type for eu-west-2). Re-check with:
        #   aws cloudformation describe-type --type RESOURCE \
        #     --type-name AWS::BedrockAgentCore::Gateway
        "Gateway": {
            "Type": "AWS::BedrockAgentCore::Gateway",
            "Properties": {
                "Name": GATEWAY_NAME,
                "RoleArn": {"Fn::GetAtt": ["GatewayRole", "Arn"]},
                "ProtocolType": "MCP",
                # Connect needs a 2025 MCP version; cannot be changed after creation.
                "ProtocolConfiguration": {"Mcp": {"SupportedVersions": ["2025-03-26"]}},
                "AuthorizerType": "CUSTOM_JWT",
                "AuthorizerConfiguration": {
                    "CustomJWTAuthorizer": {
                        "DiscoveryUrl": {
                            "Fn::Sub": "${ConnectInstanceUrl}/.well-known/openid-configuration"
                        },
                        "AllowedAudience": [{"Ref": "ConnectIntegrationId"}],
                    }
                },
                "ExceptionLevel": "DEBUG",
            },
        },
        "GatewayTarget": {
            "Type": "AWS::BedrockAgentCore::GatewayTarget",
            "Properties": {
                "Name": TARGET_NAME,
                "GatewayIdentifier": {"Fn::GetAtt": ["Gateway", "GatewayIdentifier"]},
                "TargetConfiguration": {
                    "Mcp": {
                        "Lambda": {
                            "LambdaArn": {"Fn::GetAtt": ["SnapshotFunction", "Arn"]},
                            "ToolSchema": {"InlinePayload": to_cfn_schema(tools)},
                        }
                    }
                },
                "CredentialProviderConfigurations": [
                    {"CredentialProviderType": "GATEWAY_IAM_ROLE"}
                ],
            },
        },
    }

    extra_params, conditions, extra_resources, extra_outputs = _voice_and_vault(tools)
    params.update(extra_params)
    resources.update(extra_resources)
    return {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": "Investec voice MVP: Connect + Lex voice agent (Bedrock) calling tools on "
                       "AgentCore Gateway, plus a KMS-signed verifiable credential vault",
        "Parameters": params,
        "Conditions": conditions,
        "Resources": resources,
        "Outputs": {
            "GatewayUrl": {"Value": {"Fn::GetAtt": ["Gateway", "GatewayUrl"]}},
            "GatewayId": {"Value": {"Fn::GetAtt": ["Gateway", "GatewayIdentifier"]}},
            "FunctionName": {"Value": {"Ref": "SnapshotFunction"}},
            "SecretArn": {"Value": {"Ref": "InvestecSecret"}},
            **extra_outputs,
        },
    }


def synth():
    BUILD.mkdir(exist_ok=True)
    path = BUILD / "template.json"
    path.write_text(json.dumps(template(), indent=2))
    print(f"wrote {path.relative_to(ROOT)}")
    return path


def package():
    BUILD.mkdir(exist_ok=True)
    path = BUILD / "lambda.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for src in LAMBDA_FILES:
            info = zipfile.ZipInfo(src.name, date_time=(2020, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, src.read_bytes())
    print(f"wrote {path.relative_to(ROOT)}")
    return path


def _warn_region(region):
    print(
        f"[warn] Region {region}: AWS docs disagree on AgentCore control-plane availability in "
        "eu-west-2. If the gateway fails to create, use eu-central-1 (eu-west-1 lacks Connect "
        "AI agents).",
        file=sys.stderr,
    )


def deploy(args):
    import boto3
    from botocore.exceptions import ClientError

    region = _region()
    _warn_region(region)
    zip_path = package()
    template_path = synth()

    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()[:12]
    key = f"{STACK_NAME}/lambda-{digest}.zip"

    s3 = boto3.client("s3", region_name=region)
    try:
        s3.head_bucket(Bucket=args.artifact_bucket)
    except ClientError:
        print(f"creating bucket {args.artifact_bucket}")
        s3.create_bucket(
            Bucket=args.artifact_bucket,
            CreateBucketConfiguration={"LocationConstraint": region},
        )
    s3.upload_file(str(zip_path), args.artifact_bucket, key)

    params = []
    for cfn_name, env_name in INVESTEC_PARAMS.items():
        value = os.environ.get(env_name) or "REPLACE_ME"
        if value == "REPLACE_ME":
            print(f"[warn] {env_name} not set; deploying placeholder", file=sys.stderr)
        params.append({"ParameterKey": cfn_name, "ParameterValue": value})
    params += [
        {"ParameterKey": "InvestecBaseUrl",
         "ParameterValue": os.environ.get("INVESTEC_BASE_URL", "https://openapisandbox.investec.com")},
        {"ParameterKey": "DemoAccountAlias",
         "ParameterValue": os.environ.get("DEMO_ACCOUNT_ALIAS", "DEMO-1042")},
        {"ParameterKey": "ConnectInstanceUrl",
         "ParameterValue": args.connect_instance_url.rstrip("/")},
        {"ParameterKey": "ConnectIntegrationId", "ParameterValue": args.connect_integration_id},
        {"ParameterKey": "ArtifactBucket", "ParameterValue": args.artifact_bucket},
        {"ParameterKey": "ArtifactKey", "ParameterValue": key},
        {"ParameterKey": "ModelId", "ParameterValue": args.model_id},
        {"ParameterKey": "HolderPin", "ParameterValue": os.environ.get("HOLDER_PIN") or "REPLACE_ME"},
        {"ParameterKey": "ConnectInstanceArn", "ParameterValue": args.connect_instance_arn or ""},
        {"ParameterKey": "EscalationQueueArn", "ParameterValue": args.escalation_queue_arn or ""},
    ]

    cfn = boto3.client("cloudformation", region_name=region)
    kwargs = dict(
        StackName=STACK_NAME,
        TemplateBody=template_path.read_text(),
        Parameters=params,
        Capabilities=["CAPABILITY_NAMED_IAM"],
    )
    try:
        cfn.describe_stacks(StackName=STACK_NAME)
        exists = True
    except ClientError:
        exists = False

    try:
        if exists:
            cfn.update_stack(**kwargs)
            waiter = cfn.get_waiter("stack_update_complete")
        else:
            cfn.create_stack(**kwargs)
            waiter = cfn.get_waiter("stack_create_complete")
    except ClientError as e:
        if "No updates are to be performed" in str(e):
            print("stack is up to date")
            return outputs()
        raise
    print(f"waiting for stack {STACK_NAME} ...")
    waiter.wait(StackName=STACK_NAME)
    return outputs()


def outputs():
    import boto3

    cfn = boto3.client("cloudformation", region_name=_region())
    stack = cfn.describe_stacks(StackName=STACK_NAME)["Stacks"][0]
    for o in stack.get("Outputs", []):
        print(f"{o['OutputKey']}: {o['OutputValue']}")


def attach_number(phone_number_id):
    """CloudFormation can't associate an existing number with a flow, so do it via the API."""
    import boto3

    region = _region()
    cfn = boto3.client("cloudformation", region_name=region)
    out = {o["OutputKey"]: o["OutputValue"]
           for o in cfn.describe_stacks(StackName=STACK_NAME)["Stacks"][0].get("Outputs", [])}
    flow_arn = out.get("VoiceFlowArn")
    if not flow_arn:
        sys.exit("stack has no VoiceFlowArn output; deploy with --connect-instance-arn first")
    instance_id = flow_arn.split("instance/")[1].split("/")[0]
    boto3.client("connect", region_name=region).associate_phone_number_contact_flow(
        PhoneNumberId=phone_number_id, InstanceId=instance_id, ContactFlowId=flow_arn.rsplit("/", 1)[-1])
    print(f"phone number {phone_number_id} -> {flow_arn}")


def main(argv=None):
    _load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("synth")
    sub.add_parser("package")
    d = sub.add_parser("deploy")
    d.add_argument("--artifact-bucket", required=True)
    d.add_argument("--connect-instance-url", required=True)
    d.add_argument("--connect-integration-id", required=True)
    d.add_argument("--connect-instance-arn", default="",
                   help="creates the Lex bot association and contact flow when set")
    d.add_argument("--escalation-queue-arn", default="", help="queue for banker escalation")
    d.add_argument("--model-id", default=DEFAULT_MODEL_ID)
    a = sub.add_parser("attach-number", help="point a claimed phone number at the stack's flow")
    a.add_argument("--phone-number-id", required=True)
    sub.add_parser("outputs")
    args = parser.parse_args(argv)

    if args.cmd == "synth":
        synth()
    elif args.cmd == "package":
        package()
    elif args.cmd == "deploy":
        deploy(args)
    elif args.cmd == "outputs":
        outputs()
    elif args.cmd == "attach-number":
        attach_number(args.phone_number_id)


if __name__ == "__main__":
    main()
