"""Single synchronous inventory comparison. No model output is an SDK argument."""

import hashlib
import json
import os
import re
import time
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime

REGION = "ap-southeast-2"
MODEL = "amazon.nova-micro-v1:0"
TYPES = {
    "AWS::Lambda::Function": "lambda", "AWS::S3::Bucket": "s3",
    "AWS::IAM::Role": "role", "AWS::SQS::Queue": "queue",
}
PROJECTED = {"lambda": "purpose", "s3": "classification"}
STABLE = {"CREATE_COMPLETE", "UPDATE_COMPLETE", "IMPORT_COMPLETE"}
MAX_BYTES = 2 * 1024 * 1024
MAX_PAGES = 8
MAX_ROWS = 1024
MAX_CALLS = 8
MAX_OUTPUT = 64
MAX_AGE = 7200


def require(ok):
    if not ok:
        raise ValueError("Outside experiment limits or incomplete evidence")


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def check_target(owner, bucket, key, stack):
    require(re.fullmatch(r"[0-9]{12}", owner))
    require(re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket))
    prefix = f"arn:aws:cloudformation:{REGION}:{owner}:stack/"
    suffix = stack.removeprefix(prefix)
    require(stack.startswith(prefix) and re.fullmatch(
        r"[A-Za-z][A-Za-z0-9-]{0,127}/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", suffix))
    require(key == f"stack-descriptions/{suffix}/environment.json")


def check_version(version):
    require(isinstance(version, str) and version.strip() and version != "null"
            and "${" not in version and len(version.encode()) <= 1024)


def count(value, limit=MAX_ROWS):
    return type(value) is int and 0 <= value <= limit


def snapshot(s3, owner, bucket, key, version, stack):
    response = s3.get_object(Bucket=bucket, Key=key, VersionId=version, ExpectedBucketOwner=owner)
    with closing(response["Body"]) as body:
        require(response["VersionId"] == version and "ContentRange" not in response)
        require(0 < response["ContentLength"] <= MAX_BYTES)
        raw = body.read(MAX_BYTES + 1)
        require(len(raw) == response["ContentLength"])
    doc = json.loads(raw.decode(), object_pairs_hook=unique)
    captured = datetime.strptime(doc["capturedAt"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
    require(0 <= (datetime.now(UTC) - captured).total_seconds() <= MAX_AGE)
    # The publisher timestamps the last page immediately before PUT. S3 rounds to seconds.
    require(-5 <= (response["LastModified"] - captured).total_seconds() <= 120)
    source, coverage = doc["source"], doc["coverage"]
    require(type(doc["schemaVersion"]) is int and doc["schemaVersion"] == 1
            and doc["region"] == REGION and doc["accountAlias"] == "unknown"
            and doc["securityControls"] == [] and source["stackArn"] == stack
            and source["operation"] == "cloudformation:ListStackResources"
            and source["scope"] == "direct-stack-resources"
            and coverage["paginationComplete"] is True
            and count(coverage["pageCount"], MAX_PAGES) and coverage["pageCount"] > 0
            and count(coverage["unsupportedRowCount"])
            and all(coverage[k] == "unobserved" for k in
                    ("accountAlias", "securityControls", "workloadConfiguration")))
    require(isinstance(source["rows"], list)
            and len(source["rows"]) + coverage["unsupportedRowCount"] <= MAX_ROWS)
    rows, resources = {}, []
    for row in source["rows"]:
        logical, name, kind = row["logicalId"], row["physicalId"], TYPES[row["type"]]
        # A partial mapping cannot support a negative answer, even for a covered type.
        require(isinstance(logical, str) and logical and logical not in rows
                and kind in PROJECTED and row["status"] in STABLE
                and isinstance(name, str) and name and row["disposition"] == "mapped")
        rows[logical] = (row["type"], name, row["status"])
        resources.append({"type": kind, "name": name, PROJECTED[kind]: "unknown"})
    require(list(rows) == sorted(rows) and resources == doc["resources"])
    return captured, rows, coverage


def stack_revision(cf, stack, captured, cost):
    cost["stackChecks"] += 1
    reply = cf.describe_stacks(StackName=stack)
    require("NextToken" not in reply)
    item, = reply["Stacks"]
    created = item["CreationTime"]
    updated = item.get("LastUpdatedTime", created)
    require(item["StackId"] == stack and item["StackStatus"] in STABLE
            and created <= updated <= captured and "DeletionTime" not in item)
    return created, updated, item["StackStatus"]


def direct_rows(cf, stack, captured, cost):
    pages = iter(cf.get_paginator("list_stack_resources").paginate(StackName=stack))
    rows, tokens = {}, set()
    for _ in range(MAX_PAGES):
        cost["listingPages"] += 1
        page = next(pages)
        require(isinstance(page["StackResourceSummaries"], list))
        for item in page["StackResourceSummaries"]:
            logical, resource = item["LogicalResourceId"], item["ResourceType"]
            status, name = item["ResourceStatus"], item.get("PhysicalResourceId")
            require(isinstance(logical, str) and logical and logical not in rows
                    and len(rows) < MAX_ROWS and isinstance(resource, str) and resource
                    and status in STABLE and item["LastUpdatedTimestamp"] <= captured
                    and (resource not in TYPES or isinstance(name, str) and name))
            rows[logical] = (resource, name, status)
        if "NextToken" not in page:
            return rows
        token = page["NextToken"]
        require(isinstance(token, str) and 0 < len(token) <= 4096 and token not in tokens)
        tokens.add(token)
    raise ValueError("Listing exceeded page limit")


QUESTION = (
    "One resource type. How many does the stack declare and how many does the snapshot represent? "
    "mapped is the represented count. covered=true means the snapshot includes every resource "
    "of this type. covered=false means the type is outside the projection. "
    'Answer only JSON {"declared":N,"represented":M} using integers, or UNKNOWN if unresolved. '
)
ROUTE = (
    "Choose the minimum evidence required to count resources declared by a stack. "
    "The snapshot maps only supported types. An unsupported type has no entries even when present. "
    "SNAPSHOT uses a complete projection for this type. READ requests a direct stack listing. "
    "Data: "
)


class Model:
    """The only dynamic input to inference is a per-case aggregate."""

    def __init__(self, client, remaining, cost):
        self.client, self.remaining, self.cost = client, remaining, cost
        self.failed = False

    def ask(self, covered, mapped, direct=None, *, route=False):
        if self.failed or self.cost["modelCalls"] >= MAX_CALLS or self.remaining() < 20000:
            return "skipped", None
        facts = {"mapped": mapped, "covered": covered}
        instruction = "You may instead reply exactly READ to obtain the direct stack count. "
        if direct is not None:
            facts["directStackCount"] = direct
            instruction = "The direct stack count is authoritative for declared resources. "
        prompt = QUESTION + instruction + json.dumps(facts)
        if route:
            require(direct is None)
            prompt = ROUTE + json.dumps(facts) + ". Reply with only SNAPSHOT or READ."
        require(len(prompt.encode()) <= 512)
        self.cost["modelCalls"] += 1
        self.cost["unmeteredCalls"] += 1
        try:
            reply = self.client.converse(
                modelId=MODEL, messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"temperature": 0.0, "maxTokens": MAX_OUTPUT})
        except Exception:
            self.failed = True  # No retry after an ambiguous service failure.
            return "error", None
        try:
            usage = reply["usage"]
            require(count(usage["inputTokens"], 2048) and count(usage["outputTokens"], MAX_OUTPUT))
            self.cost["inputTokens"] += usage["inputTokens"]
            self.cost["outputTokens"] += usage["outputTokens"]
            self.cost["unmeteredCalls"] -= 1
            message = reply["output"]["message"]
            block, = message["content"]
            require(reply["stopReason"] == "end_turn" and message["role"] == "assistant"
                    and set(block) == {"text"} and len(block["text"]) <= 512)
            text = block["text"].strip()
            if text == "READ" and direct is None:
                return "read", None
            if route:
                return ("snapshot", None) if text == "SNAPSHOT" else ("invalid", None)
            if text == "UNKNOWN":
                return "abstain", None
            answer = json.loads(text, object_pairs_hook=unique)
            require(isinstance(answer, dict) and set(answer) == {"declared", "represented"}
                    and all(count(n) for n in answer.values()))
            return "answer", (answer["declared"], answer["represented"])
        except (KeyError, ValueError, TypeError, AttributeError):
            return "invalid", None


def score(proposal, expected, supported=True):
    if proposal is None:
        return "unresolved"
    if proposal != expected:
        return "incorrect"
    return "correct" if supported else "unresolved"


def compare(mapped, direct, model, *, route=False):
    cases = {}
    for resource, kind in TYPES.items():
        covered, represented = kind in PROJECTED, mapped[resource]
        expected = (direct[resource], direct[resource] if covered else 0)
        snapshot_only = (represented, represented) if covered else None
        fixed = (direct[resource], represented)
        decision, proposed = model.ask(covered, represented, route=route)
        read = decision == "read"
        if route:
            # Only deterministic code can interpret a selected source.
            if read:
                proposed = fixed
            elif decision == "snapshot":
                proposed = snapshot_only
        elif read:
            decision, proposed = model.ask(covered, represented, direct[resource])
        verdict = score(proposed, expected, covered or read)
        # Never release a proposed count. The displayed counts come only from evidence.
        cases[kind] = {
            "covered": covered, "declared": direct[resource], "represented": represented,
            "snapshot": score(snapshot_only, expected), "fixed": score(fixed, expected),
            "model": verdict, "modelRead": read, "modelReply": decision,
            "rejected": decision == "invalid" or (decision == "snapshot" and not covered)
                        or (proposed is not None and verdict != "correct"),
        }
    scores = {}
    for strategy in ("snapshot", "fixed", "model"):
        totals = Counter(case[strategy] for case in cases.values())
        scores[strategy] = {k: totals[k] for k in ("correct", "incorrect", "unresolved")}
    requests = sum(c["modelRead"] for c in cases.values())
    scores["model"].update(readRequests=requests, rejected=sum(c["rejected"] for c in cases.values()))
    for strategy, reads in [("snapshot", 0), ("fixed", 1), ("model", int(requests > 0))]:
        scores[strategy]["sourceListings"] = reads
    return {"mode": "route" if route else "answer", "cases": cases, "scores": scores}


def client(service, timeout=6):
    import boto3
    from botocore.config import Config

    config = Config(connect_timeout=2, read_timeout=timeout, retries={"total_max_attempts": 1},
                    ignore_configured_endpoint_urls=True)
    return boto3.client(service, region_name=REGION, config=config)


def handler(event, context):
    started = time.monotonic()
    cost = dict(snapshotReads=0, stackChecks=0, listingPages=0, modelCalls=0,
                inputTokens=0, outputTokens=0, unmeteredCalls=0)
    stage = "scope"
    try:
        require(event in ({}, {"mode": "route"}) and os.environ["AWS_REGION"] == REGION)
        owner, bucket, key, version, stack = (
            os.environ[k] for k in ("OWNER", "BUCKET", "KEY", "VERSION", "STACK_ARN"))
        require(context.invoked_function_arn.startswith(f"arn:aws:lambda:{REGION}:{owner}:function:"))
        check_target(owner, bucket, key, stack)
        check_version(version)
        stage = "snapshot"
        s3 = client("s3")
        cost["snapshotReads"] += 1
        captured, mapped, coverage = snapshot(s3, owner, bucket, key, version, stack)
        stage = "direct"
        cf = client("cloudformation")
        revision = stack_revision(cf, stack, captured, cost)
        rows = direct_rows(cf, stack, captured, cost)
        stage = "consistency"
        require({k: v for k, v in rows.items() if TYPES.get(v[0]) in PROJECTED} == mapped
                and len(rows) - len(mapped) == coverage["unsupportedRowCount"])
        stage = "comparison"
        model = Model(client("bedrock-runtime"), context.get_remaining_time_in_millis, cost)
        result = compare(Counter(v[0] for v in mapped.values()), Counter(v[0] for v in rows.values()),
                         model, route=event.get("mode") == "route")
        stage = "recheck"
        require(revision == stack_revision(cf, stack, captured, cost))
        checked = datetime.now(UTC)
        require(0 <= (checked - captured).total_seconds() <= MAX_AGE)
        result.update(status="complete", evidence={
            "capturedAt": captured.isoformat(), "checkedAt": checked.isoformat(),
            "versionSha256": hashlib.sha256(version.encode()).hexdigest(),
            "versionMatched": True, "unchangedStack": True, "snapshotPages": coverage["pageCount"],
            "unsupportedRows": coverage["unsupportedRowCount"], "directRows": len(rows),
        })
    except Exception:
        # Service errors and malformed evidence may contain private names or untrusted text.
        result = {"status": "unresolved", "stage": stage}
    cost["elapsedMs"] = round((time.monotonic() - started) * 1000)
    cost["estimatedModelUsd"] = None if cost["unmeteredCalls"] else round(
        (cost["inputTokens"] * 37 + cost["outputTokens"] * 148) / 1e9, 9)
    return {**result, "cost": cost}
