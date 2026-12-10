#!/usr/bin/env python3
"""Deploy the credential vault (idempotent, boto3).

Creates/updates:
  - KMS key  alias/investec-vault-issuer  (ECC_NIST_P256, SIGN_VERIFY)
  - DynamoDB table investec-vault-credentials (code PK, TTL on expires_at)
  - Lambda investec-vault-issuer  -> AgentCore Gateway target "vault" on the IAM gateway
  - Lambda investec-vault-wallet  -> public function URL (wallet + verifier + did:web)

Usage: python vault/deploy_vault.py --gateway-id <IAM gateway id>
Requires the investec-voice-mvp stack (for the Investec secret and gateway role).
"""

import argparse
import io
import json
import time
import zipfile
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
REGION = "eu-west-2"
STACK = "investec-voice-mvp"
KEY_ALIAS = "alias/investec-vault-issuer"
TABLE = "investec-vault-credentials"
ISSUER_FN = "investec-vault-issuer"
WALLET_FN = "investec-vault-wallet"

ISSUER_SCHEMA = [{
    "name": "issue_financial_credential",
    "description": "Issue a bank-attested verifiable credential (SD-JWT) proving financial claims "
                   "about the caller's demo Investec account, without revealing amounts. Returns a "
                   "wallet code to read out to the caller. Claim types: BALANCE (available balance "
                   ">= threshold rand), INFLOW (average monthly inflow >= threshold rand), SALARY "
                   "(at least threshold months with a credit >= R20,000), NO_OVERDRAFT.",
    "inputSchema": {"type": "object", "properties": {
        "account_alias": {"type": "string", "description": "Demo account alias. Use DEMO-1042."},
        "claims": {"type": "array", "description": "Claims to certify.", "items": {
            "type": "object", "properties": {
                "type": {"type": "string", "description": "BALANCE, INFLOW, SALARY or NO_OVERDRAFT"},
                "threshold": {"type": "number", "description": "Threshold; omit for the default."}},
            "required": ["type"]}},
        "purpose": {"type": "string", "description": "Optional purpose, e.g. rental application."}},
        "required": ["account_alias", "claims"]},
}]

s = boto3.session.Session(region_name=REGION)
iam, lam, kms, ddb = s.client("iam"), s.client("lambda"), s.client("kms"), s.client("dynamodb")
cfn, ac = s.client("cloudformation"), s.client("bedrock-agentcore-control")
ACCOUNT = s.client("sts").get_caller_identity()["Account"]


def stack_resources():
    return {r["LogicalResourceId"]: r["PhysicalResourceId"]
            for r in cfn.describe_stack_resources(StackName=STACK)["StackResources"]}


def ensure_key():
    try:
        return kms.describe_key(KeyId=KEY_ALIAS)["KeyMetadata"]["Arn"]
    except kms.exceptions.NotFoundException:
        arn = kms.create_key(KeySpec="ECC_NIST_P256", KeyUsage="SIGN_VERIFY",
                             Description="Tshepo/Investec demo credential issuer (ES256)")["KeyMetadata"]["Arn"]
        kms.create_alias(AliasName=KEY_ALIAS, TargetKeyId=arn)
        return arn


def ensure_table():
    try:
        ddb.describe_table(TableName=TABLE)
    except ddb.exceptions.ResourceNotFoundException:
        ddb.create_table(TableName=TABLE, BillingMode="PAY_PER_REQUEST",
                         AttributeDefinitions=[{"AttributeName": "code", "AttributeType": "S"}],
                         KeySchema=[{"AttributeName": "code", "KeyType": "HASH"}])
        ddb.get_waiter("table_exists").wait(TableName=TABLE)
        ddb.update_time_to_live(TableName=TABLE, TimeToLiveSpecification={
            "Enabled": True, "AttributeName": "expires_at"})
    return f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/{TABLE}"


def ensure_role(name, statements):
    trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                                     "Principal": {"Service": "lambda.amazonaws.com"}}]}
    try:
        arn = iam.create_role(RoleName=name, AssumeRolePolicyDocument=json.dumps(trust))["Role"]["Arn"]
        new = True
    except iam.exceptions.EntityAlreadyExistsException:
        arn, new = iam.get_role(RoleName=name)["Role"]["Arn"], False
    iam.attach_role_policy(RoleName=name,
                           PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")
    iam.put_role_policy(RoleName=name, PolicyName="vault",
                        PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}))
    if new:
        time.sleep(10)
    return arn


def zip_files(paths):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            z.write(p, Path(p).name)
    return buf.getvalue()


def ensure_function(name, role, handler, code, env, timeout):
    try:
        lam.update_function_code(FunctionName=name, ZipFile=code)
        lam.get_waiter("function_updated_v2").wait(FunctionName=name)
        lam.update_function_configuration(FunctionName=name, Environment={"Variables": env},
                                          Timeout=timeout, Role=role, Handler=handler)
    except lam.exceptions.ResourceNotFoundException:
        lam.create_function(FunctionName=name, Runtime="python3.12", Role=role, Handler=handler,
                            Code={"ZipFile": code}, Timeout=timeout, MemorySize=256,
                            Environment={"Variables": env})
    lam.get_waiter("function_active_v2").wait(FunctionName=name)
    lam.get_waiter("function_updated_v2").wait(FunctionName=name)
    return lam.get_function(FunctionName=name)["Configuration"]["FunctionArn"]


def ensure_url(name):
    try:
        url = lam.get_function_url_config(FunctionName=name)["FunctionUrl"]
    except lam.exceptions.ResourceNotFoundException:
        url = lam.create_function_url_config(FunctionName=name, AuthType="NONE")["FunctionUrl"]
    for sid, action, extra in (("public-url", "lambda:InvokeFunctionUrl", {"FunctionUrlAuthType": "NONE"}),
                               ("public-url-invoke", "lambda:InvokeFunction", {"InvokedViaFunctionUrl": True})):
        try:
            lam.add_permission(FunctionName=name, StatementId=sid, Action=action, Principal="*", **extra)
        except lam.exceptions.ResourceConflictException:
            pass
    return url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway-id", required=True, help="IAM-auth AgentCore gateway id")
    args = ap.parse_args()

    res = stack_resources()
    secret_arn = res["InvestecSecret"]
    key_arn = ensure_key()
    table_arn = ensure_table()
    print("kms", key_arn, "\ntable", table_arn)

    wallet_role = ensure_role(WALLET_FN + "-role", [
        {"Effect": "Allow", "Action": ["kms:Verify", "kms:GetPublicKey"], "Resource": key_arn},
        {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem"], "Resource": table_arn}])
    v = ROOT / "vault"
    base_env = {"KMS_KEY_ID": key_arn, "TABLE_NAME": TABLE, "WALLET_HOST": "pending"}
    ensure_function(WALLET_FN, wallet_role, "wallet.lambda_handler",
                    zip_files([v / "wallet.py", v / "common.py", v / "sdjwt.py"]), base_env, 10)
    url = ensure_url(WALLET_FN)
    host = url.split("//", 1)[1].rstrip("/")
    env = dict(base_env, WALLET_HOST=host)
    ensure_function(WALLET_FN, wallet_role, "wallet.lambda_handler",
                    zip_files([v / "wallet.py", v / "common.py", v / "sdjwt.py"]), env, 10)
    print("wallet", url)

    issuer_role = ensure_role(ISSUER_FN + "-role", [
        {"Effect": "Allow", "Action": ["kms:Sign", "kms:GetPublicKey"], "Resource": key_arn},
        {"Effect": "Allow", "Action": ["dynamodb:PutItem"], "Resource": table_arn},
        {"Effect": "Allow", "Action": ["secretsmanager:GetSecretValue"], "Resource": secret_arn}])
    g = ROOT / "gateway"
    issuer_arn = ensure_function(
        ISSUER_FN, issuer_role, "issuer_tool.lambda_handler",
        zip_files([v / "issuer_tool.py", v / "common.py", v / "sdjwt.py", v / "predicates.py",
                   g / "investec_client.py", g / "banking_snapshot.py"]),
        dict(env, INVESTEC_SECRET_ARN=secret_arn), 20)
    print("issuer", issuer_arn)

    gw_role = res["GatewayRole"]
    iam.put_role_policy(RoleName=gw_role, PolicyName="invoke-vault-issuer", PolicyDocument=json.dumps({
        "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "lambda:InvokeFunction",
                                                "Resource": issuer_arn}]}))
    targets = {t["name"]: t["targetId"] for t in ac.list_gateway_targets(gatewayIdentifier=args.gateway_id)["items"]}
    cfg = {"mcp": {"lambda": {"lambdaArn": issuer_arn, "toolSchema": {"inlinePayload": ISSUER_SCHEMA}}}}
    creds = [{"credentialProviderType": "GATEWAY_IAM_ROLE"}]
    if "vault" in targets:
        ac.update_gateway_target(gatewayIdentifier=args.gateway_id, targetId=targets["vault"], name="vault",
                                 targetConfiguration=cfg, credentialProviderConfigurations=creds)
        tid = targets["vault"]
    else:
        for attempt in range(10):  # the gateway role's new invoke permission takes time to propagate
            try:
                tid = ac.create_gateway_target(gatewayIdentifier=args.gateway_id, name="vault",
                                               targetConfiguration=cfg,
                                               credentialProviderConfigurations=creds)["targetId"]
                break
            except ac.exceptions.ValidationException as e:
                if "lacks permission" not in str(e) or attempt == 9:
                    raise
                time.sleep(6)
    for _ in range(60):
        st = ac.get_gateway_target(gatewayIdentifier=args.gateway_id, targetId=tid)["status"]
        if st in ("READY", "FAILED"):
            break
        time.sleep(3)
    print("gateway target vault", st)


if __name__ == "__main__":
    main()
