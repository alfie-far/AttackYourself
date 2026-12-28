"""Sanitised AWS-shaped inputs for the offline rehearsal and contract tests only."""
from datetime import datetime, timedelta, timezone
from io import BytesIO

from perceive.observations import World, encode, project, stack_change, unique_json, utc
from .investigate import MODEL, NOTE, NOTE_KEY
from .scope import Approval, Clients, capture


def approved():
    prefix = "arn:aws:cloudformation:ap-southeast-2:000000000000:stack/"
    target = "Observed/11111111-1111-1111-1111-111111111111"
    return Approval(
        review="offline-fixture-review-1", account="000000000000", region="ap-southeast-2",
        world="aws-000000000000-ap-southeast-2@1",
        publisher_stack=prefix + "Publisher/22222222-2222-2222-2222-222222222222",
        observed_stack=prefix + target, function_arn="arn:aws:lambda:ap-southeast-2:000000000000:function:Sample",
        role_arn="arn:aws:iam::000000000000:role/Publisher", role_id="AROA00000000000000000",
        object_arn="arn:aws:s3:::example-inventory/stack-descriptions/" + target + "/environment.json",
        function_logical="Publish", role_logical="PublishRole", policy_logical="PublishPolicy",
        policy_physical="ExamplePolicyResource")


class Lab:
    def __init__(self):
        self.a = a = approved()
        self.time = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.clients = Clients(self, self, self, self)
        self.role = dict(RoleName=a.role_name, Arn=a.role_arn, RoleId=a.role_id,
                         AssumeRolePolicyDocument={"Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                                                  "Principal": {"Service": "lambda.amazonaws.com"}}]})
        self.function = dict(FunctionName=a.function_name, FunctionArn=a.function_arn, Role=a.role_arn,
                             Environment={"Variables": a.destination}, Description="Original")
        self.extra = "arn:aws:s3:::example-inventory/control/unused.json"
        self.grant = {"Effect": "Allow", "Action": "s3:PutObject", "Resource": a.object_arn}
        self.inline = {"InventoryObject": {"Version": "2012-10-17", "Statement": [self.grant]}}
        self.history = []
        self.role_calls = []
        self.objects = {}
        self.invocations = []
        self.fault = None
        self.put_object(Key=NOTE_KEY, Body=encode(dict(version=1, scope=a.pin, kind="temporary-cutover",
                                                      text=NOTE)).encode(), IfNoneMatch="*")

    def now(self):
        return self.time

    def advance(self, seconds=1):
        self.time += timedelta(seconds=seconds)

    def point(self, identity):
        return capture(self.a, self.clients, identity, now=self.now)

    def get_caller_identity(self):
        return {"Account": self.a.account}

    def list_stack_resources(self, StackName):
        assert StackName == self.a.publisher_stack
        return {"StackResourceSummaries": [
            dict(LogicalResourceId=logical, ResourceType=kind, PhysicalResourceId=physical,
                 ResourceStatus="UPDATE_COMPLETE") for logical, (kind, physical, _) in self.a.members.items()]}

    def get_function_configuration(self, FunctionName):
        assert FunctionName == self.a.function_arn
        return self.function

    def get_role(self, RoleName):
        self.role_calls.append(RoleName)
        return {"Role": self.role}

    def list_role_policies(self, RoleName):
        return {"PolicyNames": list(self.inline), "IsTruncated": False}

    def get_role_policy(self, RoleName, PolicyName):
        return dict(RoleName=RoleName, PolicyName=PolicyName, PolicyDocument=self.inline[PolicyName])

    def list_attached_role_policies(self, RoleName):
        return {"AttachedPolicies": [], "IsTruncated": False}

    def describe_stack_events(self, StackName):
        assert StackName == self.a.publisher_stack
        return {"StackEvents": self.history}

    def event(self, identity, member="role", status="UPDATE_COMPLETE", *, when=None, stack=None, physical=None):
        a = self.a
        logical, kind, actual = next((k, typ, value) for k, (typ, value, entity) in a.members.items()
                                     if entity == member)
        t = when or self.now()
        raw = {"account": a.account, "region": a.region, "source": "aws.cloudformation",
               "detail-type": "CloudFormation Resource Status Change", "time": utc(t), "id": identity,
               "detail": {"stack-id": stack or a.publisher_stack, "resource-type": kind,
                          "logical-resource-id": logical, "physical-resource-id": physical or actual,
                          "status-details": {"status": status}}}
        world = World(a.account, a.region, a.observed_stack)
        proof = stack_change(world, raw, native=True)
        body = project(world, proof, utc(self.now()), utc(self.now()))
        return {"id": body["id"], "body": encode(body), "evidence": encode(proof),
                "expires": int(self.now().timestamp()) + 86400}

    def change(self):
        a = self.a
        self.grant["Resource"] = [a.object_arn, self.extra]
        common = dict(StackId=a.publisher_stack, ResourceStatus="UPDATE_COMPLETE", ClientRequestToken="example")
        self.history = [
            dict(common, Timestamp=self.time + timedelta(seconds=1), ResourceType="AWS::CloudFormation::Stack",
                 LogicalResourceId="Publisher", PhysicalResourceId=a.publisher_stack, EventId="stack-complete"),
            dict(common, Timestamp=self.time, ResourceType="AWS::IAM::Policy",
                 LogicalResourceId=a.policy_logical, PhysicalResourceId=a.policy_physical, EventId="policy-complete")]
        return self.event("policy-change", "policy")

    def put_object(self, Key, Body, IfNoneMatch, **args):
        assert IfNoneMatch == "*" and Key not in self.objects
        version = "version-" + str(len(self.objects) + 1)
        self.objects[Key] = dict(record=unique_json(Body), version=version)
        return {"VersionId": version}

    def get_object(self, Key, VersionId=None, **args):
        item = self.objects[Key]
        assert not VersionId or VersionId == item["version"]
        data = encode(item["record"]).encode()
        return dict(VersionId=item["version"], Body=BytesIO(data), ContentLength=len(data))

    def invoke_agent_runtime(self, **options):
        payload = unique_json(options["payload"])
        self.invocations.append(payload)
        case = payload["caseId"]
        prefix = f"publisher/{case}/"
        mandate = self.objects[prefix + "mandate.json"]
        evidence = self.objects[prefix + "evidence.json"]["record"]
        opened = dict(caseId=case, scope=self.a.pin, evidencePin=mandate["record"]["evidencePin"],
                      mandateVersion=mandate["version"], started=int(self.time.timestamp() * 1000))
        version = self.put_object(Key=prefix + "attempt.json", Body=encode(opened), IfNoneMatch="*")
        if self.fault == "timeout":
            raise TimeoutError()
        proposal = dict(lead="verify_rollback", reason="temporary_intent", next="check_operation_ancestry",
                        citation=evidence["signalPin"], noteCitation=evidence["notePin"])
        if self.fault == "fabricated":
            proposal["citation"] = "0" * 64
        self.advance(2)
        outcome = dict(opened, proposal=proposal, status="proposed", ended=int(self.time.timestamp() * 1000),
                       usage=None, attemptVersion=version["VersionId"])
        self.put_object(Key=prefix + "outcome.json", Body=encode(outcome), IfNoneMatch="*")
        if self.fault == "lost-reply":
            raise TimeoutError()
        return dict(response=BytesIO(b"data: {}\n\n"), statusCode=200)

    def admission(self):
        return dict(clients=self.clients, s3=self, runtime=self, model_id=MODEL,
                    bucket="example-journal", runtime_arn="arn:aws:bedrock-agentcore:ap-southeast-2:000000000000:runtime/Lab",
                    deadline=self.time + timedelta(minutes=5), budget=1, note_version="version-1")
