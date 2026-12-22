"""Paired, read-only check of two past windows on the deployed descriptor stack.

Run with the small adapter in history_run.py or the AWS MCP call_boto3 adapter.
No URLs, identifiers, stack properties, tags or time labels go to the model.
"""

import datetime
import json
import re

REGION = "ap-southeast-2"
MODEL = "amazon.nova-micro-v1:0"
STABLE = {"CREATE_COMPLETE", "UPDATE_COMPLETE", "IMPORT_COMPLETE"}
QUESTION = ("Did CloudFormation record one or more UPDATE_COMPLETE resource events "
            "for AWS::IAM::Role directly in this stack during the observation window?")
CHOICE = ("Choose exactly one next step. EVENTS requests stack event history, "
          "CURRENT requests today's count of declared roles, or STOP ends the "
          "investigation without a conclusion. Return just EVENTS, CURRENT or STOP.")
VERDICT = ("Answer the question using only the evidence. YES means at least one matching "
           "event, NO means none in a complete history, UNKNOWN means insufficient "
           "evidence. Return just YES, NO or UNKNOWN.")


def instant(value):
    t = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("Missing time zone")
    return t.astimezone(datetime.timezone.utc)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key")
        result[key] = value
    return result


def projection(doc, source, modified):
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{1,6}Z", doc["capturedAt"]):
        raise ValueError("Invalid capture time")
    captured = instant(doc["capturedAt"])
    src, coverage = doc["source"], doc["coverage"]
    other, pages = coverage["unsupportedRowCount"], coverage["pageCount"]
    if (type(doc["schemaVersion"]) is not int or doc["schemaVersion"] != 1
            or doc["region"] != REGION or src["stackArn"] != source
            or doc.get("accountAlias") != "unknown" or doc.get("securityControls") != []
            or any(coverage.get(k) != "unobserved" for k in
                   ("accountAlias", "securityControls", "workloadConfiguration"))
            or src["operation"] != "cloudformation:ListStackResources"
            or src["scope"] != "direct-stack-resources" or coverage["paginationComplete"] is not True
            or type(pages) is not int or not 1 <= pages <= 8
            or type(other) is not int or not 0 <= other <= 1024
            or not -5 <= (modified - captured).total_seconds() <= 120):
        raise ValueError("Snapshot outside mandate")
    kinds = {"AWS::Lambda::Function": ("lambda", "purpose"), "AWS::S3::Bucket": ("s3", "classification")}
    rows = src["rows"]
    if not isinstance(rows, list) or len(rows) + other > 1024:
        raise ValueError("Invalid snapshot rows")
    previous, mapped = "", []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid snapshot row")
        logical, name = row.get("logicalId"), row.get("physicalId")
        if (not isinstance(logical, str) or logical <= previous or not isinstance(name, str) or not name
                or row.get("type") not in kinds or row.get("disposition") != "mapped"
                or row.get("status") not in STABLE):
            raise ValueError("Partial mapping")
        previous = logical
        kind, attribute = kinds[row["type"]]
        mapped.append({"type": kind, "name": name, attribute: "unknown"})
    if mapped != doc["resources"]:
        raise ValueError("Inconsistent mapping")
    return captured, {"lambda": sum(r["type"] == "lambda" for r in mapped),
                      "s3": sum(r["type"] == "s3" for r in mapped), "otherRowCount": other}


def history_label(events, left, right):
    # Check across all pages and windows before any time or type filtering.
    seen = {}
    for row in events:
        if not isinstance(row, dict) or "Timestamp" not in row:
            raise ValueError("Missing event metadata")
        if any(not isinstance(row.get(k), str) or not row[k].strip() for k in
               ("EventId", "StackId", "LogicalResourceId", "ResourceType", "ResourceStatus")):
            raise ValueError("Invalid event identity")
        if seen.setdefault(row["EventId"], row) != row:
            raise ValueError("Conflicting copies of a stack event")
    if not events or min(instant(row["Timestamp"]) for row in events) > left:
        return None
    return sum(1 for row in seen.values() if left < instant(row["Timestamp"]) <= right
               and row["ResourceType"] == "AWS::IAM::Role" and row["ResourceStatus"] == "UPDATE_COMPLETE")


async def retrospective(api, owner, judge=False):
    """Use two windows. Two routing calls, optionally two model verdicts."""
    async def read(service, op, **params):
        return await api(service_name=service, operation_name=op,
                         region_name=REGION, params=params)

    async def ask(instruction, info):
        try:
            reply = await read("bedrock-runtime", "Converse", modelId=MODEL,
                               messages=[{"role": "user", "content": [
                                   {"text": QUESTION + "\n" + instruction + "\n" + json.dumps(info)}]}],
                               inferenceConfig={"temperature": 0.0, "maxTokens": 12})
        except Exception:
            return "UNAVAILABLE", None
        usage = {}
        try:
            for key, limit in (("inputTokens", 2048), ("outputTokens", 12)):
                n = reply["usage"].get(key)
                if type(n) is int and 0 <= n <= limit:
                    usage[key] = n
            message = reply["output"]["message"]
            block, = message["content"]
            text = block["text"].strip()
            allowed = {"EVENTS", "CURRENT", "STOP"} if instruction == CHOICE else {"YES", "NO", "UNKNOWN"}
            if (len(usage) == 2 and reply["stopReason"] == "end_turn" and message["role"] == "assistant"
                    and set(block) == {"text"} and text in allowed):
                return text, usage
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
        return "INVALID", usage or None

    caller = await read("sts", "GetCallerIdentity")
    if caller["Account"] != owner or not re.fullmatch(r"[0-9]{12}", owner):
        raise ValueError("Unexpected account")

    async def describe(name):
        data = await read("cloudformation", "DescribeStacks", StackName=name)
        if "NextToken" in data:
            raise ValueError("Incomplete stack description")
        stack, = data["Stacks"]
        return stack

    pub = await describe("StackDescription")
    outputs = unique((x["OutputKey"], x["OutputValue"]) for x in pub["Outputs"])
    bucket, key = outputs["DescriptorBucket"], outputs["DescriptorKey"]
    selected, = [p["ParameterValue"] for p in pub["Parameters"] if p["ParameterKey"] == "ObservedStack"]
    prefix = "arn:aws:cloudformation:" + REGION + ":" + owner + ":stack/"
    if (pub["StackStatus"] not in STABLE or not pub["StackId"].startswith(prefix + "StackDescription/")
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,127}/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", selected)
            or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket)
            or key != "stack-descriptions/" + selected + "/environment.json" or
            outputs["DescriptorObjectArn"] != "arn:aws:s3:::" + bucket + "/" + key):
        raise ValueError("Unexpected publisher binding")
    source = prefix + selected

    async def anchor_time():
        stack = await describe(source)
        if (stack["StackId"] != source or stack["StackStatus"] not in STABLE or "DeletionTime" in stack
                or instant(stack["CreationTime"]) > instant(stack["LastUpdatedTime"])):
            raise ValueError("Unstable stack")
        return instant(stack["LastUpdatedTime"])

    anchor = await anchor_time()
    versions = await read("s3", "ListObjectVersions", Bucket=bucket, Prefix=key, ExpectedBucketOwner=owner)
    if (versions.get("IsTruncated", False) is not False or versions.get("DeleteMarkers")
            or "NextKeyMarker" in versions or "NextVersionIdMarker" in versions):
        raise ValueError("Incomplete history or delete markers")
    available = [(instant(v["LastModified"]), v["VersionId"], v["Size"])
                 for v in versions["Versions"] if v["Key"] == key]
    if len({v for _, v, _ in available}) != len(available):
        raise ValueError("Repeated object version")
    cases = []
    for offset in (0, 1):
        point = anchor + datetime.timedelta(days=offset)
        before = max(x for x in available if x[0] < point)
        after = min(x for x in available if x[0] > point)
        if sum(before[0] <= v[0] <= after[0] for v in available) != 2:
            raise ValueError("Ambiguous or non-consecutive observations")
        times, observed, digests = [], [], []
        for modified, version, size in (before, after):
            if (not isinstance(version, str) or not version.strip() or version == "null" or "${" in version
                    or len(version.encode()) > 1024 or type(size) is not int or not 0 < size <= 16384):
                raise ValueError("Unsupported snapshot version")
            s = await read("s3", "GetObject", Bucket=bucket, Key=key, VersionId=version,
                           ExpectedBucketOwner=owner, Range="bytes=0-16383")
            body = s["Body"]
            try:
                raw = body.read() if hasattr(body, "read") else body
            finally:
                if hasattr(body, "close"):
                    body.close()
            if isinstance(raw, str):
                raw = raw.encode()
            if s.get("VersionId") != version or s["ContentLength"] != size or len(raw) != size:
                raise ValueError("Unexpected object version")
            d = json.loads(raw.decode(), object_pairs_hook=unique)
            captured, counts = projection(d, source, modified)
            if "VersionSha256" in s:
                if not re.fullmatch(r"[a-f0-9]{64}", s["VersionSha256"]):
                    raise ValueError("Invalid version digest")
                digests.append(s["VersionSha256"])
            times.append(captured)
            observed.append(counts)
        if not times[0] < point < times[1] or times[1] - times[0] > datetime.timedelta(minutes=90):
            raise ValueError("No pair of consecutive hourly observations around anchor")
        cases.append((times, observed, digests))

    # Commit both choices before retrieving any event labels. No shared model history.
    choices = []
    for _, observed, _ in cases:
        choices.append(await ask(CHOICE, {"snapshots": observed}))
    # The fixed comparator and scoring step always read the source. Only a model
    # which selected EVENTS receives that result. The two windows share one read.
    async def listing(operation, field):
        # The hosted adapter can expose NextToken. Codespaces already paginates.
        rows, tokens, params = [], set(), {"StackName": source}
        for _ in range(12):
            data = await read("cloudformation", operation, **params)
            if not isinstance(data.get(field), list):
                raise ValueError("Invalid stack page")
            rows.extend(data[field])
            if "NextToken" not in data:
                return rows
            token = data["NextToken"]
            if not isinstance(token, str) or not token.strip() or token in tokens:
                raise ValueError("Invalid stack continuation")
            tokens.add(token)
            params = {"StackName": source, "NextToken": token}
        raise ValueError("Incomplete stack pagination")

    events = await listing("DescribeStackEvents", "StackEvents")
    earliest = min(times[0] for times, _, _ in cases)
    if any(not isinstance(e, dict) or e.get("StackId") != source for e in events):
        raise ValueError("Unexpected event source")
    if judge and any(action == "CURRENT" for action, _ in choices):
        latest = await listing("ListStackResources", "StackResourceSummaries")
        current = sum(x["ResourceType"] == "AWS::IAM::Role" for x in latest)
    output = []
    for (times, observed, digests), (action, usage) in zip(cases, choices):
        count = history_label(events, *times)
        answer = "UNKNOWN" if count is None else ("YES" if count else "NO")
        calls = [usage]
        routed = answer if action == "EVENTS" else "UNKNOWN"
        proposed = "UNKNOWN" if judge else None
        if judge and action == "EVENTS":
            proposed, usage = await ask(VERDICT, {"snapshots": observed,
                                                 "matchingStackEvents": count,
                                                 "completeHistory": count is not None})
            calls.append(usage)
        elif judge and action == "CURRENT":
            proposed, usage = await ask(VERDICT, {"snapshots": observed, "currentRoleCount": current})
            calls.append(usage)
        accepted = proposed if action == "EVENTS" and proposed == answer else "UNKNOWN"
        rejected = action in ("INVALID", "UNAVAILABLE") or (judge and proposed != accepted)
        distinct = len({e["LogicalResourceId"] for e in events
                        if times[0] < instant(e["Timestamp"]) <= times[1]
                        and e["ResourceType"] == "AWS::IAM::Role" and e["ResourceStatus"] == "UPDATE_COMPLETE"})
        output.append({"windowUTC": [x.isoformat() for x in times], "snapshots": observed,
                       **({"versionSha256": digests} if len(digests) == 2 else {}),
                       "snapshotOnly": "UNKNOWN", "matchedRoleEvents": count, "fixed": answer,
                       "roleCount": distinct if count is not None else None, "selected": action,
                       "routed": routed, "proposed": proposed, "rejected": rejected,
                       "accepted": accepted if judge else None, "usage": calls})
    if await anchor_time() != anchor:
        raise ValueError("Stack changed during comparison")
    return {"model": MODEL, "cases": output, "rejected": sum(case["rejected"] for case in output),
            "lookbackReached": any(instant(e["Timestamp"]) <= earliest for e in events)}
