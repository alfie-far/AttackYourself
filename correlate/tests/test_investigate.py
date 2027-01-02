from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from correlate.fixtures import Lab
from correlate.investigate import NOTE_KEY, close, recover, run
from correlate.store import Store


class InvestigationTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "trial"
        self.lab = Lab()
        self.db = self.reopen()
        self.db.observe(self.lab.point("initial"))
        self.db.establish("initial")

    def reopen(self):
        db = Store(self.path, self.lab.a, mode="simulated", now=self.lab.now)
        self.addCleanup(db.close)
        return db

    def prepare(self):
        self.lab.advance(5)
        self.db.consume(self.lab.change())
        self.lab.advance(3)
        self.db.observe(self.lab.point("after"))

    def investigate(self, **overrides):
        return run(self.db, **{**self.lab.admission(), **overrides})

    def test_quiet_denied_closed_and_shadow_paths_have_zero_calls(self):
        self.assertEqual(self.investigate()["status"], "no-open-question")
        self.prepare()
        for args in (dict(budget=0), dict(budget=2), dict(budget=True), dict(deadline=self.lab.now()),
                     dict(deadline=self.lab.now() + timedelta(hours=1)), dict(runtime_arn="other"),
                     dict(model_id="other")):
            self.assertEqual(self.investigate(**args)["status"], "refused")
        self.db.resolve("writes", self.db.open("writes"), "after")
        self.assertEqual(self.investigate()["status"], "no-open-question")
        with Store(str(self.path) + ".shadow", self.lab.a, now=self.lab.now) as shadow:
            self.assertEqual(run(shadow, **self.lab.admission())["status"], "refused")
        self.assertEqual(self.lab.invocations, [])
        self.assertEqual(self.db.report()["case_log"], [])

    def test_missing_or_ambiguous_history_or_changed_note_is_not_an_evidence_path(self):
        self.prepare()
        self.assertEqual(self.investigate(note_version=None)["status"], "source-gap")
        self.lab.history.append(dict(self.lab.history[-1], EventId="other"))
        self.assertEqual(self.investigate()["status"], "source-gap")
        self.lab.history.pop()
        self.lab.objects[NOTE_KEY]["record"]["text"] = "other"
        self.assertEqual(self.investigate()["status"], "source-gap")
        del self.lab.objects[NOTE_KEY]
        self.assertEqual(self.investigate()["status"], "source-gap")
        self.assertFalse(self.lab.invocations)

    def test_wrong_object_or_binding_and_stale_point_are_ineligible(self):
        self.prepare()
        self.lab.grant["Resource"] = [self.lab.a.object_arn, "*"]
        self.lab.advance()
        self.db.observe(self.lab.point("broad"))
        self.assertEqual(self.investigate()["status"], "no-open-question")
        self.lab.grant["Resource"] = [self.lab.a.object_arn, self.lab.extra]
        self.lab.function["Environment"]["Variables"]["DESCRIPTOR_KEY"] = "other"
        self.lab.advance()
        self.db.observe(self.lab.point("moved"))
        self.assertEqual(self.investigate()["status"], "no-open-question")
        self.lab.function["Environment"]["Variables"] = self.lab.a.destination
        self.lab.advance()
        self.db.observe(self.lab.point("point"))
        self.lab.advance(901)
        self.assertEqual(self.investigate()["status"], "no-open-question")
        self.assertFalse(self.lab.invocations)

    def test_timeout_does_not_release_budget_on_restart(self):
        self.prepare()
        self.lab.fault = "timeout"
        result = self.investigate()
        self.assertEqual(result["status"], "ambiguous")
        self.db.close()
        self.db = self.reopen()
        self.assertEqual(self.investigate()["status"], "already-reserved")
        self.assertEqual(recover(self.db, self.lab, bucket="example-journal", case_id=result["caseId"]), result)
        self.assertEqual(len(self.lab.invocations), 1)
        self.assertTrue(self.db.open("writes"))

    def test_fake_citation_cannot_publish_a_result(self):
        self.prepare()
        self.lab.fault = "fabricated"
        self.assertEqual(self.investigate()["status"], "ambiguous")
        self.assertNotIn("result", [s["stage"] for s in self.db.report()["case_log"]])
        self.assertEqual(self.db.latest("writes")["revision"], 1)

    def test_lost_ack_is_recovered_by_reading_durable_attempt_and_result(self):
        self.prepare()
        self.lab.fault = "lost-reply"
        self.lab.history[0]["ClientRequestToken"] = "different-operation"
        result = self.investigate()
        self.assertEqual(result["status"], "checked")
        self.assertEqual(result["operationOutcome"], "unresolved")
        self.assertTrue(self.db.open("writes"))
        self.db.close()
        self.db = self.reopen()
        self.assertEqual(recover(self.db, self.lab, case_id=result["caseId"], bucket="example-journal"), result)
        self.assertEqual(len(self.lab.invocations), 1)
        self.assertEqual(len(result["citations"]), 3)
        self.assertFalse(result["usage"])

    def test_late_result_after_resolution_is_not_published(self):
        self.prepare()
        read = self.lab.get_object
        def drop(**options):
            if options["Key"].endswith("/outcome.json"):
                raise TimeoutError()
            return read(**options)
        self.lab.get_object = drop
        result = self.investigate()
        self.lab.get_object = read
        self.db.resolve("writes", self.db.open("writes"), "after")
        recovered = recover(self.db, self.lab, case_id=result["caseId"], bucket="example-journal")
        self.assertEqual(recovered["status"], "ambiguous")

    def test_related_observation_after_read_blocks_admission(self):
        self.prepare()
        self.lab.advance()
        self.db.consume(self.lab.event("new-identity", physical="changed"))
        self.assertEqual(self.investigate()["status"], "no-open-question")
        self.lab.advance()
        self.db.observe(self.lab.point("newer"))
        self.db.consume(self.lab.event("policy", "policy", when=self.lab.now() - timedelta(seconds=1)))
        self.assertEqual(self.investigate()["status"], "no-open-question")
        self.assertFalse(self.lab.invocations)

    def test_only_exact_inline_change_and_separate_case_bucket_are_eligible(self):
        self.prepare()
        self.assertEqual(self.investigate(bucket=self.lab.a.destination["DESCRIPTOR_BUCKET"])["status"], "refused")
        self.lab.inline["Elsewhere"] = self.lab.inline.pop("InventoryObject")
        self.lab.advance()
        self.db.observe(self.lab.point("renamed"))
        self.assertEqual(self.investigate()["status"], "no-open-question")
        self.lab.grant["Resource"] = self.lab.a.object_arn
        self.lab.inline["InventoryObject"] = self.lab.inline.pop("Elsewhere")
        self.lab.list_attached_role_policies = lambda **_: dict(IsTruncated=False,
            AttachedPolicies=[{"PolicyArn": "arn:aws:iam::000000000000:policy/Other"}])
        self.lab.get_policy = lambda PolicyArn: {"Policy": {"Arn": PolicyArn, "DefaultVersionId": "v1"}}
        self.lab.get_policy_version = lambda **_: {"PolicyVersion": {
            "VersionId": "v1", "IsDefaultVersion": True, "Document": {
                "Statement": dict(self.lab.grant, Resource=self.lab.extra)}}}
        self.lab.advance()
        self.db.observe(self.lab.point("managed"))
        self.assertEqual(self.investigate()["status"], "no-open-question")
        self.assertFalse(self.lab.invocations)

    def delayed_receipt(self):
        self.prepare()
        read = self.lab.get_object
        def unavailable(**args):
            if args["Key"].endswith("/outcome.json"):
                raise TimeoutError()
            return read(**args)
        self.lab.get_object = unavailable
        receipt = self.investigate()
        self.assertEqual(receipt["status"], "ambiguous")
        self.lab.get_object = read
        return dict(case_id=receipt["caseId"], bucket="example-journal")

    def test_durable_inconclusive_is_distinct_from_missing_and_preserves_usage(self):
        options = self.delayed_receipt()
        outcome = self.lab.objects["publisher/" + options["case_id"] + "/outcome.json"]["record"]
        usage = dict(inputTokens=98, outputTokens=18)
        outcome.update(status="inconclusive", proposal=None, usage=usage)
        result = recover(self.db, self.lab, **options)
        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual(result["usage"], usage)
        self.assertEqual(result["failure"], "unspecified")
        self.assertTrue(self.db.open("writes"))
        self.assertEqual(self.investigate()["status"], "already-reserved")

    def test_valid_proposal_cannot_also_have_a_failure_code(self):
        options = self.delayed_receipt()
        outcome = self.lab.objects["publisher/" + options["case_id"] + "/outcome.json"]["record"]
        outcome["failure"] = "citation"
        self.assertEqual(recover(self.db, self.lab, **options)["status"], "ambiguous")

    def test_recover_in_deadline_receipt_after_deadline_and_staleness(self):
        options = self.delayed_receipt()
        self.lab.advance(1800)
        self.assertEqual(recover(self.db, self.lab, **options)["status"], "checked")
        self.assertEqual(self.db.reliance("writes"), "stale")
        self.assertEqual(len(self.lab.invocations), 1)

    def test_intervening_evidence_blocks_recovery_after_deadline(self):
        options = self.delayed_receipt()
        self.lab.advance(1800)
        self.db.consume(self.lab.event("intervening"))
        self.assertEqual(recover(self.db, self.lab, **options)["status"], "ambiguous")

    def test_remote_fence_before_closure_survives_lost_ack_and_blocks_recovery(self):
        options = self.delayed_receipt()
        put = self.lab.put_object
        def lost_ack(**args):
            put(**args)
            raise TimeoutError()
        self.lab.put_object = lost_ack
        receipt = close(self.db, self.lab, **options, status="superseded")
        key = "publisher/" + options["case_id"] + "/closed.json"
        self.assertEqual(self.lab.objects[key]["record"]["status"], "superseded")
        self.assertEqual(self.lab.objects[key]["version"], receipt["version"])
        self.assertEqual(recover(self.db, self.lab, **options)["status"], "ambiguous")
        self.assertEqual(close(self.db, self.lab, **options, status="superseded"), receipt)
        with self.assertRaises(ValueError):
            close(self.db, self.lab, **options, status="resolved")
        self.assertTrue(self.db.open("writes"))

    def test_remote_fence_during_mandate_publication_prevents_dispatch(self):
        self.prepare()
        put = self.lab.put_object
        def fence(**args):
            response = put(**args)
            if args["Key"].endswith("/mandate.json"):
                close(self.db, self.lab, bucket="example-journal", case_id=args["Key"].split("/")[1],
                      status="cancelled")
            return response
        self.lab.put_object = fence
        result = self.investigate()
        self.assertEqual(result["status"], "ambiguous")
        self.assertIn("publisher/" + result["caseId"] + "/closed.json", self.lab.objects)
        self.assertFalse(self.lab.invocations)
