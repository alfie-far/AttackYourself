# /// script
# requires-python = ">=3.11"
# dependencies = ["jsonschema>=4.18,<5"]
# ///
"""Offline conformance examples. No AWS client, agent or application imports."""

import json
import unittest
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


def load(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


formats = FormatChecker()


@formats.checks("date-time", raises=ValueError)
def valid_date(value):
    # The schema constrains UTC syntax. Check real dates even without format extras.
    if isinstance(value, str):
        datetime.fromisoformat(value)
    return True


SCHEMA = load("observation.schema.json")
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=formats)
EXAMPLES = load("examples.json")
BY_ID = {r["id"]: r for r in EXAMPLES}
EVIDENCE = load("evidence.json")


def resolve(record):
    """Resolve a fixture only within its declared World, with no fallback to latest."""
    if record["worldRef"] != EVIDENCE["worldRef"]:
        raise ValueError("Wrong World")
    return EVIDENCE["records"][record["source"]["reference"]]


def by_entity(records):
    """Example general reader. No service names, specialist data or evidence reads."""
    seen = {}
    groups = defaultdict(dict)
    for record in records:
        key = (record["worldRef"], record["id"])
        if seen.setdefault(key, record) != record:
            raise ValueError("Conflicting observation")
        refs = {record["subject"], *(entry["ref"] for entry in record["related"])}
        for ref in refs:
            groups[record["worldRef"], ref][record["id"]] = record["facts"]["category"]
    return groups


class ContractTest(unittest.TestCase):
    def test_schema_and_examples(self):
        Draft202012Validator.check_schema(SCHEMA)
        self.assertEqual(len(BY_ID), len(EXAMPLES))
        for record in EXAMPLES:
            with self.subTest(record=record["id"]):
                VALIDATOR.validate(record)
                core = {k: v for k, v in record.items() if k != "detail"}
                VALIDATOR.validate(core)
                for field in core:
                    self.assertFalse(VALIDATOR.is_valid({k: v for k, v in core.items() if k != field}), field)

    def test_closed_core_and_versioned_extensions(self):
        read = BY_ID["obs-102"]
        for invalid in [
            {"schemaVersion": "0.2"}, {"id": " "}, {"worldRef": "lab"},
            {"subject": "o7"}, {"kind": "aws.s3.GetObject"},
            {"related": read["related"] * 2}, {"related": [{"role": "actor"}]},
            {"source": {"kind": "aws.cloudtrail", "reference": "fixture:object-read@latest"}},
            {"source": {"reference": "fixture:object-read@1"}},
            {"coverage": {}}, {"coverage": {"scope": "page", "status": "partial"}},
            {"occurredAt": "2026-02-30T00:00:00Z"}, {"observedAt": None},
            {"ingestedAt": "2026-12-06T09:25:03"}, {"labels": ["high-risk"]},
            {"facts": {"category": "access"}}, {"facts": {**read["facts"], "risk": "high"}},
            {"detail": {"data": {}}}, {"detail": {"schema": "read", "data": {}}},
            {"detail": {"schema": "read@1", "data": []}},
        ]:
            with self.subTest(change=invalid):
                self.assertFalse(VALIDATOR.is_valid({**read, **invalid}))

    def test_general_reader_uses_only_core_and_survives_redelivery(self):
        original = deepcopy(EXAMPLES)
        core = [{k: v for k, v in r.items() if k != "detail"} for r in EXAMPLES]
        groups = by_entity(core)
        self.assertEqual(groups["lab@7", "storage.bucket:b1"], {
            "obs-100": "inventory", "obs-102": "access",
            "obs-103": "configuration", "obs-104": "inventory",
        })
        self.assertEqual(set(groups["lab@7", "deployment.stack:s1"]), {"obs-100", "obs-101", "obs-104"})
        self.assertEqual(by_entity(list(reversed(EXAMPLES)) + EXAMPLES), groups)
        future = {**BY_ID["obs-102"], "detail": {"schema": "community.request@2", "data": {"extra": [1]}}}
        VALIDATOR.validate(future)
        self.assertEqual(by_entity([future]), by_entity([BY_ID["obs-102"]]))
        self.assertEqual(EXAMPLES, original)

    def test_scope_and_conflicting_copies(self):
        read = BY_ID["obs-102"]
        other = {**read, "worldRef": "lab@8"}
        groups = by_entity([read, other])
        self.assertIn(("lab@8", read["subject"]), groups)
        self.assertIn(("lab@7", read["subject"]), groups)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            by_entity([read, {**read, "subject": "storage.object:other"}])

    def test_evidence_lookup_requires_the_pinned_world_and_version(self):
        first = BY_ID["obs-100"]
        with self.assertRaisesRegex(ValueError, "Wrong World"):
            resolve({**first, "worldRef": "lab@8"})
        missing = {**first["source"], "reference": "fixture:inventory@3"}
        with self.assertRaises(KeyError):
            resolve({**first, "source": missing})

    def test_coverage_is_distinct_from_request_outcome(self):
        state = BY_ID["obs-100"]
        empty = {**state, "id": "empty", "related": [],
                 "source": {**state["source"], "reference": "test:empty@1"},
                 "coverage": {"scope": "mapped-rows", "status": "complete"},
                 "detail": {"schema": "test.count@1", "data": {"count": 0}}}
        VALIDATOR.validate(empty)
        failed = {"scope": "mapped-rows", "status": "failed", "limitations": ["Capture timed out"]}
        self.assertFalse(VALIDATOR.is_valid({**empty, "coverage": failed}))
        receipt = {k: v for k, v in empty.items() if k != "detail"}
        VALIDATOR.validate({**receipt, "id": "timeout", "kind": "report", "coverage": failed,
                            "source": {"kind": "collector", "reference": "test:receipt@1"},
                            "facts": {"category": "inventory", "outcome": "failed"}})
        self.assertEqual(BY_ID["obs-102"]["facts"]["outcome"], "denied")
        self.assertNotEqual(BY_ID["obs-102"]["coverage"].get("status"), "failed")

    def test_specialist_can_recover_pinned_source_meaning(self):
        entities = EVIDENCE["entities"]
        stack = entities["deployment.stack:s1"]
        bucket = entities["storage.bucket:b1"]
        for record in EXAMPLES:
            self.assertEqual(record["worldRef"], EVIDENCE["worldRef"])
            self.assertIn(record["subject"], entities)
            for related in record["related"]:
                self.assertIn(related["ref"], entities)
            raw = resolve(record)
            detail = record["detail"]
            data = detail["data"]
            self.assertTrue(detail["schema"].startswith(record["source"]["kind"] + "."))
            if detail["schema"] == "aws.cloudformation.inventory@1":
                self.assertEqual(raw["schemaVersion"], 1)
                self.assertEqual(raw["source"]["stackArn"], stack)
                self.assertEqual(raw["region"], EVIDENCE["region"])
                self.assertTrue(raw["coverage"]["paginationComplete"])
                self.assertEqual(raw["capturedAt"], record["observedAt"])
                self.assertIsNone(record["occurredAt"])
                self.assertEqual(raw["resources"][0]["name"], bucket)
                for kind in ("lambda", "s3"):
                    self.assertEqual(data[kind], sum(r["type"] == kind for r in raw["resources"]))
                self.assertEqual(data["unsupportedRowCount"], raw["coverage"]["unsupportedRowCount"])
                continue

            self.assertEqual(data, {k: raw[k] for k in data})
            if detail["schema"] == "aws.cloudformation.stack-event@1":
                self.assertEqual(raw["StackId"], stack)
                self.assertEqual(raw["Timestamp"], record["occurredAt"])
                self.assertEqual(data["LogicalResourceId"], entities[record["subject"]])
                self.assertEqual((data["ResourceType"], data["ResourceStatus"]), ("AWS::IAM::Role", "UPDATE_COMPLETE"))
                self.assertEqual(record["facts"], {"category": "identity", "action": "update", "outcome": "succeeded"})
            elif detail["schema"] == "aws.cloudtrail.get-object@1":
                self.assertEqual(raw["eventTime"], record["occurredAt"])
                self.assertEqual(raw["recipientAccountId"], EVIDENCE["accountId"])
                self.assertEqual(raw["awsRegion"], EVIDENCE["region"])
                request = raw["requestParameters"]
                self.assertEqual(request["bucketName"], bucket)
                self.assertEqual(entities[record["subject"]], bucket + "/" + request["key"])
                self.assertEqual({r["role"]: entities[r["ref"]] for r in record["related"]},
                                 {"actor": raw["userIdentity"]["principalId"], "container": bucket})
                self.assertEqual(data, {"eventName": "GetObject", "errorCode": "AccessDenied"})
                self.assertEqual(record["facts"], {"category": "access", "action": "read", "outcome": "denied"})
            elif detail["schema"] == "aws.config.configuration-item@1":
                self.assertEqual(raw["resourceId"], bucket)
                self.assertEqual(raw["accountId"], EVIDENCE["accountId"])
                self.assertEqual(raw["awsRegion"], EVIDENCE["region"])
                self.assertEqual(data["configurationItemStatus"], "OK")
                self.assertEqual(record["coverage"]["status"], "partial")
            else:
                self.fail(f"Missing specialist check for {detail['schema']}")

    def test_late_role_event_belongs_between_equal_snapshots(self):
        first, event, last = (BY_ID[k] for k in ("obs-100", "obs-101", "obs-104"))
        self.assertEqual(first["detail"], last["detail"])
        self.assertNotEqual(first["source"]["reference"], last["source"]["reference"])
        start, end = (datetime.fromisoformat(r["observedAt"]) for r in (first, last))
        self.assertTrue(start < datetime.fromisoformat(event["occurredAt"]) <= end)
        self.assertGreater(datetime.fromisoformat(event["ingestedAt"]), end)


if __name__ == "__main__":
    unittest.main()
