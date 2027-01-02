"""Run the packaged Lambda logic across cold starts without an AWS client."""
from copy import deepcopy
from dataclasses import asdict
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from correlate.fixtures import Lab
from correlate.store import Store
from ops.publisher_lab import audit, controller, infra
from perceive.observations import encode, unique_json, utc


class Trial(Lab):
    def __init__(self):
        super().__init__()
        self.ledger = None
        self.seq = 0
        self.rows = {}
        self.start = self.time + timedelta(seconds=60)
        self.env = dict(CONTROLLER="controller", PIN=self.a.pin, APPROVAL=encode(asdict(self.a)),
                        AWS_REGION=self.a.region, BUCKET="example-journal", BUDGET="1", CODE="pin",
                        NOTE="version-1", RUNTIME=self.admission()["runtime_arn"], START=utc(self.start))
        self.function.update(State="Active", CodeSha256="pin", LastUpdateStatus="Successful")
        self.channels = set()
        self.ctx = SimpleNamespace(aws_request_id="example", invoked_function_arn="controller")

    def now(self):
        self.time += timedelta(microseconds=1)
        return self.time

    def list_objects_v2(self, **kw):
        return {"Contents": [{"Key": controller.STATE}]} if self.ledger else {}

    def get_object(self, Key, **kw):
        if Key != controller.STATE:
            return super().get_object(Key, **kw)
        return dict(Body=BytesIO(self.ledger), ContentLength=len(self.ledger), VersionId=str(self.seq), ETag=str(self.seq))

    def put_object(self, Key, Body, **kw):
        if Key != controller.STATE:
            return super().put_object(Key, Body, **kw)
        assert kw.get("IfMatch") == str(self.seq) if self.seq else kw.get("IfNoneMatch") == "*"
        self.seq += 1
        self.ledger = Body
        return dict(VersionId=str(self.seq), ETag=str(self.seq))

    def invoke(self, **kw):
        a = self.a
        data = dict(schemaVersion=1, region=a.region, resources=[], capturedAt=utc(self.now()),
                    source=dict(stackArn=a.observed_stack, operation="cloudformation:ListStackResources",
                                scope="direct-stack-resources", rows=[]),
                    coverage=dict(pageCount=1, unsupportedRowCount=1, paginationComplete=True))
        v = self.put_object(Key=a.destination["DESCRIPTOR_KEY"], Body=encode(data), IfNoneMatch="*")
        return dict(StatusCode=200, Payload=BytesIO(encode(dict(sourceVersion=v["VersionId"])).encode()))

    def invoke_agent_runtime(self, **options):
        return dict(super().invoke_agent_runtime(**options), ResponseMetadata={"RequestId": "receipt"})

    def get_function_configuration(self, FunctionName):
        self.advance()
        return super().get_function_configuration(FunctionName)

    def Table(self, name):
        return self

    def query(self, **kw):
        self.channels.add(kw["ExpressionAttributeValues"][":c"])
        return {"Items": [dict(id=k, source="eventbridge", stackName="Publisher",
                               reference=unique_json(row["body"])["source"]["reference"])
                          for k, row in self.rows.items()]}

    def get_item(self, Key, **kw):
        return {"Item": self.rows[Key["id"]]}

    def tick(self, n):
        if n < 0:
            event = {"shadow": True}
        else:
            at = self.start + timedelta(seconds=n * 300)
            self.time = at + timedelta(seconds=5)
            event = {"scheduled": utc(at)}
        with TemporaryDirectory() as d:
            return controller.cycle(Path(d) / "db", event, self.ctx, self.env, self.clients, self, self, self, self.now)


class ControllerTests(TestCase):
    def test_recover_duplicate_and_missed_delivery_across_cold_starts(self):
        lab = Trial()
        self.assertEqual(lab.tick(-1)["revision"], 1)
        self.assertTrue(lab.tick(0)["manifest"])
        self.assertEqual(lab.tick(0), {"duplicate": 0})
        lab.advance()
        lab.function["Description"] = "Changed description"
        edit = lab.event("edit", "function")
        lab.rows[edit["id"]] = edit
        self.assertEqual(lab.tick(1)["revision"], 1)
        lab.advance()
        signal = lab.change()
        lab.rows[signal["id"]] = signal
        change = lab.tick(2)
        self.assertEqual(change["case"]["status"], "checked")
        self.assertEqual(change["revision"], 2)
        self.assertEqual(lab.tick(4)["compared"]["revision"], 2)
        self.assertEqual(len(lab.invocations), 1)
        with TemporaryDirectory() as d:
            path = Path(d) / "db"
            path.write_bytes(lab.ledger)
            path.chmod(0o600)
            with Store(path, lab.a, mode="trial", now=lab.now) as db:
                report = db.report()
                audit_result = audit.inspect(report, lab.start, lab.now())
                answer = audit_result["response"]
                self.assertEqual(answer["prior"]["putObjectGrants"], "only-approved")
                self.assertEqual(answer["current"]["putObjectGrants"], "outside-approval")
                self.assertEqual(answer["nextDecision"]["revision"], 2)
                self.assertIn("change control", answer["actions"][0])
                self.assertTrue(answer["resolvedByComparison"])
                self.assertEqual(audit_result["missing"], [3])
                self.assertEqual(audit_result["followUp"], [4])
                self.assertEqual((audit_result["checked"], audit_result["inconclusive"]), (1, 0))
                inconclusive = deepcopy(report)
                result = next(c for c in inconclusive["case_log"] if c["stage"] == "result")
                result["detail"] = {"status": "inconclusive", "usage": None}
                receipt = next(c for c in inconclusive["case_log"] if c["stage"] == "closed")
                receipt["detail"]["status"] = "cancelled"
                observed = audit.inspect(inconclusive, lab.start, lab.now())
                self.assertEqual((observed["results"], observed["checked"], observed["inconclusive"]), (1, 0, 1))
                self.assertEqual(observed["closure"], "cancelled")
                self.assertEqual(audit_result["recoveredReceipts"], 1)
                self.assertFalse(audit_result["elapsed24h"])
                self.assertIsNone(audit_result["actualSpendAUD"])
                kinds = [a["kind"] for a in report["activity"]]
                for kind in ("late-recovery", "injected-ack-timeout", "duplicate-rejected", "recovery", "missed"):
                    self.assertIn(kind, kinds)
                self.assertEqual([c["stage"] for c in report["case_log"]],
                                 ["reserved", "dispatch", "uncertain", "result", "closed"])

    def test_preflight_and_disabled_budget(self):
        lab = Trial()
        lab.env["BUDGET"] = "0"
        lab.tick(-1)
        lab.function["CodeSha256"] = "unknown"
        self.assertIsNone(lab.tick(0)["manifest"])
        self.assertEqual(lab.channels, {"deployments", "role-updates"})
        self.assertNotIn(lab.a.destination["DESCRIPTOR_KEY"], lab.objects)
        lab.advance()
        signal = lab.change()
        lab.rows[signal["id"]] = signal
        self.assertEqual(lab.tick(1)["revision"], 2)
        self.assertFalse(lab.invocations)
        lab.env["BUCKET"] = "example-inventory"
        with self.assertRaises(ValueError):
            lab.tick(2)

    def test_pending_attempt_recovers_before_fresh_comparison(self):
        lab = Trial()
        lab.tick(-1)
        lab.tick(0)
        signal = lab.change()
        lab.rows[signal["id"]] = signal
        original = lab.get_object

        def lost_once(Key, **args):
            if Key.endswith("/outcome.json"):
                raise TimeoutError()
            return original(Key=Key, **args)

        lab.get_object = lost_once
        first = lab.tick(1)
        self.assertEqual(first["case"]["status"], "ambiguous")
        self.assertEqual(first["reliance"]["writes"], "review")
        lab.get_object = original
        second = lab.tick(2)
        self.assertEqual(second["case"]["status"], "checked")
        self.assertEqual(second["revision"], 2)
        self.assertEqual(len(lab.invocations), 1)

    def test_expiry_does_not_reissue_an_unsettled_attempt(self):
        lab = Trial()
        lab.tick(-1)
        lab.tick(0)
        signal = lab.change()
        lab.rows[signal["id"]] = signal
        lab.fault = "timeout"
        first = lab.tick(1)
        self.assertEqual(first["case"]["status"], "ambiguous")
        self.assertEqual(lab.tick(2)["revision"], 1)
        self.assertEqual(lab.tick(3)["revision"], 1)
        expired = lab.tick(4)
        self.assertEqual(expired["case"]["status"], "expired")
        self.assertEqual(expired["revision"], 2)
        self.assertEqual(lab.tick(5)["compared"]["revision"], 2)
        self.assertEqual(len(lab.invocations), 1)
        self.assertTrue(any(k.endswith("/closed.json") for k in lab.objects))

    def test_large_feed_pass_resumes_per_channel_and_rewinds(self):
        lab = Trial()
        starts = []

        def page(**kw):
            channel = kw["ExpressionAttributeValues"][":c"]
            key = kw.get("ExclusiveStartKey", {})
            index = int(key.get("position", "0"))
            starts.append((channel, index))
            if channel == "deployments" and index < 6:
                return {"Items": [], "LastEvaluatedKey": dict(channel=channel, position=str(index+1))}
            return {"Items": []}

        lab.query = page
        lab.tick(-1)
        lab.tick(0)
        lab.tick(1)
        self.assertEqual([n for c,n in starts if c == "deployments"], [*range(7), *range(5)])
        self.assertEqual([n for c,n in starts if c == "role-updates"], [0, 0, 0])

    def test_scope_and_clock_fail_closed(self):
        lab = Trial()
        lab.env["PIN"] = "0" * 64
        with self.assertRaises(ValueError):
            lab.tick(0)
        lab.env["PIN"] = lab.a.pin
        with self.assertRaises(ValueError):
            lab.tick(288)
        self.assertFalse(lab.ledger)

    def test_access_is_separate_and_bounded(self):
        for build in (infra.agent, infra.controller):
            doc = encode(build())
            for text in ('"Resource":"*"', 'iam:Put', 'dynamodb:Put', 'lambda:Update', 's3:Delete'):
                self.assertNotIn(text, doc)
        self.assertNotIn("bedrock:InvokeModel", encode(infra.controller()))
        self.assertNotIn("dynamodb:", encode(infra.agent()))
        self.assertIn("EndDate", infra.controller()["Resources"]["Clock"]["Properties"])
