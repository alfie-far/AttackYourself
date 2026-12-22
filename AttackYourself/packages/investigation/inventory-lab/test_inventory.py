"""Offline tests using only synthetic evidence and the standard library."""

import hashlib
import io
import json
import os
import sys
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, call, patch

import index
import run

OWNER = "0" * 12
PREFIX = f"arn:aws:cloudformation:{index.REGION}:{OWNER}:stack/"
SELECTED = "Example/00000000-0000-0000-0000-000000000000"
STACK = PREFIX + SELECTED
BUCKET, KEY, VERSION = "private-bucket", f"stack-descriptions/{SELECTED}/environment.json", "v/opaque+é"
FUNCTION = f"arn:aws:lambda:{index.REGION}:{OWNER}:function:private-probe"
ENV = dict(OWNER=OWNER, BUCKET=BUCKET, KEY=KEY, VERSION=VERSION, STACK_ARN=STACK, AWS_REGION=index.REGION)
CAPTURE = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=5)
BEFORE = CAPTURE - timedelta(days=1)
LAMBDA, S3, ROLE, QUEUE = index.TYPES


def answer(declared, represented):
    return json.dumps(dict(declared=declared, represented=represented))


def reply(text):
    return dict(stopReason="end_turn", usage=dict(inputTokens=100, outputTokens=10),
                output={"message": {"role": "assistant", "content": [{"text": text}]}})


def row(kind, logical):
    return dict(ResourceType=kind, LogicalResourceId=logical, PhysicalResourceId="private-" + logical,
                LastUpdatedTimestamp=BEFORE, ResourceStatus="CREATE_COMPLETE")


class Trial:
    def __init__(self):
        self.cf, self.s3, self.model = Mock(), Mock(), Mock()
        self.context = Mock(invoked_function_arn=FUNCTION)
        self.context.get_remaining_time_in_millis.return_value = 90000
        self.doc = dict(
            schemaVersion=1, capturedAt=CAPTURE.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            accountAlias="unknown", region=index.REGION, securityControls=[],
            resources=[dict(type="lambda", name="private-Worker", purpose="unknown")],
            source=dict(stackArn=STACK, operation="cloudformation:ListStackResources",
                        scope="direct-stack-resources", rows=[
                            dict(type=LAMBDA, logicalId="Worker", physicalId="private-Worker",
                                 disposition="mapped", status="CREATE_COMPLETE")]),
            coverage=dict(paginationComplete=True, pageCount=1, unsupportedRowCount=2,
                          accountAlias="unobserved", securityControls="unobserved",
                          workloadConfiguration="unobserved"))
        self.metadata = dict(VersionId=VERSION, LastModified=CAPTURE)
        self.stack = dict(StackId=STACK, CreationTime=BEFORE, StackStatus="CREATE_COMPLETE")
        self.cf.describe_stacks.return_value = {"Stacks": [self.stack]}
        self.pages = [dict(StackResourceSummaries=[row(LAMBDA, "Worker")], NextToken="more"),
                      dict(StackResourceSummaries=[row(ROLE, "Identity"), row("Custom::Other", "Other")])]
        self.model.converse.side_effect = [reply(t) for t in
                                           (answer(1, 1), answer(0, 0), "READ", answer(1, 0), "READ", answer(0, 0))]

    def execute(self, event=None, **env):
        raw = json.dumps(self.doc).encode()
        self.body = io.BytesIO(raw)
        self.s3.get_object.return_value = {"Body": self.body, "ContentLength": len(raw), **self.metadata}
        self.cf.get_paginator.return_value.paginate.return_value = iter(self.pages)
        clients = {"s3": self.s3, "cloudformation": self.cf, "bedrock-runtime": self.model}
        with patch.dict(os.environ, {**ENV, **env}, clear=True), patch.object(index, "client", clients.get):
            return index.handler({} if event is None else event, self.context)


class Inventory(unittest.TestCase):
    def test_route_leaves_counting_to_code(self):
        t = Trial()
        t.model.converse.side_effect = [reply(v) for v in ("SNAPSHOT", "SNAPSHOT", "READ", "READ")]
        result = t.execute({"mode": "route"})
        self.assertEqual(result["mode"], "route")
        self.assertEqual(result["scores"]["model"], dict(correct=4, incorrect=0, unresolved=0,
                                                         sourceListings=1, readRequests=2, rejected=0))
        self.assertEqual(result["cost"]["modelCalls"], 4)
        for request in t.model.converse.call_args_list:
            self.assertNotIn("directStackCount", str(request))
        t = Trial()
        t.model.converse.side_effect = [reply(v) for v in (answer(1, 1), "READ more", "SNAPSHOT", "SNAPSHOT")]
        result = t.execute({"mode": "route"})
        self.assertEqual(result["scores"]["model"]["unresolved"], 4)
        self.assertEqual(result["scores"]["model"]["rejected"], 4)
        self.assertTrue(all(result["cases"][k]["rejected"] for k in ("role", "queue")))

    def test_same_evidence_separate_decisions_one_listing(self):
        t = Trial()
        result = t.execute()
        self.assertEqual(result["status"], "complete")
        digest = hashlib.sha256(VERSION.encode()).hexdigest()
        self.assertEqual(result["evidence"]["versionSha256"], digest)
        cases, scores, cost = result["cases"], result["scores"], result["cost"]
        self.assertEqual([(c["declared"], c["represented"], c["snapshot"]) for c in cases.values()],
                         [(1, 1, "correct"), (0, 0, "correct"), (1, 0, "unresolved"), (0, 0, "unresolved")])
        self.assertEqual(scores["fixed"], dict(correct=4, incorrect=0, unresolved=0, sourceListings=1))
        self.assertEqual(scores["model"], dict(correct=4, incorrect=0, unresolved=0, sourceListings=1,
                                               readRequests=2, rejected=0))
        self.assertEqual(scores["snapshot"]["sourceListings"], 0)
        self.assertEqual((cost["snapshotReads"], cost["listingPages"], cost["stackChecks"]), (1, 2, 2))
        self.assertEqual((cost["modelCalls"], cost["inputTokens"], cost["outputTokens"]), (6, 600, 60))
        self.assertEqual(cost["estimatedModelUsd"], 0.00003108)
        t.s3.get_object.assert_called_once_with(Bucket=BUCKET, Key=KEY, ExpectedBucketOwner=OWNER, VersionId=VERSION)
        self.assertTrue(t.body.closed)
        self.assertEqual(t.cf.describe_stacks.call_args_list, [call(StackName=STACK)] * 2)
        t.cf.get_paginator.assert_called_once_with("list_stack_resources")
        t.cf.get_paginator.return_value.paginate.assert_called_once_with(StackName=STACK)
        prompts = []
        for request in t.model.converse.call_args_list:
            self.assertEqual(set(request.kwargs), {"modelId", "messages", "inferenceConfig"})
            self.assertEqual(request.kwargs["modelId"], "amazon.nova-micro-v1:0")
            self.assertEqual(request.kwargs["inferenceConfig"], {"temperature": 0, "maxTokens": 64})
            message, = request.kwargs["messages"]
            prompts.append(message["content"][0]["text"])
            self.assertLessEqual(len(prompts[-1].encode()), 512)
        self.assertEqual(["directStackCount" in p for p in prompts], [False, False, False, True, False, True])
        self.assertNotIn(digest, "".join(prompts))
        for secret in [OWNER, BUCKET, KEY, VERSION, STACK, "private-", "Worker", "Identity", "AWS::"]:
            self.assertNotIn(secret, "".join(prompts) + json.dumps(result, ensure_ascii=False))

    def test_wrong_counts_and_lucky_guesses_are_suppressed(self):
        t = Trial()
        t.model.converse.side_effect = [reply(x) for x in (answer(937, 1), "UNKNOWN", answer(1, 0), "EXTRA")]
        result = t.execute()
        self.assertEqual(result["scores"]["model"], dict(correct=0, incorrect=1, unresolved=3,
                                                         sourceListings=0, readRequests=0, rejected=3))
        self.assertNotIn("937", json.dumps(result["cases"]))
        self.assertTrue(result["cases"]["role"]["rejected"])

    def test_model_boundary_and_bounded_rerequests(self):
        invalid = [reply(x) for x in ('{"declared":true,"represented":1}', answer(-1, 0),
                                      '{"declared":0,"declared":1,"represented":1}',
                                      '{"declared":1,"represented":1,"extra":"private"}', "READ private")]
        invalid.append({**reply("READ"), "stopReason": "max_tokens"})
        tool = reply("READ")
        tool["output"]["message"]["content"].append({"toolUse": {}})
        for response in [*invalid, tool]:
            t = Trial()
            t.model.converse.side_effect = [response] * 4
            result = t.execute()
            self.assertEqual(result["scores"]["model"]["rejected"], 4)
            self.assertEqual(result["cost"]["modelCalls"], 4)
            self.assertNotIn("private", json.dumps(result))
        t = Trial()
        t.model.converse.side_effect = [reply("READ")] * 9
        result = t.execute()
        self.assertEqual(result["scores"]["model"]["rejected"], 4)
        self.assertEqual(t.model.converse.call_count, 8)
        self.assertEqual(result["cost"]["outputTokens"], 80)

    def test_service_failure_and_low_time_do_not_retry(self):
        t = Trial()
        t.model.converse.side_effect = TimeoutError("private")
        result = t.execute()
        self.assertEqual(t.model.converse.call_count, 1)
        self.assertEqual(result["cost"]["unmeteredCalls"], 1)
        self.assertIsNone(result["cost"]["estimatedModelUsd"])
        self.assertEqual(result["scores"]["fixed"]["correct"], 4)
        self.assertNotIn("private", json.dumps(result))
        t = Trial()
        t.context.get_remaining_time_in_millis.return_value = 19000
        self.assertEqual(t.execute()["scores"]["model"]["unresolved"], 4)
        t.model.converse.assert_not_called()

    def test_scope_and_missing_evidence_stop_before_inference(self):
        for mutation in [
            lambda t: t.metadata.update(VersionId="other"), lambda t: t.metadata.update(LastModified=BEFORE),
            lambda t: t.metadata.update(ContentLength=index.MAX_BYTES + 1),
            lambda t: t.doc.update(capturedAt=BEFORE.isoformat(timespec="milliseconds").replace("+00:00", "Z")),
            lambda t: t.doc.update(schemaVersion=True), lambda t: t.doc.update(region="elsewhere"),
            lambda t: t.doc["coverage"].update(pageCount=True),
            lambda t: t.doc["coverage"].update(paginationComplete=False),
            lambda t: t.doc["coverage"].update(unsupportedRowCount=0),
            lambda t: t.doc["source"].update(scope="nested"), lambda t: t.doc["source"].update(stackArn="other"),
            lambda t: t.doc["source"]["rows"][0].update(disposition="excluded-status"),
            lambda t: t.doc.update(resources=[]), lambda t: t.stack.update(StackId="replacement"),
            lambda t: t.stack.update(StackStatus="UPDATE_IN_PROGRESS"),
            lambda t: t.stack.update(LastUpdatedTime=CAPTURE + timedelta(seconds=1)),
            lambda t: t.pages[0]["StackResourceSummaries"][0].update(PhysicalResourceId="replacement"),
            lambda t: t.pages[1]["StackResourceSummaries"][0].update(LastUpdatedTimestamp=CAPTURE + timedelta(seconds=1)),
            lambda t: t.pages[1].update(NextToken="more"), lambda t: t.pages.pop(),
            lambda t: t.pages[1]["StackResourceSummaries"].append(row(S3, "Worker")),
            lambda t: t.pages[1]["StackResourceSummaries"].append(row(S3, "New")),
        ]:
            with self.subTest(line=mutation.__code__.co_firstlineno):
                t = Trial()
                mutation(t)
                result = t.execute()
                self.assertEqual(result["status"], "unresolved")
                self.assertNotIn("cases", result)
                t.model.converse.assert_not_called()
                self.assertTrue(t.body.closed)

    def test_page_ceiling_and_post_comparison_revision(self):
        t = Trial()
        t.pages = [dict(StackResourceSummaries=[], NextToken=str(i)) for i in range(10)]
        self.assertEqual(t.execute()["cost"]["listingPages"], 8)
        t.model.converse.assert_not_called()
        t = Trial()
        t.cf.describe_stacks.side_effect = [{"Stacks": [t.stack]},
                                           {"Stacks": [{**t.stack, "StackStatus": "UPDATE_COMPLETE"}]}]
        result = t.execute()
        self.assertEqual((result["status"], result["stage"]), ("unresolved", "recheck"))
        self.assertNotIn("cases", result)
        self.assertEqual(result["cost"]["modelCalls"], 6)

    def test_wrong_scope_or_arbitrary_invocation_makes_no_requests(self):
        for kwargs in [dict(OWNER="1" * 12), dict(KEY="*"), dict(AWS_REGION="other"), dict(VERSION="null"),
                       dict(event={"command": "read"}), dict(STACK_ARN=STACK + "*"),
                       dict(event={"mode": "route", "source": "other"})]:
            t = Trial()
            self.assertEqual(t.execute(**kwargs)["stage"], "scope")
            t.s3.get_object.assert_not_called()
            t.model.converse.assert_not_called()


class Runner(unittest.TestCase):
    def setUp(self):
        self.err = self.enterContext(patch("sys.stderr", new_callable=io.StringIO))
        self.sts, self.cf, self.s3, self.function = Mock(), Mock(), Mock(), Mock()
        self.sts.get_caller_identity.return_value = {"Account": OWNER}
        self.s3.head_object.return_value = dict(VersionId=VERSION, ContentLength=1234)
        self.publisher = dict(StackId=PREFIX + "StackDescription/fixture", StackStatus="CREATE_COMPLETE",
                              Parameters=[dict(ParameterKey="ObservedStack", ParameterValue=SELECTED)],
                              Outputs=[dict(OutputKey=k, OutputValue=v) for k, v in {
                                  "DescriptorBucket": BUCKET, "DescriptorKey": KEY,
                                  "DescriptorObjectArn": f"arn:aws:s3:::{BUCKET}/{KEY}"}.items()])
        self.cf.describe_stacks.side_effect = lambda StackName: {
            "Stacks": [self.publisher if StackName == "StackDescription" else self.deployed]}
        self.cf.create_stack.side_effect = self.create
        self.function.invoke.return_value = {"StatusCode": 200, "Payload": io.BytesIO(json.dumps(
            Trial().execute()).encode())}
        clients = {"sts": self.sts, "cloudformation": self.cf, "s3": self.s3, "lambda": self.function}
        mock = patch.object(index, "client", side_effect=lambda service, **kw: clients[service])
        mock.start()
        self.addCleanup(mock.stop)

    def create(self, StackName, Tags, **kwargs):
        self.assertTrue(self.err.getvalue().endswith(f"InventoryLabRun={Tags[0]['Value']}\n"))
        self.deployed = dict(StackId=PREFIX + StackName + "/unique", StackStatus="CREATE_COMPLETE", Tags=Tags,
                             Outputs=[dict(OutputKey="FunctionArn", OutputValue=FUNCTION)])
        return {"StackId": self.deployed["StackId"]}

    def test_inline_template_and_iam_scope(self):
        body = run.template(OWNER, BUCKET, KEY, VERSION, STACK)
        self.assertLess(len(json.dumps(body).encode()), 32768)
        resources = body["Resources"]
        self.assertEqual(set(resources), {"Role", "Probe"})
        props = resources["Probe"]["Properties"]
        self.assertEqual([props[k] for k in ("Runtime", "Handler", "Timeout", "MemorySize")],
                         ["python3.13", "index.handler", 120, 256])
        compile(props["Code"]["ZipFile"], "index.py", "exec")
        self.assertEqual(props["Environment"]["Variables"]["VERSION"], VERSION)
        role = resources["Role"]["Properties"]
        self.assertNotIn("ManagedPolicyArns", role)
        policy, = role["Policies"]
        s3, cf, model = policy["PolicyDocument"]["Statement"]
        self.assertEqual(s3, dict(Effect="Allow", Action="s3:GetObjectVersion", Resource=f"arn:aws:s3:::{BUCKET}/{KEY}",
                                  Condition={"StringEquals": {"s3:VersionId": VERSION, "s3:ResourceAccount": OWNER}}))
        self.assertEqual(cf["Resource"], STACK)
        self.assertEqual(cf["Action"], ["cloudformation:DescribeStacks", "cloudformation:ListStackResources"])
        self.assertEqual(model["Action"], "bedrock:InvokeModel")
        self.assertEqual(model["Resource"], [f"arn:aws:bedrock:{index.REGION}::foundation-model/{index.MODEL}",
                                             f"arn:aws:bedrock:{index.REGION}:{OWNER}:project/default"])

    def test_account_and_publisher_guard(self):
        for value in ["", "1" * 12]:
            self.assertEqual(run.run(value)["stage"], "account")
        self.cf.describe_stacks.assert_not_called()
        self.publisher["Outputs"][2]["OutputValue"] = "wrong"
        self.assertEqual(run.run(OWNER)["stage"], "binding")
        self.s3.head_object.assert_not_called()
        self.cf.create_stack.assert_not_called()

    def test_one_synchronous_invoke_and_teardown(self):
        with patch.object(sys, "argv", ["run.py", "--account", OWNER]), patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(run.main(), 0)
        result = json.loads(out.getvalue())
        self.assertRegex(self.err.getvalue(), r"^InventoryLabRun=[a-f0-9]{32}\n$")
        self.assertNotIn(self.deployed["Tags"][0]["Value"], out.getvalue())
        self.assertEqual((result["status"], result["cleanup"]), ("complete", "deleted"))
        self.s3.head_object.assert_called_once_with(Bucket=BUCKET, Key=KEY, ExpectedBucketOwner=OWNER)
        self.function.invoke.assert_called_once_with(FunctionName=FUNCTION, InvocationType="RequestResponse", Payload=b"{}")
        self.cf.delete_stack.assert_called_once_with(StackName=self.deployed["StackId"])
        self.assertEqual(self.cf.get_waiter.call_args_list,
                         [call("stack_create_complete"), call("stack_delete_complete")])
        self.assertNotIn("private", json.dumps(result))

    def test_cleanup_after_interrupt_and_unconfirmed_delete(self):
        self.function.invoke.side_effect = KeyboardInterrupt()
        self.assertEqual(run.run(OWNER), {"status": "unresolved", "stage": "invocation", "cleanup": "deleted"})
        self.cf.delete_stack.assert_called_once_with(StackName=self.deployed["StackId"])
        self.cf.delete_stack.side_effect = RuntimeError("private")
        self.assertEqual(run.run(OWNER)["cleanup"], "unconfirmed")

    def test_route_flag_only_selects_the_predefined_mode(self):
        run.run(OWNER, route=True)
        self.function.invoke.assert_called_once_with(FunctionName=FUNCTION, InvocationType="RequestResponse",
                                                     Payload=b'{"mode":"route"}')

    def test_lost_create_receipt_requires_unique_tag_for_recovery(self):
        def lost(**kwargs):
            self.create(**kwargs)
            if unrelated:
                self.deployed["Tags"] = []
            raise TimeoutError("private")
        self.cf.create_stack.side_effect = lost
        unrelated = True
        self.assertEqual(run.run(OWNER)["cleanup"], "unconfirmed")
        self.cf.delete_stack.assert_not_called()
        unrelated = False
        self.assertEqual(run.run(OWNER)["cleanup"], "deleted")
        self.cf.delete_stack.assert_called_once_with(StackName=self.deployed["StackId"])
        self.function.invoke.assert_not_called()


class Client(unittest.TestCase):
    def test_single_attempt_and_fixed_region(self):
        boto3, config = Mock(), Mock()
        with patch.dict(sys.modules, {"boto3": boto3, "botocore.config": config}):
            index.client("bedrock-runtime")
        config.Config.assert_called_once_with(connect_timeout=2, read_timeout=6, retries={"total_max_attempts": 1},
                                              ignore_configured_endpoint_urls=True)
        boto3.client.assert_called_once_with("bedrock-runtime", region_name="ap-southeast-2",
                                             config=config.Config.return_value)


if __name__ == "__main__":
    unittest.main()
