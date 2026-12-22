"""Contract tests use imaginary evidence. They cannot validate a live investigation."""
import hashlib
import json
import unittest
from unittest.mock import Mock
from history import instant, history_label, retrospective, REGION, MODEL
from history_run import collect, reader

ACCOUNT = "000000000000"
TARGET = "Synthetic/00000000-0000-0000-0000-000000000000"
STACK = f"arn:aws:cloudformation:{REGION}:{ACCOUNT}:stack/{TARGET}"
KEY = f"stack-descriptions/{TARGET}/environment.json"
T = ["2026-01-01T00:30:00Z", "2026-01-01T01:30:00Z",
     "2026-01-02T00:30:00Z", "2026-01-02T01:30:00Z"]


def event(i, stamp):
    return dict(StackId=STACK, EventId=str(i), Timestamp=stamp, LogicalResourceId="example",
                ResourceType="AWS::IAM::Role", ResourceStatus="UPDATE_COMPLETE")


def descriptor(stamp):
    return {
        "capturedAt": stamp.replace("Z", ".000Z"), "region": REGION, "schemaVersion": 1,
        "accountAlias": "unknown", "securityControls": [],
        "source": {"stackArn": STACK, "scope": "direct-stack-resources",
                   "operation": "cloudformation:ListStackResources",
                   "rows": [dict(logicalId="Alpha", physicalId="private-name", disposition="mapped",
                                 status="CREATE_COMPLETE", type="AWS::Lambda::Function")]},
        "coverage": dict(paginationComplete=True, pageCount=1, unsupportedRowCount=2,
                         accountAlias="unobserved", securityControls="unobserved",
                         workloadConfiguration="unobserved"),
        "resources": [dict(type="lambda", name="private-name", purpose="unknown")]}


class Fixture:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.prompts = []
        self.calls = []
        self.objects = {f"opaque+é/{i}": json.dumps(descriptor(t)).encode() for i, t in enumerate(T)}

    async def __call__(self, *, service_name, operation_name, region_name, params):
        assert region_name == REGION
        self.calls.append(operation_name)
        if operation_name == "GetCallerIdentity":
            return {"Account": ACCOUNT}
        if operation_name == "DescribeStacks":
            if params["StackName"] == "StackDescription":
                settings = dict(DescriptorKey=KEY, DescriptorBucket="example",
                                DescriptorObjectArn=f"arn:aws:s3:::example/{KEY}")
                return {"Stacks": [{"StackId": STACK.replace(TARGET, "StackDescription/fixture"),
                                    "StackStatus": "CREATE_COMPLETE",
                                    "Outputs": [{"OutputKey": k, "OutputValue": v} for k, v in settings.items()],
                                    "Parameters": [{"ParameterKey": "ObservedStack", "ParameterValue": TARGET}]}]}
            assert params["StackName"] == STACK
            return {"Stacks": [{"StackId": STACK, "StackStatus": "UPDATE_COMPLETE",
                                "CreationTime": "2025-01-01T00:00:00Z",
                                "LastUpdatedTime": "2026-01-01T01:00:00Z"}]}
        if operation_name == "ListObjectVersions":
            return {"Versions": [{"Key": KEY, "LastModified": t, "VersionId": v, "Size": len(self.objects[v])}
                                 for v, t in zip(self.objects, T)]}
        if operation_name == "GetObject":
            assert params["Key"] == KEY and params["ExpectedBucketOwner"] == ACCOUNT
            v = params["VersionId"]
            return {"VersionId": v, "ContentLength": len(self.objects[v]), "Body": self.objects[v]}
        if operation_name == "Converse":
            assert params["modelId"] == MODEL and params["inferenceConfig"]["maxTokens"] == 12
            self.prompts.append(params["messages"][0]["content"][0]["text"])
            return dict(stopReason="end_turn", output={"message": {"role": "assistant",
                                                                     "content": [{"text": next(self.answers)}]}},
                        usage={"inputTokens": 100, "outputTokens": 2})
        if operation_name == "DescribeStackEvents":
            if "NextToken" in params:
                return {"StackEvents": [event(1, T[0])]}
            return {"NextToken": "more", "StackEvents": [event(2, T[1]), event(2, T[1])]}
        if operation_name == "ListStackResources":
            return {"StackResourceSummaries":[]}
        raise AssertionError(operation_name)


class HistoryTest(unittest.IsolatedAsyncioTestCase):
    async def test_reject_inconsistent_declarations_and_duplicate_json_keys(self):
        for change in [
            lambda d: d.update(accountAlias="observed"), lambda d: d.update(securityControls=[{}]),
            lambda d: d["coverage"].pop("workloadConfiguration"),
            lambda d: d["coverage"].update(securityControls="observed"),
            lambda d: d["source"]["rows"][0].update(logicalId=""),
            lambda d: d["source"]["rows"][0].update(physicalId=42),
            lambda d: d["source"]["rows"][0].update(type="AWS::IAM::Role"),
            lambda d: d["source"]["rows"].append(dict(d["source"]["rows"][0], logicalId="A")),
            lambda d: d["resources"][0].update(purpose="unsupported"),
            lambda d: d["resources"][0].pop("purpose"),
            lambda d: d["resources"][0].update(extra="field"),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                f, doc = Fixture([]), descriptor(T[0])
                change(doc)
                f.objects[next(iter(f.objects))] = json.dumps(doc).encode()
                with self.assertRaises(ValueError):
                    await retrospective(f, ACCOUNT)
                self.assertFalse(f.prompts)
        f = Fixture([])
        key = next(iter(f.objects))
        f.objects[key] = f.objects[key].replace(b'"pageCount": 1', b'"pageCount": 0, "pageCount": 1')
        with self.assertRaisesRegex(ValueError, "Duplicate key"):
            await retrospective(f, ACCOUNT)

    def test_conflicting_event_ids_across_resources_or_windows(self):
        first = event(2, T[1])
        self.assertEqual(history_label([event(1, T[0]), first, first.copy()], instant(T[0]), instant(T[1])), 1)
        for change in (dict(LogicalResourceId="other"), dict(Timestamp=T[3]), dict(ResourceStatus="OTHER"),
                       dict(ResourceType="AWS::S3::Bucket"), dict(EventId=""), dict(LogicalResourceId=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                history_label([event(1, T[0]), first, dict(first, **change)], instant(T[0]), instant(T[1]))

    async def test_missing_or_conflicting_evidence_stops_the_run(self):
        for problem in ("truncated", "marker", "extra", "wrong-version", "partial", "repeat", "revision"):
            with self.subTest(problem=problem):
                f = Fixture(["EVENTS", "EVENTS"])

                async def changed(**kwargs):
                    data = await f(**kwargs)
                    op = kwargs["operation_name"]
                    if op == "ListObjectVersions":
                        if problem == "truncated":
                            data["IsTruncated"] = True
                        if problem == "marker":
                            data["DeleteMarkers"] = [{}]
                        if problem == "extra":
                            data["Versions"].append(dict(data["Versions"][0], Size=20000, VersionId="oversized"))
                    if op == "GetObject":
                        if problem == "wrong-version":
                            data["VersionId"] = "other"
                        if problem == "partial":
                            doc = json.loads(data["Body"])
                            doc["coverage"]["paginationComplete"] = False
                            data["Body"] = json.dumps(doc)
                    if op == "DescribeStackEvents" and problem == "repeat":
                        data["NextToken"] = "more"
                    if op == "DescribeStacks" and problem == "revision" and f.calls.count(op) == 3:
                        data["Stacks"][0]["LastUpdatedTime"] = "2026-01-03T00:00:00Z"
                    return data

                with self.assertRaises(ValueError):
                    await retrospective(changed, ACCOUNT)
                if problem not in ("repeat", "revision"):
                    self.assertFalse(f.prompts)

    async def test_codespaces_adapter_consumes_bounded_pages(self):
        session = Mock()
        c = session.client.return_value
        c.meta.method_to_api_mapping = {"describe_stack_events": "DescribeStackEvents"}
        pages = c.get_paginator.return_value.paginate
        rows = [event(1, T[0]), event(2, T[1])]
        pages.return_value = [{"StackEvents": rows[:1], "NextToken": "page2"}, {"StackEvents": rows[1:]}]
        api = reader(session, object())
        args = dict(service_name="cloudformation", operation_name="DescribeStackEvents",
                    region_name=REGION, params={"StackName": STACK})
        self.assertEqual(await api(**args), {"StackEvents": rows})
        pages.assert_called_once_with(StackName=STACK)
        pages.return_value = [{"StackEvents": [], "NextToken": str(i)} for i in range(12)]
        with self.assertRaises(ValueError):
            await api(**args)

    def test_page_shapes_and_complete_continuation_chains(self):
        final = {"StackEvents": []}
        first = dict(final, NextToken="next")
        for pages in ([], [{}], [{"StackEvents": None}], [{"StackEvents": [1]}], [first], [first, first],
                      [dict(final, NextToken="")], [final, final],
                      [dict(final, NextToken=str(i)) for i in range(12)] + [final]):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                collect(pages, "StackEvents")
        chain = [dict(final, NextToken=str(i)) for i in range(11)] + [final]
        self.assertEqual(collect(chain, "StackEvents"), final)
        s3 = dict(Versions=[], IsTruncated=False)
        more = dict(s3, IsTruncated=True, NextKeyMarker=KEY, NextVersionIdMarker="v1")
        second = dict(more, KeyMarker=KEY, VersionIdMarker="v1", NextVersionIdMarker="v2")
        self.assertEqual(collect([more, second, dict(s3, KeyMarker=KEY, VersionIdMarker="v2")], "Versions"),
                         {"Versions": []})
        for pages in ([more], [dict(more, IsTruncated=False)], [dict(s3, NextVersionIdMarker="orphan")],
                      [dict(s3, IsTruncated=True, NextKeyMarker=KEY), s3], [more, more, s3],
                      [dict(more, NextVersionIdMarker=""), s3], [dict(s3, DeleteMarkers=[{}])],
                      [more, dict(s3, KeyMarker=KEY, VersionIdMarker="mismatch")]):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                collect(pages, "Versions")

    async def test_codespaces_adds_pinned_version_digests_only_to_the_report(self):
        f, session = Fixture(["EVENTS", "EVENTS"]), Mock()
        client = session.client.return_value
        client.meta.method_to_api_mapping = {"get_object": "GetObject"}
        adapter = reader(session, object())

        async def api(**kwargs):
            data = await f(**kwargs)
            if kwargs["operation_name"] == "GetObject":
                client.get_object.return_value = data
                return await adapter(**kwargs)
            return data

        result = await retrospective(api, ACCOUNT)
        digests = [hashlib.sha256(v.encode()).hexdigest() for v in f.objects]
        self.assertEqual([c["versionSha256"] for c in result["cases"]], [digests[:2], digests[2:]])
        for digest in digests:
            self.assertNotIn(digest, "".join(f.prompts))
        self.assertNotIn("opaque", json.dumps(result) + "".join(f.prompts))

    async def test_unavailable_calls_and_missing_fields_preserve_fixed_results(self):
        f = Fixture(["EVENTS", "EVENTS", "NO"])

        async def broken(**kwargs):
            data = await f(**kwargs)
            if kwargs["operation_name"] == "Converse":
                if len(f.prompts) == 1:
                    del data["output"]
                if len(f.prompts) == 3:
                    raise TimeoutError("private")
            return data

        result = await retrospective(broken, ACCOUNT, True)
        first, second = result["cases"]
        self.assertEqual([first["fixed"], second["fixed"]], ["YES", "NO"])
        self.assertEqual([first["accepted"], second["accepted"]], ["UNKNOWN", "UNKNOWN"])
        self.assertEqual((first["selected"], second["proposed"]), ("INVALID", "UNAVAILABLE"))
        self.assertEqual(first["usage"], [dict(inputTokens=100, outputTokens=2)])
        self.assertIsNone(second["usage"][-1])
        self.assertEqual((result["rejected"], len(f.prompts)), (2, 3))
        self.assertNotIn("private", json.dumps(result))

    async def test_earlier_boundary_and_duplicated_event(self):
        f = Fixture(["EVENTS", "EVENTS", "YES", "not a valid reply"])
        first, second = (await retrospective(f, ACCOUNT, True))["cases"]
        self.assertEqual((first["matchedRoleEvents"], second["matchedRoleEvents"]), (1, 0))
        self.assertEqual((first["accepted"], second["accepted"]), ("YES", "UNKNOWN"))
        self.assertEqual((first["routed"], second["routed"]), ("YES", "NO"))
        self.assertEqual(f.calls.count("DescribeStackEvents"), 2)
        self.assertEqual(f.calls[:f.calls.index("DescribeStackEvents")].count("Converse"), 2)
        self.assertEqual(f.prompts[0], f.prompts[1])
        for private in (ACCOUNT, TARGET, "example", "private-name", "2026-"):
            self.assertNotIn(private, "".join(f.prompts))

    async def test_current_is_insufficient_and_answer_key_is_hidden(self):
        f = Fixture(["CURRENT", "CURRENT", "NO", "UNKNOWN"])
        results = (await retrospective(f, ACCOUNT, True))["cases"]
        self.assertEqual(f.calls.count("ListStackResources"), 1)
        self.assertEqual(f.prompts[2], f.prompts[3])
        self.assertEqual([x["routed"] for x in results], ["UNKNOWN","UNKNOWN"])
        self.assertNotIn("matchingStackEvents", f.prompts[2])
        self.assertEqual(results[0]["accepted"], "UNKNOWN")
        self.assertTrue(results[0]["rejected"])
        f = Fixture(["CURRENT", "CURRENT"])
        await retrospective(f, ACCOUNT)
        self.assertNotIn("ListStackResources", f.calls)

    async def test_router_has_no_verdict_prompt(self):
        f = Fixture(["EVENTS","EVENTS"])
        results = (await retrospective(f, ACCOUNT))["cases"]
        self.assertNotIn("versionSha256", results[0])
        self.assertEqual(len(f.prompts), 2)
        self.assertEqual([x["routed"] for x in results], ["YES","NO"])

    async def test_wrong_owner_stops_before_reading(self):
        f = Fixture([])
        with self.assertRaises(ValueError):
            await retrospective(f, "111111111111")
        self.assertEqual(f.calls, ["GetCallerIdentity"])

    def test_no_early_record_is_inconclusive(self):
        self.assertIsNone(history_label([event(3,T[1])], instant(T[0]), instant(T[1])))
