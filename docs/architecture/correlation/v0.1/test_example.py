"""Regression cases for the local Correlate contract."""

import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import example as ex


class CorrelationTests(unittest.TestCase):
    def setUp(self):
        self.db = ex.journal()
        self.addCleanup(self.db.close)
        ex.seed(self.db, ex.WRITE, ex.TRUST)

    def rows(self, table):
        return list(self.db.execute("SELECT * FROM " + table))

    def test_same_role_different_premises(self):
        for field, write, trust in [("permissions", "review", "unaffected"),
                                     ("trust", "unaffected", "review"),
                                     ("description", "unaffected", "unaffected")]:
            self.assertEqual(ex.correlate(self.db, ex.comparison(field, field)),
                             {ex.WRITE: write, ex.TRUST: trust})
        self.assertEqual(len(self.rows("mandate")), 2)
        self.assertTrue(all(r["max_calls"] == 0 for r in self.rows("mandate")))
        self.assertEqual([r["matched"] for r in self.rows("decision") if r["outcome"] == "review"],
                         ['["permissions"]', '["trust"]'])

    def test_effective_time_and_coverage(self):
        event = ex.role_event()
        for i, change in enumerate([event, replace(event, occurred=None),
                                    replace(event, coverage_gap=True),
                                    replace(ex.comparison("old", "permissions"), occurred=ex.AS_OF)]):
            result = ex.correlate(self.db, replace(change, id=f"event-{i}"))
            self.assertEqual(result[ex.WRITE], "gap")
        self.assertFalse(self.rows("mandate"))

    def test_discovery_requires_a_scoped_trigger_and_missing_question(self):
        db = ex.journal()
        self.addCleanup(db.close)
        ex.seed(db, ex.TRUST)
        change = ex.comparison("policy", "permissions")
        other = replace(change, id="unbound", entity="identity.role:another")
        self.assertEqual(ex.correlate(db, other), {"unmatched": "ignore"})
        self.assertEqual(ex.correlate(db, ex.comparison("description", "description")),
                         {ex.TRUST: "unaffected"})
        self.assertEqual(ex.correlate(db, ex.role_event()), {ex.TRUST: "gap", ex.WRITE: "baseline"})
        self.assertEqual(ex.correlate(db, change)[ex.WRITE], "baseline")
        self.assertEqual(db.execute("SELECT count(*) FROM mandate").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT count(*) FROM assessment").fetchone()[0], 1)

    def test_missing_coverage_does_not_start_a_baseline(self):
        empty = ex.journal()
        self.addCleanup(empty.close)
        result = ex.correlate(empty, replace(ex.role_event(), coverage_gap=True))
        self.assertEqual(result, {ex.WRITE: "gap"})
        self.assertEqual(empty.execute("SELECT count(*) FROM mandate").fetchone()[0], 0)

    def test_replay_and_conflict(self):
        change = ex.comparison("change", "permissions")
        first = ex.correlate(self.db, change)
        self.assertEqual(first, ex.correlate(self.db, change))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            ex.correlate(self.db, replace(change, pin="fixture:other@2"))
        self.assertEqual(len(self.rows("decision")), 2)
        self.assertEqual(len(self.rows("mandate")), 1)

    def test_foreign_world_and_unsupported_diff(self):
        for change in [replace(ex.role_event(), world="lab@8"), ex.comparison("bad", "typo"),
                       replace(ex.role_event(), pin="")]:
            with self.assertRaises(ValueError):
                ex.correlate(self.db, change)
        self.assertFalse(self.rows("signal"))

    def test_new_input_does_not_erase_a_review(self):
        before = [tuple(r) for r in self.rows("assessment")]
        ex.correlate(self.db, ex.comparison("a", "permissions"))
        ex.correlate(self.db, ex.comparison("b", "description"))
        ex.correlate(self.db, ex.comparison("c", "permissions"))
        self.assertEqual(before, [tuple(r) for r in self.rows("assessment")])
        self.assertEqual(len(self.rows("mandate")), 1)
        self.assertEqual(len(self.rows("decision")), 6)
        self.assertEqual(self.rows("mandate")[0]["first_input"], "a")

    def test_reliance_is_derived_and_a_harmless_change_cannot_reset_it(self):
        def status():
            return dict(self.db.execute("SELECT question, status FROM reliance"))
        self.assertEqual(status(), {ex.WRITE: "unchanged", ex.TRUST: "unchanged"})
        ex.correlate(self.db, ex.role_event())
        self.assertEqual(set(status().values()), {"evidence needed"})
        ex.correlate(self.db, ex.comparison("policy", "permissions"))
        ex.correlate(self.db, ex.comparison("edit", "description"))
        self.assertEqual(status(), {ex.WRITE: "due for review", ex.TRUST: "evidence needed"})

    def test_reverse_query_survives_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.sqlite"
            db = ex.journal(path)
            try:
                ex.seed(db, ex.WRITE, ex.TRUST)
                ex.correlate(db, ex.role_event())
            finally:
                db.close()
            reopened = ex.journal(path)
            self.addCleanup(reopened.close)
            diff = ex.comparison("change", "permissions")
            self.assertEqual(ex.affected(reopened, diff), {"report-write@1": ["permissions"]})
            self.assertEqual(reopened.execute("SELECT count(*) FROM decision").fetchone()[0], 2)
            self.assertFalse(list(reopened.execute("PRAGMA foreign_key_check")))
            with self.assertRaises(sqlite3.IntegrityError):
                ex.seed(reopened, ex.WRITE)


if __name__ == "__main__":
    unittest.main()
