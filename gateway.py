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
LAMBDA_FILES = ["investec_client.py", "banking_snapshot.py", "lambda_function.py"]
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
                                    "Resource": {"Fn::GetAtt": ["SnapshotFunction", "Arn"]},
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

    return {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": "Investec voice MVP: Lambda tool behind AgentCore Gateway for Amazon Connect",
        "Parameters": params,
        "Resources": resources,
        "Outputs": {
            "GatewayUrl": {"Value": {"Fn::GetAtt": ["Gateway", "GatewayUrl"]}},
            "GatewayId": {"Value": {"Fn::GetAtt": ["Gateway", "GatewayIdentifier"]}},
            "FunctionName": {"Value": {"Ref": "SnapshotFunction"}},
            "SecretArn": {"Value": {"Ref": "InvestecSecret"}},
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
        for name in LAMBDA_FILES:
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, (GATEWAY_DIR / name).read_bytes())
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


if __name__ == "__main__":
    main()
