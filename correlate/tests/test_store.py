from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from correlate.fixtures import Lab
from correlate.store import Store, TRUST, WRITES
from perceive.observations import encode, instant, unique_json


class StoreTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "store"
        self.lab = Lab()
        self.db = self.reopen()
        self.db.observe(self.lab.point("one"))

    def reopen(self):
        db = Store(self.path, self.lab.a, now=self.lab.now)
        self.addCleanup(db.close)
        return db

    def observe(self, name):
        self.lab.advance(5)
        self.db.observe(self.lab.point(name))

    def test_private_single_writer_scope_and_baseline(self):
        self.db.establish("one")
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        with self.assertRaises(BlockingIOError):
            self.reopen()
        row = self.db.latest(WRITES)
        self.assertEqual(row["revision"], 1)
        self.assertEqual(unique_json(row["conclusion"]), dict(bindingApproved=True, destinationApproved=True,
                                                           putObjectGrants="only-approved"))
        self.assertIn("effective access", row["limitations"])
        self.assertEqual(row["approval"], self.lab.a.pin)
        self.assertEqual(len(self.db.reverse(self.lab.a.role_arn, "role.identity")), 2)
        self.db.close()
        with self.assertRaises(ValueError):
            Store(self.path, replace(self.lab.a, review="another review"))
        self.path.chmod(0o644)
        with self.assertRaises(ValueError):
            self.reopen()

    def test_complete_description_comparison_and_late_event(self):
        self.db.establish("one")
        self.lab.advance()
        event = self.lab.event("earlier", "function")
        self.lab.function["Description"] = "New description"
        self.observe("edit")
        report = self.db.report()
        self.assertEqual([d["outcome"] for d in report["decision"]], ["retain", "retain"])
        self.assertTrue(all(d["input"] == "edit" and "description" in d["reason"] for d in report["decision"]))
        self.db.consume(event)
        self.assertEqual(self.db.report()["decision"][-1]["outcome"], "historical-gap")
        self.assertEqual(self.db.reliance(WRITES), "supported")

    def test_broad_missing_and_moved_grants_reopen_writes_only(self):
        self.db.establish("one")
        original = self.db.latest(WRITES)["conclusion"]
        self.lab.grant["Resource"] = "*"
        self.observe("broad")
        self.lab.inline.clear()
        self.observe("none")
        self.lab.function["Environment"]["Variables"]["DESCRIPTOR_KEY"] = "control/unused.json"
        self.lab.grant["Resource"] = self.lab.extra
        self.lab.inline["Grant"] = {"Statement": self.lab.grant}
        self.observe("moved")
        report = self.db.report()
        self.assertEqual(len(report["drafts"]), 1)
        self.assertEqual(report["drafts"][0]["inputs"], 3)
        self.assertEqual(report["drafts"][0]["max_calls"], 0)
        self.assertEqual(report["outstanding"][-1]["matched"], ["function.destination", "role.permissions"])
        self.assertEqual(self.db.latest(WRITES)["conclusion"], original)
        self.assertEqual(self.db.reliance(WRITES), "review")
        self.assertEqual(self.db.reliance(TRUST), "supported")
        self.assertFalse(self.lab.invocations)

    def test_role_rebinding_and_replacement(self):
        self.db.establish("one")
        self.lab.function["Role"] += "Other"
        self.observe("rebind")
        self.assertEqual(self.db.open(TRUST), [])
        self.assertEqual(self.db.report()["outstanding"][0]["matched"], ["function.binding"])
        self.lab.role["RoleId"] = "AROA99999999999999999"
        self.observe("replacement")
        self.assertEqual(self.db.reliance(TRUST), "review")
        self.assertIn("role.identity", self.db.report()["outstanding"][-1]["matched"])
        with self.assertRaises(ValueError):
            self.db.resolve(WRITES, self.db.open(WRITES), "replacement")

    def test_trust_change_is_independent(self):
        self.db.establish("one")
        self.lab.role["AssumeRolePolicyDocument"]["Statement"][0]["Principal"]["Service"] = "other.example"
        self.observe("trust")
        self.assertEqual(self.db.reliance(WRITES), "supported")
        self.assertEqual(self.db.report()["outstanding"][0]["matched"], ["role.trust"])

    def test_discovery_requires_verified_trigger_and_index(self):
        self.lab.advance()
        self.db.consume(self.lab.event("other", stack=self.lab.a.observed_stack))
        self.db.consume(self.lab.event("replacement", physical="anything"))
        self.assertEqual([d["outcome"] for d in self.db.report()["decision"]], ["ignore", "gap"])
        self.assertEqual(self.db.report()["drafts"], [])
        self.db.consume(self.lab.event("real"))
        self.db.consume(self.lab.event("also-real"))
        self.assertEqual([d["inputs"] for d in self.db.report()["drafts"]], [2])
        self.assertFalse(self.db.latest(WRITES))
        self.assertFalse(self.lab.invocations)
        self.db.db.execute("DROP INDEX affected")
        self.db.consume(self.lab.event("index-missing"))
        self.assertEqual(self.db.report()["decision"][-1]["outcome"], "gap")

    def test_missing_evidence_scope_and_staleness(self):
        self.db.establish("one")
        self.lab.list_role_policies = Mock(return_value={"PolicyNames": [], "IsTruncated": True})
        self.observe("incomplete")
        self.assertEqual(self.db.reliance(WRITES), "suspended")
        self.assertEqual(self.db.reliance(TRUST), "supported")
        with self.assertRaises(ValueError):
            self.db.resolve(WRITES, self.db.open(WRITES), "incomplete")
        self.lab.advance(901)
        self.assertEqual(self.db.reliance(TRUST), "stale")
        self.assertEqual(self.db.reliance(WRITES), "stale")
        with self.assertRaises(ValueError):
            self.db.observe(dict(self.lab.point("foreign"), world="another-world"))

    def test_no_verified_binding_no_baseline(self):
        self.lab.function["Role"] += "Other"
        self.observe("unverified")
        self.db.consume(self.lab.event("signal"))
        self.assertEqual(self.db.report()["outstanding"][0]["outcome"], "gap")
        self.assertFalse(self.db.report()["drafts"])
        with self.assertRaises(ValueError):
            self.db.establish("unverified")

    def test_role_status_unknown_fields_and_rollback_do_not_clear_work(self):
        self.db.establish("one")
        self.lab.advance()
        self.db.consume(self.lab.event("status"))
        self.assertEqual(len(self.db.report()["outstanding"]), 2)
        self.assertTrue(all(d["outcome"] == "gap" for d in self.db.report()["outstanding"]))
        self.db.consume(self.lab.event("rollback", status="UPDATE_ROLLBACK_COMPLETE"))
        self.observe("harmless")
        self.assertEqual(len(self.db.open(WRITES)), 2)
        self.assertEqual(self.db.reliance(TRUST), "suspended")
        self.db.resolve(TRUST, self.db.open(TRUST), "harmless")
        self.assertEqual(self.db.reliance(TRUST), "supported")
        self.assertEqual(self.db.reliance(WRITES), "suspended")

    def test_exact_resolution_successor_and_late_work_survive_restart(self):
        self.db.establish("one")
        self.lab.advance()
        self.db.consume(self.lab.change())
        first = self.db.open(WRITES)
        self.observe("broad")
        with self.assertRaises(ValueError):
            self.db.resolve(WRITES, first, "broad")
        with self.assertRaises(ValueError):
            self.db.resolve(WRITES, self.db.open(WRITES), "one")
        self.lab.advance()
        self.db.consume(self.lab.event("new", "policy"))
        with self.assertRaises(ValueError):
            self.db.resolve(WRITES, self.db.open(WRITES), "broad")
        self.observe("fresh")
        ids = self.db.open(WRITES)
        self.assertEqual(self.db.resolve(WRITES, ids, "fresh"), 2)
        self.db.close()
        self.db = self.reopen()
        self.assertEqual(self.db.latest(WRITES)["predecessor"], 1)
        self.assertEqual(unique_json(self.db.latest(WRITES)["conclusion"])["putObjectGrants"], "outside-approval")
        self.assertEqual(len(self.db.report()["resolution"]), len(ids))
        self.assertEqual(len(self.db.report()["assessment"]), 3)
        self.assertEqual(self.db.reverse(self.lab.a.role_arn, "role.permissions")[0]["revision"], 2)
        self.lab.advance()
        self.db.consume(self.lab.event("next", "policy"))
        self.assertEqual(self.db.report()["outstanding"][0]["revision"], 2)
        self.lab.advance()
        self.db.consume(self.lab.event("late", "policy", when=instant(self.db.point("one")["as_of"])))
        self.assertEqual(len(self.db.open(WRITES)), 1)
        with self.assertRaises(ValueError):
            self.db.resolve(WRITES, ids, "fresh")

    def test_verification_duplicate_and_conflict_preserve_original(self):
        self.db.establish("one")
        self.lab.advance()
        original = self.lab.event("same")
        self.assertTrue(self.db.consume(original))
        self.db.close()
        self.db = self.reopen()
        self.assertFalse(self.db.consume(original))
        for item in (self.lab.event("same", status="UPDATE_FAILED"), dict(original, id="not-the-id"),
                     dict(original, evidence="{}"), dict(original, body=original["body"].replace("aws-", "wrong-"))):
            with self.assertRaises(ValueError):
                self.db.consume(item)
        report = self.db.report()
        self.assertEqual(len(report["rejection"]), 4)
        self.assertEqual(len(report["receipt"]), 2)
        self.assertEqual(encode(report["receipt"][1]["body"]["body"]), original["body"])


    def test_pagination_counts_are_provenance_only(self):
        self.db.establish("one")
        self.lab.list_role_policies = Mock(side_effect=[
            dict(PolicyNames=[], IsTruncated=True, Marker="page2"),
            dict(PolicyNames=["InventoryObject"], IsTruncated=False)])
        self.observe("two-pages")
        self.assertEqual(self.db.point()["facts"]["role.permissions"]["pages"]["inline"], 2)
        self.assertEqual(self.db.reliance(WRITES), "supported")
        self.assertFalse(self.db.open(WRITES))

    def test_conflicting_tie_is_quarantined_until_newer_point_and_resolution(self):
        self.db.establish("one")
        self.lab.grant["Resource"] = "*"
        for identity in ("one", "two"):
            with self.assertRaisesRegex(ValueError, "conflicting point"):
                self.db.observe(self.lab.point(identity))
        self.assertEqual(self.db.point()["id"], "one")
        self.assertEqual(self.db.reliance(WRITES), "suspended")
        self.assertEqual(self.db.reliance(TRUST), "supported")
        self.assertEqual(len(self.db.report()["rejection"]), 2)
        with self.assertRaises(ValueError):
            self.db.resolve(WRITES, self.db.open(WRITES), "one")
        self.db.close()
        self.db = self.reopen()
        self.assertEqual(self.db.reliance(WRITES), "suspended")
        self.observe("later")
        self.db.resolve(WRITES, self.db.open(WRITES), "later")
        self.assertEqual(self.db.reliance(WRITES), "supported")
