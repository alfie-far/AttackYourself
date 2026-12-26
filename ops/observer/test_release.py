import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "src"
        self.src.mkdir()
        for name in release.FILES:
            (self.src / name).write_text(f"// {name}")
        self.sha = "1" * 40
        env = patch.dict(os.environ, GITHUB_REPOSITORY=release.REPO, GITHUB_REF="refs/heads/main",
                         GITHUB_EVENT_NAME="push", GITHUB_SHA=self.sha)
        env.start()
        self.addCleanup(env.stop)

    def test_only_the_current_merged_commit_is_eligible(self):
        pr = {"merged_at": "2026-12-26", "merge_commit_sha": self.sha,
              "base": {"ref": "main", "repo": {"full_name": release.REPO}}}
        with patch.object(release, "command", side_effect=[self.sha, json.dumps([pr]), self.sha]):
            release.check_merge()
        for args in [["wrong"], [self.sha, "[]"], [self.sha, json.dumps([pr]), "newer"],
                     [self.sha, json.dumps([{**pr, "merged_at": None}])],
                     [self.sha, json.dumps([{**pr, "merge_commit_sha": "different"}])]]:
            with self.subTest(args=args), patch.object(release, "command", side_effect=args):
                with self.assertRaises(RuntimeError):
                    release.check_merge()
        with patch.dict(os.environ, GITHUB_EVENT_NAME="pull_request"), self.assertRaises(RuntimeError):
            release.check_merge()

    def test_reproducible_zip_and_unreviewed_input(self):
        target = self.root / "zip"
        first = release.package(self.src, target)
        self.assertEqual(set(ZipFile(target).namelist()), release.FILES)
        os.utime(self.src / "index.mjs", (0, 0))
        self.assertEqual(release.package(self.src, target), first)
        (self.src / "private").touch()
        with self.assertRaises(RuntimeError):
            release.package(self.src, target)

    def test_actual_collector_is_packaged_without_extra_files(self):
        target = self.root / "collector.zip"
        source = Path(__file__).resolve().parents[2] / release.SOURCE
        release.package(source, target)
        with ZipFile(target) as archive:
            self.assertEqual(set(archive.namelist()), {"index.mjs", "refresh.mjs"})
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (source / name).read_bytes())

    def exercise(self, *, same=False, mismatch=False, failure=False, version="private-id", changed=False):
        function = "StackDescription-Refresh684FB233-fixture"
        digest = release.package(self.src, self.root / "expected.zip")
        self.ops = []
        self.output = io.StringIO()

        def aws(service, op, *args):
            self.ops.append(op)
            if op == "describe-stack-resource":
                return {"StackResourceDetail": {"PhysicalResourceId": function, "ResourceType": "AWS::Lambda::Function"}}
            self.assertEqual(args[:2], ("--function-name", function))
            if op == "get-function-configuration":
                after = same or "update-function-code" in self.ops
                return {"FunctionArn": f"arn:aws:lambda:{release.REGION}:{release.ACCOUNT}:function:{function}",
                        "Handler": "index.handler", "Runtime": "nodejs22.x", "PackageType": "Zip",
                        "State": "Active", "LastUpdateStatus": "Successful",
                        "CodeSha256": digest if after and not mismatch else "old",
                        "RevisionId": "other" if changed and "invoke" in self.ops else "revision"}
            if op == "update-function-code":
                self.assertEqual(args[2:4], ("--revision-id", "revision"))
                return {}
            if op == "invoke":
                Path(args[-1]).write_text(json.dumps({"sourceVersion": version}))
                return {"StatusCode": 200, "FunctionError": "Unhandled"} if failure else {"StatusCode": 200}
            self.fail(f"Unexpected operation {op}")

        with patch.object(release, "SOURCE", self.src), patch.object(release, "aws", aws), \
             patch.object(release, "check_merge"), patch.object(release, "command") as wait, \
             contextlib.redirect_stdout(self.output):
            release.deploy(self.root)
            self.assertEqual(wait.call_count, int(not same))

    def test_update_and_runtime_receipt(self):
        self.exercise()
        self.assertEqual(self.ops.count("update-function-code"), 1)
        self.assertEqual(self.ops.count("invoke"), 1)
        output = self.output.getvalue()
        self.assertNotIn("private-id", output)
        self.assertIn(hashlib.sha256(b"private-id").hexdigest(), output)
        self.assertIn(self.sha, output)

    def test_matching_code_skips_the_update_but_still_verifies(self):
        self.exercise(same=True)
        self.assertNotIn("update-function-code", self.ops)
        self.assertEqual(self.ops.count("invoke"), 1)

    def test_wrong_code_stops_before_invocation(self):
        with self.assertRaisesRegex(RuntimeError, "ZIP"):
            self.exercise(mismatch=True)
        self.assertNotIn("invoke", self.ops)

    def test_no_success_for_function_error_missing_receipt_or_race(self):
        for case in [{"failure": True}, {"version": None}, {"version": "null"}, {"changed": True}]:
            with self.subTest(case=case), self.assertRaises(RuntimeError):
                self.exercise(**case)
            self.assertEqual(self.ops.count("invoke"), 1)
            self.assertEqual(self.output.getvalue(), "")
