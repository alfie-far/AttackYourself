"""Independent approval and read-only, allowlisted AWS projections."""
import os
import re
import stat
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

from perceive.observations import World, digest, require, token, unique_json, utc


def clock():
    return datetime.now(timezone.utc)


def private(path, directory=False):
    info = Path(path).lstat()
    require((stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)
            and info.st_uid == os.getuid() and info.st_mode & 0o077 == 0
            and (directory or info.st_nlink == 1), "owner-only local storage required")


@dataclass(frozen=True)
class Approval:
    review: str
    account: str
    region: str
    world: str
    publisher_stack: str
    observed_stack: str
    function_arn: str
    role_arn: str
    role_id: str
    object_arn: str
    function_logical: str
    role_logical: str
    policy_logical: str
    policy_physical: str

    @classmethod
    def load(cls, path):
        private(path)
        return cls(**unique_json(Path(path).read_bytes()))

    def __post_init__(self):
        w = World(self.account, self.region, self.observed_stack)
        require(w.ref == self.world and self.publisher_stack != w.stack and self.review.strip(),
                "independent World, publisher and review required")
        for stack in (self.publisher_stack, self.observed_stack):
            require(re.fullmatch(r"[A-Za-z][-A-Za-z0-9]{0,127}/[0-9a-fA-F]{8}"
                                 r"(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",
                                 w.checked(stack)[len(w.prefix):]), "exact stack ARN required")
        require(re.fullmatch(fr"arn:aws:lambda:{self.region}:{self.account}:function:[\w-]{{1,64}}",
                             self.function_arn, re.ASCII))
        require(re.fullmatch(fr"arn:aws:iam::{self.account}:role/(?:[\w+=,.@-]+/)*[\w+=,.@-]{{1,64}}",
                             self.role_arn, re.ASCII))
        require(re.fullmatch(r"AROA[A-Z0-9]{12,28}", self.role_id))
        selection = self.observed_stack[len(w.prefix):]
        require(re.fullmatch(r"arn:aws:s3:::[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]/stack-descriptions/"
                             + re.escape(selection) + r"/environment\.json", self.object_arn),
                "approval must identify the exact observed stack object")
        require(len(self.members) == 3)
        for logical in self.members:
            require(re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,254}", logical))
        token(self.policy_physical)

    @property
    def pin(self):
        return digest(asdict(self))

    @property
    def role_name(self):
        return self.role_arn.rsplit("/", 1)[1]

    @property
    def function_name(self):
        return self.function_arn.rsplit(":", 1)[1]

    @property
    def members(self):
        return {self.function_logical: ("AWS::Lambda::Function", self.function_name, "function"),
                self.role_logical: ("AWS::IAM::Role", self.role_name, "role"),
                self.policy_logical: ("AWS::IAM::Policy", self.policy_physical, "policy")}

    @property
    def destination(self):
        bucket, key = self.object_arn.split(":::")[1].split("/", 1)
        return dict(DESCRIPTOR_BUCKET=bucket, DESCRIPTOR_KEY=key, BUCKET_OWNER=self.account,
                    OBSERVED_STACK_ARN=self.observed_stack)


@dataclass(frozen=True)
class Clients:
    sts: object
    cloudformation: object
    lambda_: object
    iam: object


def pages(call, field, *, iam=False, **params):
    """Require the IAM completion flag, or absence of a CFN continuation token."""
    key = "Marker" if iam else "NextToken"
    used = set()
    for _ in range(64):
        page = call(**params)
        require(isinstance(page[field], list))
        yield page[field]
        if iam:
            require(type(page["IsTruncated"]) is bool)
            if not page["IsTruncated"]:
                require(not page.get(key))
                return
        elif page.get(key) is None:
            return
        marker = token(page[key])
        require(marker not in used, "repeated continuation")
        used.add(marker)
        params[key] = marker
    raise ValueError("pagination limit")


def strings(value):
    items = value if isinstance(value, list) else [value]
    require(items and all(token(i) for i in items))
    return items


def document(value):
    if isinstance(value, str):
        value = unique_json(unquote(value))
    require(isinstance(value, dict))
    return value


def grants(doc, approved):
    """A deliberately small Allow grammar. No IAM decision simulation."""
    require(not set(doc) - {"Statement", "Version", "Id"}
            and doc.get("Version", "2012-10-17") in ("2008-10-17", "2012-10-17"))
    rows = doc["Statement"]
    rows = rows if isinstance(rows, list) else [rows]
    require(rows)
    hits = []
    for i, row in enumerate(rows):
        require(row["Effect"] == "Allow" and not set(row) - {"Sid", "Effect", "Action", "Resource"})
        targets = strings(row["Resource"])
        require(all((t == "*" or t.startswith("arn:")) and "$" not in t for t in targets))
        for action in strings(row["Action"]):
            require(re.fullmatch(r"\*|[A-Za-z0-9*?-]+:[A-Za-z0-9*?]+", action))
            pattern = re.escape(action.lower()).replace(r"\*", ".*").replace(r"\?", ".")
            if re.fullmatch(pattern, "s3:putobject"):
                for target in targets:
                    hits.append(dict(statement=i, action=action, resource=digest(target),
                                     shape="approved" if target == approved else
                                     "wildcard" if "*" in target or "?" in target else "other"))
    return hits


def policies(a, iam):
    name = a.role_name
    sources = {}
    counts = {"inline": 0, "attached": 0}

    def record(identity, version, raw):
        require(identity not in sources)
        doc = document(raw)
        sources[identity] = dict(version=version, document=digest(doc), grants=grants(doc, a.object_arn))

    for page in pages(iam.list_role_policies, "PolicyNames", iam=True, RoleName=name):
        counts["inline"] += 1
        for policy in page:
            reply = iam.get_role_policy(RoleName=name, PolicyName=token(policy))
            require(reply["RoleName"] == name and reply["PolicyName"] == policy)
            record("inline/" + policy, None, reply["PolicyDocument"])
    for page in pages(iam.list_attached_role_policies, "AttachedPolicies", iam=True, RoleName=name):
        counts["attached"] += 1
        for ref in page:
            arn = token(ref["PolicyArn"])
            require(re.fullmatch(fr"arn:aws:iam::(aws|{a.account}):policy/[\w+=,.@/-]+", arn))
            meta = iam.get_policy(PolicyArn=arn)["Policy"]
            require(meta["Arn"] == arn)
            version = token(meta["DefaultVersionId"])
            value = iam.get_policy_version(PolicyArn=arn, VersionId=version)["PolicyVersion"]
            require(value["VersionId"] == version and value["IsDefaultVersion"] is True)
            record(arn, version, value["Document"])
    shapes = {g["shape"] for source in sources.values() for g in source["grants"]}
    return dict(policies=sources, pages=counts, shape="absent" if not shapes else
                "only-approved" if shapes == {"approved"} else "outside-approval")


def capture(a, clients, receipt, now=clock):
    """Keep failures local to their premises. Never retain raw environment or IAM documents."""
    started = utc(now())
    require(clients.sts.get_caller_identity()["Account"] == a.account, "wrong caller account")
    facts, gaps = {}, {}

    def read(fields, work, reason):
        try:
            work()
        except Exception as exc:
            # Never persist exception text from SDK responses.
            for field in fields:
                if field not in facts:
                    gaps[field] = reason + "/" + type(exc).__name__

    def members():
        found = {}
        for page in pages(clients.cloudformation.list_stack_resources, "StackResourceSummaries",
                          StackName=a.publisher_stack):
            for row in page:
                logical = row["LogicalResourceId"]
                if logical in a.members:
                    require(logical not in found)
                    found[logical] = row
        for logical, (kind, physical, entity) in a.members.items():
            row = found.get(logical, {})
            field = entity + ".member"
            if (row.get("ResourceType") != kind or not row.get("PhysicalResourceId")
                    or row.get("ResourceStatus") not in ("CREATE_COMPLETE", "UPDATE_COMPLETE", "IMPORT_COMPLETE")):
                gaps[field] = "missing or unstable stack resource"
            else:
                facts[field] = digest(token(row["PhysicalResourceId"]))

    def function():
        data = clients.lambda_.get_function_configuration(FunctionName=a.function_arn)
        require(data["FunctionArn"] == a.function_arn and data["FunctionName"] == a.function_name)
        require(data.get("LastUpdateStatus", "Successful") == "Successful")
        facts["function.binding"] = token(data["Role"])
        facts["function.description"] = digest(data.get("Description", ""))
        env = data["Environment"]
        require("Error" not in env)
        facts["function.destination"] = {k: token(env["Variables"][k]) for k in a.destination}

    def role():
        data = clients.iam.get_role(RoleName=a.role_name)["Role"]
        require(data["RoleName"] == a.role_name)
        actual = [token(data["Arn"]), token(data["RoleId"])]
        facts["role.identity"] = actual
        require(actual == [a.role_arn, a.role_id], "role replacement")
        facts["role.description"] = digest(data.get("Description", ""))
        trust = document(data["AssumeRolePolicyDocument"])
        require(trust["Statement"] and isinstance(trust["Statement"], (list, dict)))
        facts["role.trust"] = digest(trust)

    read(["function.member", "role.member", "policy.member"], members, "stack coverage")
    read(["function.binding", "function.destination"], function, "function configuration")
    read(["role.identity", "role.trust"], role, "role or trust unavailable")
    if facts.get("role.identity") == [a.role_arn, a.role_id]:
        read(["role.permissions"], lambda: facts.update({"role.permissions": policies(a, clients.iam)}),
             "incomplete or unsupported policy")
        # Name-based IAM reads can straddle a role replacement, even if the
        # replacement reuses the ARN. Never bind those pages to either role.
        try:
            final = clients.iam.get_role(RoleName=a.role_name)["Role"]
            require(final["RoleName"] == a.role_name
                    and [final["Arn"], final["RoleId"]] == facts["role.identity"])
        except Exception:
            facts.pop("role.description", None)
            for key in ("role.identity", "role.trust", "role.permissions"):
                facts.pop(key, None)
                gaps[key] = "role identity changed or recheck failed during policy reads"
    else:
        gaps["role.permissions"] = "approved identity unverified"
    return dict(id=token(receipt), world=a.world, approval=a.pin, started=started, as_of=utc(now()),
                facts=facts, gaps=gaps)
