import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
from datetime import timedelta

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "perceive"), str(ROOT / "ops/perceive")]
import observations as o
import collector as c
import readers
import infra

SCHEMA = json.loads((ROOT / "docs/architecture/observation/v0.1/observation.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())
ACCOUNT, REGION = "000000000000", "ap-southeast-2"
ARN = f"arn:aws:cloudformation:{REGION}:{ACCOUNT}:stack/Fixture/00000000-0000-0000-0000-000000000001"
W = o.World(ACCOUNT, REGION, ARN)
END = o.instant("2026-12-06T10:30:00Z")
START = END - timedelta(hours=2)


class Duplicate(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class Table:
    def __init__(self):
        self.records = {}

    def put_item(self, Item, ConditionExpression):
        if ConditionExpression != "attribute_not_exists(id)":
            raise AssertionError("unconditional write")
        if Item["id"] in self.records:
            raise Duplicate
        VALIDATOR.validate(json.loads(Item["body"]))
        self.records[Item["id"]] = Item

    def get_item(self, Key, ConsistentRead):
        assert ConsistentRead
        return {"Item": self.records[Key["id"]]}


def snapshot(at=END):
    return {"schemaVersion": 1, "region": REGION, "capturedAt": o.utc(at),
            "source": {"scope": "direct-stack-resources", "stackArn": ARN,
                       "operation": "cloudformation:ListStackResources", "rows": []},
            "resources": [], "coverage": {"unsupportedRowCount": 1, "paginationComplete": True, "pageCount": 1}}


def role(at=END, event_id="e1"):
    return {"StackId": ARN, "EventId": event_id, "LogicalResourceId": "Role",
            "ResourceType": "AWS::IAM::Role", "ResourceStatus": "UPDATE_COMPLETE",
            "Timestamp": at, "PhysicalResourceId": "private", "ResourceProperties": "never-store"}


def change():
    return {"source": "aws.cloudformation", "detail-type": "CloudFormation Resource Status Change",
            "account": ACCOUNT, "region": REGION, "time": o.utc(END), "id": "bridge-id",
            "detail": {"stack-id": ARN, "resource-type": "AWS::SQS::Queue",
                       "logical-resource-id": "Queue", "physical-resource-id": "private",
                       "status-details": {"status": "UPDATE_COMPLETE", "status-reason": "never-store"}}}


def request(**kwargs):
    raw = {"eventType": "AwsApiCall", "eventCategory": "Management", "recipientAccountId": ACCOUNT,
           "awsRegion": REGION, "readOnly": False, "eventID": "request-id", "eventName": "PutParameter",
           "eventTime": o.utc(START), "eventSource": "ssm.amazonaws.com",
           "userIdentity": {"principalId": "private"}, "requestParameters": {"name": "/fixture", "value": "never-store"}}
    return {"EventSource": raw["eventSource"], "EventId": raw["eventID"], "EventName": raw["eventName"],
            "CloudTrailEvent": json.dumps({**raw, **kwargs})}


class ObservationTests(unittest.TestCase):
    def test_all_producers_validate_and_bind_both_readers(self):
        proofs = [o.inventory(W, snapshot(), "v1"), o.stack_change(W, role()),
                  o.stack_change(W, change(), True), o.trail_write(W, request(errorCode="AccessDenied"))]
        table = Table()
        for proof in proofs:
            c.insert(table, W, proof, o.utc(END), END)
        rows = [readers.views(W, item) for item in table.records.values()]
        self.assertEqual([b["channel"] for a, b in rows], ["inventory", "role-updates", "deployments", "cloudtrail"])
        self.assertEqual(rows[-1][0]["outcome"], "denied")
        self.assertEqual(rows[-1][1]["targetName"], "/fixture")
        self.assertIsNone(rows[0][0]["occurredAt"])
        self.assertEqual(rows[0][1]["lambda"], 0)
        for a, b in rows:
            self.assertEqual(a["reference"], b["reference"])
            self.assertEqual(a["channel"], "timeline")
        self.assertNotIn("never-store", o.encode(table.records))
        self.assertNotIn("private", o.encode(table.records))

    def test_duplicate_reversal_late_event_conflict_and_tampering(self):
        proofs = [o.inventory(W, snapshot(START), "v1"),
                  o.stack_change(W, role(START + timedelta(minutes=20))),
                  o.inventory(W, snapshot(), "v2")]
        table = Table()
        def replay(proofs, clock):
            return [c.insert(table, W, p, p["fields"].get("capturedAt", o.utc(clock)), clock) for p in proofs]
        self.assertEqual(replay([proofs[2], proofs[0], proofs[1]], END), [True] * 3)
        before = o.encode(table.records)
        self.assertEqual(replay(proofs, END + timedelta(minutes=5)), [False] * 3)
        self.assertEqual(before, o.encode(table.records))
        combined = sorted((readers.views(W, r)[1] for r in table.records.values()), key=lambda b: b["position"])
        self.assertEqual([r["channel"] for r in combined], ["inventory", "role-updates", "inventory"])
        altered = o.stack_change(W, {**role(START + timedelta(minutes=20)), "ResourceStatus": "UPDATE_FAILED"})
        with self.assertRaisesRegex(ValueError, "conflicting"):
            replay([altered], END)
        self.assertEqual(before, o.encode(table.records))
        record = next(iter(table.records.values()))
        with self.assertRaises(ValueError):
            readers.views(W, {**record, "evidence": record["evidence"].replace("v2", "different")})

    def test_scope_and_input_rejection(self):
        invalid = [lambda: o.trail_write(W, request(awsRegion="us-east-1")),
                   lambda: o.trail_write(W, request(readOnly=True)),
                   lambda: o.stack_change(W, {**change(), "account": "1"}, True),
                   lambda: o.stack_change(W, {**role(), "StackId": ARN[:-1] + "2"}),
                   lambda: o.inventory(W, snapshot(), "null"),
                   lambda: o.unique_json('{"state":1,"state":2}'),
                   lambda: o.instant("2026-12-06")]
        for call in invalid:
            with self.assertRaises(ValueError):
                call()

    def test_pinned_versions_and_identical_captures(self):
        client = Mock()
        client.list_object_versions.return_value = {"Versions": [
            {"Key": "key", "VersionId": v, "LastModified": END} for v in ("v1", "v2")]}
        client.get_object.side_effect = lambda **kw: {"VersionId": kw["VersionId"], "ContentLength": 128,
                                                       "Body": io.BytesIO(o.encode(snapshot()).encode())}
        proofs = list(c.versions(client, W, "bucket", "key", START, END))
        self.assertEqual([p["key"][1] for p in proofs], ["v1", "v2"])
        self.assertNotEqual(o.project(W, proofs[0], o.utc(END), o.utc(END))["id"],
                            o.project(W, proofs[1], o.utc(END), o.utc(END))["id"])
        client.get_object.side_effect = None
        client.get_object.return_value = {"VersionId": "newer"}
        with self.assertRaises(ValueError):
            list(c.versions(client, W, "bucket", "key", START, END))

    def test_complete_history_requires_left_boundary(self):
        client = Mock()
        client.describe_stack_events.side_effect = [{"StackEvents": [role()], "NextToken": "page"},
                                                     {"StackEvents": [role(START, "older")]}]
        self.assertEqual(len(list(c.history(client, W, START, END))), 1)

    def test_collection_gap_is_reported_and_previous_evidence_survives(self):
        table, client = Table(), Mock()
        client.describe_stack_events.return_value = {"StackEvents": [role()]}
        for name, entries, error in [
                ("stack-history", c.history(client, W, START, END), "left boundary"),
                ("inventory", [o.inventory(W, snapshot(START), "old")], "stale"),
                ("inventory", [], "stale")]:
            with self.assertRaisesRegex(ValueError, error), contextlib.redirect_stdout(io.StringIO()):
                c.collect(table, W, name, entries, START, END, str(len(table.records)), True)
        rows = [readers.views(W, r)[1] for r in table.records.values()]
        self.assertEqual([r["status"] for r in rows if r["channel"] == "health"], ["partial", "partial", "failed"])
        self.assertEqual([r["channel"] for r in rows if r["channel"] != "health"], ["role-updates", "inventory"])

    def test_cloudtrail_request_cap_and_safe_projection(self):
        client = Mock()
        client.lookup_events.return_value = {"Events": [request()]}
        entries = list(c.writes(client, W, START, END))
        self.assertEqual(client.lookup_events.call_args.kwargs["LookupAttributes"][0]["AttributeValue"], "false")
        self.assertEqual(len(entries), 1)
        data = o.project(W, entries[0], o.utc(END), o.utc(END))
        self.assertEqual(data["facts"]["outcome"], "unknown")
        self.assertEqual(data["occurredAt"], o.utc(START))

    def test_replacement_changes_identity(self):
        a, b = role(), {**role(), "PhysicalResourceId": "replacement", "EventId": "e2"}
        def subject(record):
            return o.project(W, o.stack_change(W, record), o.utc(END), o.utc(END))["subject"]
        self.assertNotEqual(subject(a), subject(b))


class DeliveryTests(unittest.TestCase):
    def test_runtime_is_only_two_self_contained_functions(self):
        template = infra.runtime()
        self.assertLess(len(o.encode(template).encode()), 51200)
        self.assertEqual(set(template["Resources"]), {"Collector", "Reader"})
        for spec in template["Resources"].values():
            self.assertEqual(spec["Type"], "AWS::Lambda::Function")
            source = spec["Properties"]["Code"]["ZipFile"]
            namespace = {}
            exec(compile(source, "index.py", "exec"), namespace)
            self.assertTrue(callable(namespace["handler"]))
            self.assertNotIn("from observations import", source)

    def test_deployment_scope_and_recovery(self):
        resources = infra.access()["Resources"]
        role = resources["GithubRole"]["Properties"]
        for statement in role["Policies"][0]["PolicyDocument"]["Statement"]:
            self.assertNotEqual(statement["Resource"], "*")
            self.assertNotIn("*", statement["Action"])
            self.assertTrue(all(not op.startswith("iam:") or op == "iam:PassRole" for op in statement["Action"]))
        self.assertIn("deploy-perceive.yml@refs/heads/main", o.encode(role["AssumeRolePolicyDocument"]))
        self.assertEqual(resources["Journal"]["Properties"]["StreamSpecification"]["StreamViewType"], "NEW_IMAGE")
        rules = infra.wiring()["Resources"]
        self.assertEqual(rules["MissingPoll"]["Properties"]["TreatMissingData"], "breaching")
        self.assertEqual(rules["Projection"]["Properties"]["StartingPosition"], "TRIM_HORIZON")
        self.assertIn("OnFailure", rules["Projection"]["Properties"]["DestinationConfig"])
