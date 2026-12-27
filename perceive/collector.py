"""Sydney input processing. All AWS reads are fixed by the configured World."""

import os
from pathlib import Path
import time
from datetime import timedelta
from observations import World, encode, unique_json, instant, utc, require, project, verify, evidence, HEALTH, INVENTORY, TRAIL, stack_change, trail_write, inventory, digest, datetime, timezone


def now():
    return datetime.now(timezone.utc)


def insert(table, world, proof, seen, clock):
    body = project(world, proof, seen, utc(clock))
    item = {"id": body["id"], "body": encode(body), "evidence": encode(proof),
            "expires": int(clock.timestamp()) + 31 * 86400}
    require(len(encode(item).encode()) < 370000, "oversize observation")
    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
        return True
    except Exception as exc:
        if getattr(exc, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        original = table.get_item(Key={"id": body["id"]}, ConsistentRead=True)["Item"]
        old = verify(world, unique_json(original["body"]), unique_json(original["evidence"]))
        require(old["id"] == body["id"] and old["source"] == body["source"], "conflicting evidence")
        return False


def versions(client, world, bucket, key, left, right):
    params = {"Bucket": bucket, "Prefix": key, "ExpectedBucketOwner": world.account, "MaxKeys": 100}
    for _ in range(12):
        page = client.list_object_versions(**params)
        for row in page.get("Versions", []):
            if row["Key"] != key:
                continue
            if row["LastModified"] < left - timedelta(minutes=1):
                return
            if row["LastModified"] > right + timedelta(minutes=1):
                continue
            version = row["VersionId"]
            raw = client.get_object(Bucket=bucket, Key=key, VersionId=version, ExpectedBucketOwner=world.account)
            require(raw["VersionId"] == version and raw["ContentLength"] < 1000000)
            doc = unique_json(raw["Body"].read())
            if left < instant(doc["capturedAt"]) <= right:
                yield inventory(world, doc, version)
        if not page.get("IsTruncated"):
            return
        params.update(KeyMarker=page["NextKeyMarker"], VersionIdMarker=page["NextVersionIdMarker"])
    raise ValueError("inventory pagination cap")


def history(client, world, left, right):
    params = {"StackName": world.stack}
    for _ in range(12):
        page = client.describe_stack_events(**params)
        for event in page["StackEvents"]:
            require(event["StackId"] == world.stack)
            if event["Timestamp"] <= left:
                return
            if event["Timestamp"] <= right:
                yield stack_change(world, event)
        require(page.get("NextToken"), "history did not reach left boundary")
        params["NextToken"] = page["NextToken"]
    raise ValueError("history pagination cap")


def writes(client, world, left, right):
    params = {"LookupAttributes": [{"AttributeKey": "ReadOnly", "AttributeValue": "false"}],
              "StartTime": left, "EndTime": right, "MaxResults": 50}
    for _ in range(10):
        page = client.lookup_events(**params)
        for row in page["Events"]:
            if unique_json(row["CloudTrailEvent"]).get("eventType") == "AwsApiCall":
                yield trail_write(world, row)
        if not page.get("NextToken"):
            return
        params["NextToken"] = page["NextToken"]
        time.sleep(0.6)
    raise ValueError("history pagination cap")


def collect(table, world, source, entries, left, right, request, live):
    counts = {"new": 0, "duplicate": 0, "late": 0}
    status, limit = "complete", "Bounded to the named projection and collection window."
    latest = None
    try:
        for entry in entries:
            seen = utc(now())
            if entry["profile"] == INVENTORY:
                seen = entry["fields"]["capturedAt"]
                latest = max(latest or instant(seen), instant(seen))
            if entry["profile"] == TRAIL and instant(entry["fields"]["eventTime"]) < right - timedelta(minutes=5):
                counts["late"] += 1
            counts["new" if insert(table, world, entry, seen, now()) else "duplicate"] += 1
        if source == "inventory" and (latest is None or (live and right - latest > timedelta(minutes=90))):
            raise ValueError("missing or stale inventory")
        if source == "cloudtrail":
            status, limit = "partial", "Regional write API events only. Source delivery may exceed the overlap."
    except Exception as exc:
        status = "failed" if not (counts["duplicate"] + counts["new"]) else "partial"
        limit = "Capture gap. " + type(exc).__name__
        if isinstance(exc, ValueError) and str(exc) in {
            "history did not reach left boundary", "missing or stale inventory", "conflicting evidence",
            "inventory pagination cap", "history pagination cap"}:
            limit = str(exc)
        raise
    finally:
        report = {"source": source, "start": utc(left), "end": utc(right), "status": status,
                  "limit": limit, "counts": counts, "latestSnapshot": utc(latest) if latest else None}
        insert(table, world, evidence(HEALTH, [source, request], report), utc(now()), now())
        print(encode({"source": source, "status": status, "counts": counts, "limit": limit}))
    return counts


def handler(event, context):
    import boto3
    world = World(os.environ["OWNER"], os.environ["AWS_REGION"], os.environ["OBSERVED"])
    world.own(context.invoked_function_arn.split(":")[4], context.invoked_function_arn.split(":")[3])
    table = boto3.resource("dynamodb").Table(os.environ["JOURNAL"])
    if event == {"mode": "check"}:
        return {"version": "0.1", "ready": table.table_status == "ACTIVE",
                "source": digest(Path(__file__).read_text().strip())}
    if event.get("source") == "aws.cloudformation":
        proof = stack_change(world, event, native=True)
        fresh = insert(table, world, proof, utc(now()), now())
        print(encode({"native": "stored" if fresh else "duplicate", "event": digest(event["id"])}))
        return {"new": fresh}

    live = event == {"mode": "poll"}
    if live:
        right = now()
        left = right - timedelta(hours=3)
    else:
        require(set(event) == {"mode", "start", "end"} and event["mode"] == "history")
        left, right = instant(event["start"]), instant(event["end"])
        require(timedelta(0) < right - left <= timedelta(hours=3) and right <= now())
    tasks = [
        ("inventory", versions(boto3.client("s3"), world, os.environ["BUCKET"], os.environ["OBJECT_KEY"],
                               left, right), left),
        ("stack-history", history(boto3.client("cloudformation"), world, left, right), left)]
    if live:
        start = right - timedelta(minutes=30)
        tasks.append(("cloudtrail", writes(boto3.client("cloudtrail"), world, start, right), start))
    failed, totals = [], {}
    for name, entries, begin in tasks:
        try:
            totals[name] = collect(table, world, name, entries, begin, right, context.aws_request_id, live)
        except Exception as exc:
            failed.append(name + "/" + type(exc).__name__ + "/" +
                          getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
    if failed:
        raise RuntimeError("Collection gaps " + ",".join(failed))
    if live:
        print("PERCEIVE_POLL_OK")
    return totals
