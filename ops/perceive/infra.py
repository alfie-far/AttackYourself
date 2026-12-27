"""Generate operator-owned access and wiring stacks, plus the GitHub runtime stack."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "AttackYourselfPerceive"
JOURNAL = "AttackYourselfObservations"
FEED = "AttackYourselfObservationFeed"
REGION = "ap-southeast-2"
OWNER = "610034861450"
PREFIX = f"{REGION}:{OWNER}:"
STACK = f"arn:aws:cloudformation:{PREFIX}stack/{BASE}Runtime/*"
IAM = f"arn:aws:iam::{OWNER}:role/"
LAMBDA = f"arn:aws:lambda:{PREFIX}function:"
DDB = f"arn:aws:dynamodb:{PREFIX}table/"
QUEUE = f"arn:aws:sqs:{PREFIX}{BASE}Failures"
FUNCTIONS = {"Collector": "collector.py", "Reader": "readers.py"}


def resource(kind, **props):
    return {"Type": "AWS::" + kind, "Properties": props}


def allow(actions, resources, **conditions):
    grant = {"Effect": "Allow", "Action": actions.split(), "Resource": resources}
    if conditions:
        grant["Condition"] = conditions
    return grant


def policy(entries):
    return {"Version": "2012-10-17", "Statement": entries}


def execution(which, grants):
    trust = policy([{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"},
                     "Action": "sts:AssumeRole"}])
    logs = f"arn:aws:logs:{PREFIX}log-group:/aws/lambda/{BASE}{which}:*"
    return role(which, trust, grants + [allow("logs:CreateLogStream logs:PutLogEvents", logs),
                                        allow("sqs:SendMessage", QUEUE)])


def role(which, trust, grants):
    return resource("IAM::Role", RoleName=BASE + which, AssumeRolePolicyDocument=trust,
                    Policies=[{"PolicyName": which, "PolicyDocument": policy(grants)}])


def table(name, *keys):
    data = resource("DynamoDB::Table", TableName=name, BillingMode="PAY_PER_REQUEST",
                    KeySchema=[{"AttributeName": k, "KeyType": t} for k, t in zip(keys, ["HASH", "RANGE"])],
                    AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in keys],
                    TimeToLiveSpecification={"AttributeName": "expires", "Enabled": True},
                    SSESpecification={"SSEEnabled": True})
    if name == JOURNAL:
        data["Properties"]["StreamSpecification"] = {"StreamViewType": "NEW_IMAGE"}
    data.update(DeletionPolicy="Retain", UpdateReplacePolicy="Retain")
    return data


def deployed_role():
    doc = json.loads((ROOT / "ops/observer/github-role.json").read_text())
    trust = doc["Resources"]["ObserverRole"]["Properties"]["AssumeRolePolicyDocument"]
    statement = trust["Statement"][0]
    issuer = "token.actions.githubusercontent.com"
    statement["Principal"]["Federated"] = f"arn:aws:iam::{OWNER}:oidc-provider/{issuer}"
    statement["Condition"]["StringEquals"][issuer + ":job_workflow_ref"] = (
        "alfie-far/AttackYourself/.github/workflows/deploy-perceive.yml@refs/heads/main")
    return role("Deploy", trust, [
        allow("cloudformation:CreateStack cloudformation:UpdateStack cloudformation:DescribeStacks "
              "cloudformation:DescribeStackEvents cloudformation:DescribeStackResources", STACK),
        allow("lambda:CreateFunction lambda:GetFunction lambda:GetFunctionConfiguration lambda:ListTags "
              "lambda:UpdateFunctionCode lambda:UpdateFunctionConfiguration lambda:TagResource "
              "lambda:UntagResource lambda:InvokeFunction lambda:DeleteFunction",
              [LAMBDA + BASE + name for name in FUNCTIONS]),
        allow("iam:PassRole", [IAM + BASE + name for name in FUNCTIONS],
              StringEquals={"iam:PassedToService": "lambda.amazonaws.com"})])


def access():
    params = {"Observed": "arn:aws:cloudformation:" + PREFIX + "stack/[A-Za-z0-9-]+/[a-f0-9-]{36}",
              "Bucket": "[a-z0-9.-]{3,63}", "ObjectKey": "stack-descriptions/[A-Za-z0-9/-]+/environment[.]json"}
    resources = {
        "Journal": table(JOURNAL, "id"),
        "Feed": table(FEED, "channel", "position"),
        "Failures": resource("SQS::Queue", QueueName=BASE + "Failures", SqsManagedSseEnabled=True,
                             MessageRetentionPeriod=1209600),
        "CollectorRole": execution("Collector", [
            allow("cloudformation:DescribeStackEvents", {"Ref": "Observed"}),
            allow("s3:ListBucketVersions", {"Fn::Sub": "arn:aws:s3:::${Bucket}"},
                  StringEquals={"s3:prefix": {"Ref": "ObjectKey"}}),
            allow("s3:GetObjectVersion", {"Fn::Sub": "arn:aws:s3:::${Bucket}/${ObjectKey}"}),
            allow("cloudtrail:LookupEvents", "*", StringEquals={"aws:RequestedRegion": REGION}),
            allow("dynamodb:PutItem dynamodb:GetItem dynamodb:DescribeTable", DDB + JOURNAL)]),
        "ReaderRole": execution("Reader", [
            allow("dynamodb:DescribeStream dynamodb:GetRecords dynamodb:GetShardIterator dynamodb:ListStreams",
                  DDB + JOURNAL + "/stream/*"),
            allow("dynamodb:PutItem dynamodb:DescribeTable", DDB + FEED)]),
        "GithubRole": deployed_role()}
    for which in FUNCTIONS:
        resources[which + "Logs"] = resource("Logs::LogGroup", LogGroupName="/aws/lambda/" + BASE + which,
                                              RetentionInDays=14)
    outputs = {k: {"Value": {"Ref": k}, "Export": {"Name": BASE + k}} for k in params}
    outputs["Stream"] = {"Value": {"Fn::GetAtt": ["Journal", "StreamArn"]}, "Export": {"Name": BASE + "Stream"}}
    return {"Description": "Observation store, source-bound access and delivery identities",
            "Parameters": {k: {"Type": "String", "AllowedPattern": v} for k, v in params.items()},
            "Resources": resources, "Outputs": outputs}


def bundle(which):
    lib = (ROOT / "perceive/observations.py").read_text()
    module = (ROOT / "perceive" / FUNCTIONS[which]).read_text()
    return lib + "\n" + "".join(line for line in module.splitlines(True)
                               if not line.startswith("from observations import "))


def runtime():
    resources = {}
    for which in FUNCTIONS:
        variables = {"OWNER": OWNER, "OBSERVED": {"Fn::ImportValue": BASE + "Observed"}}
        if which == "Collector":
            variables.update(JOURNAL=JOURNAL, BUCKET={"Fn::ImportValue": BASE + "Bucket"},
                             OBJECT_KEY={"Fn::ImportValue": BASE + "ObjectKey"})
        else:
            variables.update(FEED=FEED, STREAM_PREFIX=DDB + JOURNAL + "/stream/")
        resources[which] = resource("Lambda::Function", FunctionName=BASE + which,
                                    Role=IAM + BASE + which, Runtime="python3.13", Handler="index.handler",
                                    Code={"ZipFile": bundle(which)}, MemorySize=256, Timeout=90,
                                    Environment={"Variables": variables}, DeadLetterConfig={"TargetArn": QUEUE})
    return {"Description": "Perceive v0.1 collector and independent projections", "Resources": resources}


def alarm(name, namespace, metric, dimensions, threshold, periods=1, missing="notBreaching", stat="Maximum"):
    return resource("CloudWatch::Alarm", AlarmName=BASE + name, Namespace=namespace, MetricName=metric,
                    Dimensions=[{"Name": k, "Value": v} for k, v in dimensions.items()],
                    ComparisonOperator="LessThanThreshold" if missing == "breaching" else "GreaterThanThreshold",
                    Period=300, EvaluationPeriods=periods, Statistic=stat, Threshold=threshold, TreatMissingData=missing)


def wiring():
    fn, reader = BASE + "Collector", BASE + "Reader"
    resources = {
        "Projection": resource("Lambda::EventSourceMapping", EventSourceArn={"Fn::ImportValue": BASE + "Stream"},
                               FunctionName=LAMBDA + reader, StartingPosition="TRIM_HORIZON", BatchSize=20,
                               MaximumRetryAttempts=4, MaximumRecordAgeInSeconds=21600, BisectBatchOnFunctionError=True,
                               DestinationConfig={"OnFailure": {"Destination": QUEUE}}),
        "Heartbeat": resource("Logs::MetricFilter", LogGroupName="/aws/lambda/" + fn,
                              FilterPattern='"PERCEIVE_POLL_OK"',
                              MetricTransformations=[{"MetricName": "PollOK", "MetricNamespace": "AttackYourself/Perceive",
                                                      "MetricValue": "1"}]),
        "MissingPoll": alarm("MissingPoll", "AttackYourself/Perceive", "PollOK", {}, 1, 3, "breaching", "Sum"),
        "Backlog": alarm("Backlog", "AWS/Lambda", "IteratorAge", {"FunctionName": reader}, 300000),
        "DeadLetters": alarm("DeadLetters", "AWS/SQS", "ApproximateNumberOfMessagesVisible",
                             {"QueueName": BASE + "Failures"}, 0)}
    for which in FUNCTIONS:
        resources[which + "Errors"] = alarm(which + "Errors", "AWS/Lambda", "Errors",
                                            {"FunctionName": BASE + which}, 0, stat="Sum")
    for label, settings in [
            ("Clock", {"ScheduleExpression": "rate(5 minutes)"}),
            ("Changes", {"EventPattern": {"account": [OWNER], "region": [REGION], "source": ["aws.cloudformation"],
                                          "detail-type": ["CloudFormation Stack Status Change",
                                                          "CloudFormation Resource Status Change"]}})]:
        name = BASE + label
        target = {"Arn": LAMBDA + fn, "Id": label, "DeadLetterConfig": {"Arn": QUEUE},
                  "RetryPolicy": {"MaximumEventAgeInSeconds": 3600, "MaximumRetryAttempts": 8}}
        if label == "Clock":
            target["Input"] = '{"mode":"poll"}'
        resources[label + "Invoke"] = resource("Lambda::Permission", FunctionName=LAMBDA + fn,
                                               Principal="events.amazonaws.com", Action="lambda:InvokeFunction",
                                               SourceArn=f"arn:aws:events:{PREFIX}rule/{name}")
        resources[label] = resource("Events::Rule", Name=name, State="ENABLED", Targets=[target], **settings)
        resources[label]["DependsOn"] = [label + "Invoke", "QueuePolicy"]
        resources[label + "Failed"] = alarm(label + "Failed", "AWS/Events", "FailedInvocations",
                                             {"RuleName": name}, 0, stat="Sum")
    resources["QueuePolicy"] = resource("SQS::QueuePolicy",
        Queues=[f"https://sqs.{REGION}.amazonaws.com/{OWNER}/{BASE}Failures"],
        PolicyDocument=policy([{"Effect": "Allow", "Principal": {"Service": "events.amazonaws.com"},
                                "Action": "sqs:SendMessage", "Resource": QUEUE, "Condition": {"ArnEquals": {
                                    "aws:SourceArn": [f"arn:aws:events:{PREFIX}rule/{BASE}{n}"
                                                      for n in ("Clock", "Changes")]}}}]))
    return {"Description": "Event notifications, five-minute reconciliation and health alarms", "Resources": resources}


if __name__ == "__main__":
    print(json.dumps({"access": access, "runtime": runtime, "wiring": wiring}[sys.argv[1]](), separators=(",", ":")))
