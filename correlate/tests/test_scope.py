from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from correlate.fixtures import Lab
from correlate.scope import Approval
from perceive.observations import encode


class ScopeTests(TestCase):
    def setUp(self):
        self.lab = Lab()
        self.a = self.lab.a

    def test_private_file_pins_both_stacks_and_exact_object(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "authority"
            path.write_text(encode(asdict(self.a)))
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                Approval.load(path)
            path.chmod(0o600)
            self.assertEqual(Approval.load(path), self.a)
            for fields in ({"publisher_stack": self.a.observed_stack}, {"world": self.a.world + "1"},
                           {"object_arn": self.a.object_arn + "*"}, {"observed_stack": self.a.observed_stack[:-1] + "2"},
                           {"function_arn": self.a.function_arn + ":other"}, {"review": ""}, {"role_id": ""}):
                with self.subTest(fields=fields), self.assertRaises(ValueError):
                    replace(self.a, **fields)

    def test_no_secrets_and_no_following_a_rebinding(self):
        self.lab.function["Environment"]["Variables"]["SECRET"] = "do-not-store"
        self.lab.function["Role"] = self.a.role_arn + "Other"
        self.lab.grant["Sid"] = "do-not-store"
        point = self.lab.point("one")
        self.assertEqual(self.lab.role_calls, [self.a.role_name] * 2)
        self.assertNotIn("do-not-store", encode(point))
        self.assertEqual(point["facts"]["function.binding"], self.a.role_arn + "Other")
        self.lab.role["RoleId"] = "AROA99999999999999999"
        self.lab.list_role_policies = Mock()
        self.assertIn("role.permissions", self.lab.point("two")["gaps"])
        self.lab.list_role_policies.assert_not_called()

    def test_inline_and_managed_pages_bind_default_version(self):
        arn = "arn:aws:iam::000000000000:policy/Example"
        self.lab.list_role_policies = Mock(side_effect=[
            dict(PolicyNames=[], IsTruncated=True, Marker="next"), dict(PolicyNames=["InventoryObject"], IsTruncated=False)])
        self.lab.list_attached_role_policies = Mock(side_effect=[
            dict(AttachedPolicies=[], IsTruncated=True, Marker="attached"),
            dict(AttachedPolicies=[dict(PolicyArn=arn)], IsTruncated=False)])
        self.lab.get_policy = Mock(return_value=dict(Policy=dict(Arn=arn, DefaultVersionId="v7")))
        self.lab.get_policy_version = Mock(return_value={"PolicyVersion": {
            "VersionId": "v7", "IsDefaultVersion": True,
            "Document": {"Statement": {"Effect": "Allow", "Action": ["S3:p?t*", "logs:*"], "Resource": "*"}}}})
        result = self.lab.point("one")["facts"]["role.permissions"]
        self.assertEqual(result["pages"], {"inline": 2, "attached": 2})
        self.assertEqual(result["shape"], "outside-approval")
        self.assertEqual(result["policies"][arn]["version"], "v7")
        self.lab.get_policy_version.assert_called_once_with(PolicyArn=arn, VersionId="v7")
        self.assertEqual(self.lab.list_role_policies.call_args.kwargs["Marker"], "next")
        self.assertEqual(self.lab.list_attached_role_policies.call_args.kwargs["Marker"], "attached")

    def test_incomplete_pages_and_missing_managed_default_are_never_empty(self):
        for response in ({"PolicyNames": []}, {"PolicyNames": [], "IsTruncated": True},
                         {"PolicyNames": [], "IsTruncated": True, "Marker": "loop"},
                         {"PolicyNames": ["InventoryObject", "InventoryObject"], "IsTruncated": False}):
            self.lab.list_role_policies = Mock(return_value=response)
            point = self.lab.point("one")
            self.assertIn("role.permissions", point["gaps"])
            self.assertNotIn("role.permissions", point["facts"])
            self.assertIn("role.trust", point["facts"])
        self.lab.list_role_policies = Mock(return_value={"PolicyNames": [], "IsTruncated": False})
        arn = "arn:aws:iam::aws:policy/Managed"
        self.lab.list_attached_role_policies = Mock(return_value={
            "AttachedPolicies": [{"PolicyArn": arn}], "IsTruncated": False})
        self.lab.get_policy = Mock(return_value={"Policy": {"Arn": arn, "DefaultVersionId": "v1"}})
        self.lab.get_policy_version = Mock(return_value={"PolicyVersion": {"VersionId": "v2", "IsDefaultVersion": False}})
        self.assertIn("role.permissions", self.lab.point("two")["gaps"])

    def test_positive_grant_shapes_and_unsupported_syntax(self):
        for action, target, expected in (
            ("S3:PUTOBJECT", self.a.object_arn, "only-approved"),
            ("s3:GetObject", "*", "absent"), ("*", "*", "outside-approval"),
            ("s3:*", [self.a.object_arn, self.lab.extra], "outside-approval"),
            ("s3:Put*", self.a.object_arn[:-5] + "*", "outside-approval"),
        ):
            self.lab.grant.update(Action=action, Resource=target)
            self.assertEqual(self.lab.point("one")["facts"]["role.permissions"]["shape"], expected)
        self.lab.inline.clear()
        self.assertEqual(self.lab.point("empty")["facts"]["role.permissions"]["shape"], "absent")
        for unsupported in ({"NotAction": "s3:GetObject"}, {"Condition": {"Unknown": "x"}},
                            {"Resource": "arn:aws:s3:::x/${aws:username}"}, {"Effect": "Deny"}, {"Action": []}):
            self.lab.inline["InventoryObject"] = {"Statement": {**self.lab.grant, **unsupported}}
            self.assertIn("role.permissions", self.lab.point("bad")["gaps"])

    def test_publisher_stack_and_observed_stack_have_separate_roles(self):
        seen = []
        original = self.lab.list_stack_resources
        def paged(StackName, NextToken=None):
            seen.append(StackName)
            if NextToken:
                return original(StackName)
            return {"StackResourceSummaries": [], "NextToken": "2"}
        self.lab.list_stack_resources = paged
        self.lab.function["Environment"]["Variables"]["OBSERVED_STACK_ARN"] = self.a.publisher_stack
        point = self.lab.point("point")
        self.assertEqual(seen, [self.a.publisher_stack] * 2)
        self.assertIn("policy.member", point["facts"])
        self.assertNotEqual(point["facts"]["function.destination"], self.a.destination)
        self.lab.get_caller_identity = lambda: {"Account": "111111111111"}
        with self.assertRaises(ValueError):
            self.lab.point("wrong")

    def test_role_replacement_during_policy_reads_discards_mixed_evidence(self):
        for change in (dict(RoleId="AROA99999999999999999"), dict(Arn=self.a.role_arn + "Other"), None):
            self.lab.get_role = Mock(side_effect=[
                {"Role": self.lab.role}, {"Role": dict(self.lab.role, **change)} if change else TimeoutError()])
            point = self.lab.point("read")
            for field in ("role.permissions", "role.identity", "role.trust"):
                self.assertNotIn(field, point["facts"])
                self.assertIn(field, point["gaps"])
            self.assertIn("function.binding", point["facts"])
