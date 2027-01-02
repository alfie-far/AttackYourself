from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from correlate.fixtures import Lab
from correlate.shadow import journal, schedule
from correlate.store import Store
from correlate.trial import summary
from perceive.observations import HEALTH, evidence, unique_json, utc

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "perceive"))
from perceive.collector import insert
from perceive.readers import views
sys.path.pop(0)


class ShadowTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "trial"
        self.lab = Lab()
        self.db = Store(self.path, self.lab.a, now=self.lab.now)
        self.addCleanup(self.db.close)
        self.table = Mock(table_arn="arn:aws:dynamodb:ap-southeast-2:000000000000:table/Example")
        self.db.observe(self.lab.point("first"))
        self.db.establish("first")
        self.lab.advance(5)

    def test_real_producer_both_readers_and_third_consumer_after_restart(self):
        proof = unique_json(self.lab.event("native")["evidence"])
        insert(self.table, self.db.world, proof, utc(self.lab.now()), self.lab.now())
        row = self.table.put_item.call_args.kwargs["Item"]
        self.assertEqual([view["channel"] for view in views(self.db.world, row)], ["timeline", "role-updates"])
        self.table.scan.return_value = {"Items": [row], "LastEvaluatedKey": {"id": "position"}}
        self.assertEqual(journal(self.db, self.table, max_pages=1)["gap"], "page limit")
        self.db.close()
        with Store(self.path, self.lab.a, now=self.lab.now) as reopened:
            second = self.lab.event("another")
            self.table.scan.return_value = {"Items": [row, second, dict(row, id="bad")]}
            counts = journal(reopened, self.table)
            self.assertEqual(counts, dict(accepted=1, rejected=1, duplicate=1, gap="invalid rows"))
            self.assertEqual(self.table.scan.call_args.kwargs["ExclusiveStartKey"], {"id": "position"})
            self.assertEqual(len(reopened.open("trust")), 2)
            self.assertEqual(len(reopened.open("writes")), 2)
            self.assertEqual(reopened.report()["receipt"][1]["body"]["body"]["source"]["reference"],
                             unique_json(row["body"])["source"]["reference"])

    def test_scheduled_read_detects_unsignalled_change_despite_journal_failure(self):
        self.table.scan.side_effect = TimeoutError()
        self.lab.grant["Resource"] = "*"
        schedule(self.db, self.lab.clients, self.table, slots=2, wait=self.lab.advance)
        report = self.db.report()
        scans = [row["detail"] for row in report["activity"] if row["kind"] == "journal-scan"]
        self.assertEqual([row["gap"] for row in scans], ["TimeoutError", "TimeoutError"])
        self.assertEqual(len(report["drafts"]), 1)
        self.assertEqual(report["drafts"][0]["inputs"], 2)
        self.assertEqual(self.db.reliance("writes"), "review")
        self.assertEqual(self.db.reliance("trust"), "supported")
        self.assertFalse(self.lab.invocations)

    def test_source_health_and_history_are_distinct_from_current_support(self):
        proof = evidence(HEALTH, ["inventory", "example"], dict(source="inventory", status="partial",
                                                               limit="incomplete window"))
        insert(self.table, self.db.world, proof, utc(self.lab.now()), self.lab.now())
        self.db.consume(self.table.put_item.call_args.kwargs["Item"])
        self.assertEqual(self.db.report()["decision"][-1]["outcome"], "historical-gap")
        self.assertEqual(self.db.reliance("writes"), "supported")
        self.lab.advance(901)
        self.assertEqual(self.db.reliance("writes"), "stale")

    def test_rehearsal_and_private_export_in_separate_processes(self):
        directory = self.path.parent / "day"
        command = [sys.executable, "-B", "-m", "correlate"]
        start = subprocess.check_output([*command, "rehearse", directory], cwd=ROOT)
        output = directory / "history.json"
        report = subprocess.check_output([*command, "report", "--approval", directory / "approval.json",
                                          "--store", directory / "trial.sqlite", "--mode", "simulated",
                                          "--export", output], cwd=ROOT)
        self.assertEqual(start, report)
        self.assertEqual(output.stat().st_mode & 0o077, 0)
        audit = unique_json(output.read_bytes())
        metrics = audit["summary"]
        self.assertEqual((metrics["scheduled"], metrics["captures"]), (288, 286))
        self.assertEqual(len(metrics["missed"]), 2)
        self.assertEqual(len(metrics["captureGaps"]), 1)
        self.assertEqual(metrics["reservations"], 1)
        self.assertEqual(metrics["dispatchToRecoverySeconds"], 11)
        self.assertFalse(metrics["operationalAcceptance"])
        self.assertTrue(metrics["simulated"])
        self.assertEqual(metrics["actualSpendUSD"], 0)
        self.assertEqual(len(audit["history"]["current"]), 2)
        self.assertFalse(audit["history"]["outstanding"])

    def test_first_shadow_poll_proposes_baseline_from_a_verified_trigger(self):
        self.table.scan.return_value = {"Items": [self.lab.event("first-notice")]}
        with Store(self.path.parent / "new", self.lab.a, now=self.lab.now) as fresh:
            schedule(fresh, self.lab.clients, self.table, slots=1, wait=self.lab.advance)
            self.assertIsNone(fresh.latest("writes"))
            self.assertEqual(fresh.report()["decision"][0]["outcome"], "baseline")
            self.assertEqual(len(fresh.report()["drafts"]), 1)

    def test_live_schedule_counts_pending_and_missing_tail_including_no_final_polls(self):
        with Store(self.path.parent / "live", self.lab.a, now=self.lab.now, mode="trial") as live:
            start = utc(self.lab.now())
            live.activity("schedule", start=start, slots=288)
            for _ in range(2):
                live.activity("slot", scheduled=start, capture="one", gaps=[])
            self.lab.advance(605)
            partial = summary(live.report())
            self.assertEqual((partial["expected"], partial["captures"], partial["pending"]), (288, 1, 286))
            self.assertEqual(len(partial["missed"]), 1)
            self.lab.advance(86400 - 605)
            final = summary(live.report())
            self.assertEqual((final["scheduled"], final["pending"], len(final["missed"])), (288, 0, 287))
            self.assertIsNone(final["actualSpendUSD"])
            self.assertFalse(final["operationalAcceptance"])
