# /// script
# requires-python = ">=3.13"
# dependencies = ["boto3[crt]>=1.42.0,<2"]
# ///
"""Codespaces entry point. Send only the generated template to CloudFormation."""

import argparse
import json
import re
import sys
import uuid
from contextlib import closing
from pathlib import Path

import index

REGION = index.REGION
WAIT = {"Delay": 5, "MaxAttempts": 60}


def template(owner, bucket, key, version, stack_arn):
    index.check_target(owner, bucket, key, stack_arn)
    index.check_version(version)
    env = {"OWNER": owner, "BUCKET": bucket, "KEY": key, "VERSION": version, "STACK_ARN": stack_arn}
    index.require(len(json.dumps(env).encode()) < 4096)
    policy = [
        {"Effect": "Allow", "Action": "s3:GetObjectVersion",
         "Resource": f"arn:aws:s3:::{bucket}/{key}",
         "Condition": {"StringEquals": {"s3:VersionId": version, "s3:ResourceAccount": owner}}},
        {"Effect": "Allow", "Action": ["cloudformation:DescribeStacks", "cloudformation:ListStackResources"],
         "Resource": stack_arn},
        {"Effect": "Allow", "Action": "bedrock:InvokeModel", "Resource": [
            f"arn:aws:bedrock:{REGION}::foundation-model/{index.MODEL}",
            f"arn:aws:bedrock:{REGION}:{owner}:project/default"]},
    ]
    role = {
        "AssumeRolePolicyDocument": {"Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"},
             "Action": "sts:AssumeRole"}]},
        "Policies": [{"PolicyName": "Inventory", "PolicyDocument": {
            "Version": "2012-10-17", "Statement": policy}}],
    }
    function = {
        "Runtime": "python3.13", "Handler": "index.handler", "Timeout": 120, "MemorySize": 256,
        "Role": {"Fn::GetAtt": ["Role", "Arn"]}, "Environment": {"Variables": env},
        "Code": {"ZipFile": Path(__file__).with_name("index.py").read_text(encoding="utf-8")},
    }
    document = {
        "Resources": {
            "Role": {"Type": "AWS::IAM::Role", "Properties": role},
            "Probe": {"Type": "AWS::Lambda::Function", "Properties": function},
        },
        "Outputs": {"FunctionArn": {"Value": {"Fn::GetAtt": ["Probe", "Arn"]}}},
    }
    index.require(len(json.dumps(document).encode()) < 32 * 1024)
    return document


def describe(cf, name):
    response = cf.describe_stacks(StackName=name)
    index.require("NextToken" not in response)
    stack, = response["Stacks"]
    return stack


def outputs(stack):
    return index.unique((x["OutputKey"], x["OutputValue"]) for x in stack["Outputs"])


def bind(cf, s3, owner):
    publisher = describe(cf, "StackDescription")
    prefix = f"arn:aws:cloudformation:{REGION}:{owner}:stack/"
    index.require(publisher["StackId"].startswith(prefix + "StackDescription/")
                  and publisher["StackStatus"] in index.STABLE)
    output = outputs(publisher)
    selected, = [p["ParameterValue"] for p in publisher["Parameters"] if p["ParameterKey"] == "ObservedStack"]
    bucket, key = output["DescriptorBucket"], output["DescriptorKey"]
    stack = prefix + selected
    index.check_target(owner, bucket, key, stack)
    index.require(output["DescriptorObjectArn"] == f"arn:aws:s3:::{bucket}/{key}")
    head = s3.head_object(Bucket=bucket, Key=key, ExpectedBucketOwner=owner)
    index.require(0 < head["ContentLength"] <= index.MAX_BYTES)
    index.check_version(head["VersionId"])
    return owner, bucket, key, head["VersionId"], stack


def invoke(function, route):
    payload = b'{"mode":"route"}' if route else b"{}"
    response = index.client("lambda", timeout=135).invoke(
        FunctionName=function, InvocationType="RequestResponse", Payload=payload)
    with closing(response["Payload"]) as stream:
        index.require(response["StatusCode"] == 200 and "FunctionError" not in response)
        raw = stream.read(16385)
        index.require(len(raw) <= 16384)
    result = json.loads(raw, object_pairs_hook=index.unique)
    index.require(result["status"] in ("complete", "unresolved"))
    return result


def run(owner, *, route=False):
    stage, cleanup = "account", "not-started"
    stack_id = None
    try:
        index.require(re.fullmatch(r"[0-9]{12}", owner))
        index.require(index.client("sts").get_caller_identity()["Account"] == owner)
        stage = "binding"
        cf = index.client("cloudformation")
        source = bind(cf, index.client("s3"), owner)
        body = json.dumps(template(*source))
        name = "InventoryLab-" + uuid.uuid4().hex
        tag = {"Key": "InventoryLabRun", "Value": uuid.uuid4().hex}
        prefix = f"arn:aws:cloudformation:{REGION}:{owner}:stack/{name}/"
        print(f"InventoryLabRun={tag['Value']}", file=sys.stderr, flush=True)
        stage, cleanup = "create", "unconfirmed"
        created = cf.create_stack(
            StackName=name, TemplateBody=body, Capabilities=["CAPABILITY_IAM"],
            Tags=[tag], ClientRequestToken=tag["Value"], TimeoutInMinutes=5, OnFailure="DELETE")
        index.require(created["StackId"].startswith(prefix))
        stack_id = created["StackId"]
        cf.get_waiter("stack_create_complete").wait(StackName=stack_id, WaiterConfig=WAIT)
        stage = "deployment"
        deployed = describe(cf, stack_id)
        index.require(deployed["StackId"] == stack_id and deployed["StackStatus"] == "CREATE_COMPLETE"
                      and tag in deployed["Tags"])
        function = outputs(deployed)["FunctionArn"]
        index.require(function.startswith(f"arn:aws:lambda:{REGION}:{owner}:function:"))
        stage = "invocation"
        result = invoke(function, route)
    except (Exception, KeyboardInterrupt):
        result = {"status": "unresolved", "stage": stage}
    finally:
        if cleanup == "unconfirmed":
            try:
                if stack_id is None:
                    # Create may have succeeded even if the response was lost.
                    candidate = describe(cf, name)
                    index.require(tag in candidate["Tags"] and candidate["StackId"].startswith(prefix))
                    stack_id = candidate["StackId"]
                cf.delete_stack(StackName=stack_id)
                cf.get_waiter("stack_delete_complete").wait(StackName=stack_id, WaiterConfig=WAIT)
                cleanup = "deleted"
            except (Exception, KeyboardInterrupt):
                cleanup = "unconfirmed"
    return {**result, "cleanup": cleanup}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", required=True, help="Expected AWS account number")
    parser.add_argument("--route", action="store_true", help="Ask only for the source, then count in code")
    args = parser.parse_args()
    result = run(args.account, route=args.route)
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["status"] == "complete" and result["cleanup"] == "deleted" else 1


if __name__ == "__main__":
    sys.exit(main())
