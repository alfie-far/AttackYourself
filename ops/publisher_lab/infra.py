"""Render the two isolated trial stacks. No credentials or API calls."""
import json
import sys

from ops.perceive.infra import allow, policy, resource


def ref(name):
    return {"Ref": name}


def get(name, field="Arn"):
    return {"Fn::GetAtt": [name, field]}


def sub(value):
    return {"Fn::Sub": value}


def template(params, resources, **outputs):
    return dict(Parameters={k: dict(Type="String", AllowedPattern=v) for k, v in params.items()},
                Resources=resources, Outputs={k: {"Value": v} for k, v in outputs.items()})


def role(service, grants, source=None):
    trust = {"Effect": "Allow", "Principal": {"Service": service + ".amazonaws.com"}, "Action": "sts:AssumeRole"}
    if source:
        trust["Condition"] = {"StringEquals": {"aws:SourceAccount": ref("AWS::AccountId")},
                              "ArnLike": {"aws:SourceArn": source}}
    return resource("IAM::Role", AssumeRolePolicyDocument=policy([trust]),
                    Policies=[{"PolicyName": "OneTrial", "PolicyDocument": policy(grants)}])


BUCKET = r"aypublisher-[a-z0-9-]+"
VERSION = r"[a-zA-Z0-9.+_=-]{3,1024}"
S3 = "arn:aws:s3:::${Bucket}"
REGIONAL = "${AWS::Region}:${AWS::AccountId}"
LOG_ACTIONS = "logs:CreateLogStream logs:PutLogEvents"


def objects(*paths):
    return [sub(S3 + "/" + p) for p in paths]


def create_only(*paths):
    return allow("s3:PutObject", objects(*paths), StringEquals={"s3:if-none-match": "*"})


def agent():
    log = f"arn:aws:logs:{REGIONAL}:log-group:/aws/bedrock-agentcore/runtimes/" + "${RuntimeName}-*"
    source = sub(f"arn:aws:bedrock-agentcore:{REGIONAL}:runtime/" + "${RuntimeName}-*")
    accesses = [
        allow("s3:GetObject s3:GetObjectVersion", objects("releases/agent-node.zip")),
        allow("s3:ListBucket", sub(S3), StringLike={"s3:prefix": [
            "publisher/*/mandate.json", "publisher/*/closed.json", "publisher/*/outcome.json"]}),
        allow("s3:GetObject", objects("publisher/*/mandate.json", "publisher/*/closed.json",
                                     "publisher/*/outcome.json")),
        allow("s3:GetObjectVersion", objects("publisher/*/evidence.json", "publisher-control/change-note.json")),
        create_only("publisher/*/attempt.json", "publisher/*/outcome.json"),
        allow("bedrock:InvokeModel", sub("arn:aws:bedrock:${AWS::Region}::foundation-model/amazon.nova-lite-v1:0")),
        allow("logs:CreateLogGroup logs:DescribeLogStreams " + LOG_ACTIONS, sub(log)),
    ]
    code = {"S3": {"Bucket": ref("Bucket"), "Prefix": "releases/agent-node.zip", "VersionId": ref("Release")}}
    runtime = resource("BedrockAgentCore::Runtime", AgentRuntimeName=ref("RuntimeName"),
                       AgentRuntimeArtifact={"CodeConfiguration": {"Code": code, "EntryPoint": ["index.js"],
                                                                    "Runtime": "NODE_22"}},
                       RoleArn=get("AgentRole"), NetworkConfiguration={"NetworkMode": "PUBLIC"},
                       ProtocolConfiguration="HTTP",
                       LifecycleConfiguration={"IdleRuntimeSessionTimeout": 120, "MaxLifetime": 300},
                       EnvironmentVariables={"PUBLISHER_ENABLED": ref("Enabled"), "PUBLISHER_BUCKET": ref("Bucket"),
                                             "PUBLISHER_OWNER": ref("AWS::AccountId"), "PUBLISHER_SCOPE": ref("Pin"),
                                             "PUBLISHER_MODEL_ID": "amazon.nova-lite-v1:0"})
    doc = template(dict(Bucket=BUCKET, RuntimeName="AYPublisher_[0-9_]+", Pin="[a-f0-9]{64}", Release=VERSION),
                    {"AgentRole": role("bedrock-agentcore", accesses, source), "Investigator": runtime},
                    RuntimeArn=get("Investigator", "AgentRuntimeArn"), RuntimeId=get("Investigator", "AgentRuntimeId"))
    doc["Parameters"]["Enabled"] = dict(Type="String", AllowedValues=["false", "true"], Default="false")
    return doc


def controller():
    function = sub("arn:aws:lambda:" + REGIONAL + ":function:${AWS::StackName}-Consumer")
    table = "arn:aws:dynamodb:" + REGIONAL + ":table/AttackYourselfObservation"
    permissions = [
        allow("cloudformation:ListStackResources cloudformation:DescribeStackEvents", ref("PublisherStack")),
        allow("iam:GetRole iam:ListRolePolicies iam:ListAttachedRolePolicies iam:GetRolePolicy", ref("PublisherRole")),
        allow("lambda:InvokeFunction lambda:GetFunctionConfiguration", ref("Publisher")),
        allow("dynamodb:GetItem", sub(table + "s")),
        allow("dynamodb:Query", sub(table + "Feed"),
              **{"ForAllValues:StringEquals": {"dynamodb:LeadingKeys": ["deployments", "role-updates"]},
                 "Null": {"dynamodb:LeadingKeys": "false"}}),
        allow("s3:ListBucket", sub(S3), StringEquals={"s3:prefix": "trial/ledger.sqlite"}),
        allow("s3:GetObject s3:PutObject", objects("trial/ledger.sqlite")),
        allow("s3:GetObjectVersion", [ref("Manifest"), *objects("publisher-control/change-note.json",
                                                               "publisher/*/attempt.json")]),
        allow("s3:GetObject", objects("publisher/*/outcome.json", "publisher/*/closed.json")),
        create_only("trial/slots/*.json", "publisher/*/closed.json", "publisher/*/evidence.json", "publisher/*/mandate.json"),
        allow("bedrock-agentcore:InvokeAgentRuntime", [ref("Runtime"), sub("${Runtime}/runtime-endpoint/DEFAULT")]),
        allow(LOG_ACTIONS, get("Log")),
    ]
    worker = resource("Lambda::Function", FunctionName=sub("${AWS::StackName}-Consumer"),
                      Role=get("ConsumerRole"), Runtime="python3.13", Handler="controller.handler",
                      Code=dict(S3Bucket=ref("Bucket"), S3Key=ref("Key"), S3ObjectVersion=ref("Release")),
                      Timeout=110, MemorySize=512, ReservedConcurrentExecutions=1,
                      Environment={"Variables": dict(APPROVAL=ref("Approval"), PIN=ref("Pin"), BUCKET=ref("Bucket"),
                                                     RUNTIME=ref("Runtime"), NOTE=ref("Note"), CONTROLLER=function,
                                                     START=ref("Start"), BUDGET=ref("Budget"), CODE=ref("Code"))})
    group = resource("Scheduler::ScheduleGroup")
    group["Properties"] = {"Name": ref("AWS::StackName")}
    schedule = resource("Scheduler::Schedule", Name=ref("AWS::StackName"), GroupName=ref("ClockGroup"), StartDate=ref("Start"), EndDate=ref("End"),
                        ScheduleExpression="cron(0/5 * * * ? *)", ScheduleExpressionTimezone="UTC",
                        FlexibleTimeWindow={"Mode": "OFF"}, State=ref("State"),
                        Target=dict(Arn=get("Consumer"), RoleArn=get("ClockRole"),
                                    Input='{"scheduled":"<aws.scheduler.scheduled-time>"}',
                                    RetryPolicy=dict(MaximumEventAgeInSeconds=120, MaximumRetryAttempts=1)))
    instant = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[.]000Z"
    parameters = dict(Bucket=BUCKET, Note=VERSION, Pin="[a-f0-9]{64}", Approval=".{100,2400}", Release=VERSION,
                      Key=r"releases/consumer-[a-f0-9]+[.]zip", Start=instant, End=instant,
                      PublisherStack="arn:aws:cloudformation:ap-southeast-2:[0-9]{12}:stack/AYPublisher-[0-9-]+Replica/[a-f0-9-]{36}",
                      PublisherRole="arn:aws:iam::[0-9]{12}:role/AYPublisher-[a-zA-Z0-9-]+",
                      Publisher="arn:aws:lambda:ap-southeast-2:[0-9]{12}:function:AYPublisher-[0-9-]+Replica-Refresh",
                      Manifest=r"arn:aws:s3:::aypublisher-[a-z0-9-]+/stack-descriptions/AYPublisher-[0-9-]+Store/[a-f0-9-]{36}/environment[.]json",
                      Runtime="arn:aws:bedrock-agentcore:ap-southeast-2:[0-9]{12}:runtime/AYPublisher_[0-9_]+-[A-Za-z0-9]+")
    parameters["Code"] = r"[A-Za-z0-9/+]{43}="
    doc = template(parameters, {
        "Log": resource("Logs::LogGroup", LogGroupName=sub("/aws/lambda/${AWS::StackName}-Consumer"), RetentionInDays=3),
        "ConsumerRole": role("lambda", permissions), "Consumer": worker,
        "Retries": resource("Lambda::EventInvokeConfig", FunctionName=ref("Consumer"), Qualifier="$LATEST",
                            MaximumEventAgeInSeconds=120, MaximumRetryAttempts=0),
        "ClockGroup": group,
        "ClockRole": role("scheduler", [allow("lambda:InvokeFunction", get("Consumer"))], get("ClockGroup")),
        "Clock": schedule,
    }, ControllerArn=get("Consumer"), ScheduleArn=sub("arn:aws:scheduler:" + REGIONAL + ":schedule/${AWS::StackName}/${AWS::StackName}"))
    doc["Parameters"]["State"] = dict(Type="String", AllowedValues=["DISABLED", "ENABLED"], Default="DISABLED")
    doc["Parameters"]["Budget"] = dict(Type="String", AllowedValues=["0", "1"], Default="0")
    return doc


if __name__ == "__main__":
    print(json.dumps({"agent": agent, "controller": controller}[sys.argv[1]]()))
