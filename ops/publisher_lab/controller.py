"""Single-writer trial Lambda. Account sources are read-only. All writes stay in the lab."""
import os
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from correlate import investigate
from correlate.scope import Approval, Clients, capture, clock
from correlate.store import Store, WRITES, TRUST
from perceive.observations import (NATIVE, digest, encode, instant, inventory, project,
                                   require, unique_json, utc)

STATE = "trial/ledger.sqlite"
SLOTS = 288


def delivery(db, item):
    """Exercise a duplicate on the real receipt without changing its source fields."""
    fresh = db.consume(item)
    if fresh:
        require(not db.consume(item), "repeat must be idempotent")
        db.activity("duplicate-rejected", receipt=item["id"])


def poll(db, feed, journal, start):
    return sum(scan(db, feed, journal, start, channel) for channel in ("deployments", "role-updates"))


def scan(db, feed, journal, start, channel):
    # The timeline uses event time. Re-read from the beginning of this small,
    # bounded trial to recover late delivery. Never use the feed as evidence.
    params = dict(KeyConditionExpression="#c = :c AND #p >= :p",
                  ExpressionAttributeNames={"#c": "channel", "#p": "position"},
                  ExpressionAttributeValues={":c": channel, ":p": utc(start)},
                  ConsistentRead=True, Limit=50)
    cursor = db.db.execute("SELECT detail FROM activity WHERE kind=? ORDER BY id DESC LIMIT 1",
                           ("cursor-" + channel,)).fetchone()
    resume = unique_json(cursor[0])["key"] if cursor else None
    if resume:
        params["ExclusiveStartKey"] = resume
    seen = 0
    for _ in range(5):
        page = feed.query(**params)
        for link in page["Items"]:
            if link.get("source") != "eventbridge" or link.get("stackName") != db.a.publisher_stack.split("/")[-2]:
                continue
            item = journal.get_item(Key={"id": link["id"]}, ConsistentRead=True).get("Item")
            require(item and item["id"] == link["id"], "missing journal row")
            proof = unique_json(item["evidence"])
            require(proof["profile"] == NATIVE and proof["key"][0] == db.a.publisher_stack)
            require(unique_json(item["body"])["source"]["reference"] == link["reference"])
            # Withhold new description notifications for one delivery cycle.
            # A direct read still observes the change. Next poll replays the missing row.
            if (proof["fields"]["LogicalResourceId"] == db.a.function_logical
                    and not db.db.execute("SELECT 1 FROM receipt WHERE id=?", (item["id"],)).fetchone()):
                held = db.db.execute("SELECT 1 FROM activity WHERE kind='held' AND detail=?",
                                     (encode({"receipt": item["id"]}),)).fetchone()
                if not held:
                    db.activity("held", receipt=item["id"])
                    continue
                db.activity("late-recovery", receipt=item["id"])
            delivery(db, item)
            seen += 1
        if not page.get("LastEvaluatedKey"):
            if resume:
                db.activity("cursor-" + channel, key=None)
            return seen
        params["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    db.activity("cursor-" + channel, key=params["ExclusiveStartKey"])
    return seen


def publish(db, clients, s3, code, slot):
    a = db.a
    point = capture(a, clients, "guard-" + str(slot), now=db.now)
    facts = point["facts"]
    require(not point["gaps"] and db._bound(point) and facts.get("function.destination") == a.destination)
    policies = facts["role.permissions"]["policies"]
    require(set(policies) == {"inline/InventoryObject"})
    targets = policies["inline/InventoryObject"]["grants"]
    approved = digest(a.object_arn)
    extra = digest("arn:aws:s3:::" + a.destination["DESCRIPTOR_BUCKET"] + "/control/unused.json")
    require(all(g["action"].lower() == "s3:putobject" for g in targets)
            and sorted(g["resource"] for g in targets) in ([approved], sorted([approved, extra])))
    client = clients.lambda_
    conf = client.get_function_configuration(FunctionName=a.function_arn)
    require(conf["State"] == "Active" and conf["CodeSha256"] == code and conf["Role"] == a.role_arn
            and conf["Environment"]["Variables"] == a.destination and conf["LastUpdateStatus"] == "Successful")
    db.activity("preflight", slot=slot, evidence=digest(point), code=code)
    response = client.invoke(FunctionName=a.function_arn, InvocationType="RequestResponse", Payload=b"{}")
    require(response["StatusCode"] == 200 and "FunctionError" not in response)
    version = unique_json(response["Payload"].read(4096))["sourceVersion"]
    obj = s3.get_object(Bucket=a.destination["DESCRIPTOR_BUCKET"], ExpectedBucketOwner=a.account,
                        Key=a.destination["DESCRIPTOR_KEY"], VersionId=version)
    require(obj["VersionId"] == version and 0 < obj["ContentLength"] < 100000)
    proof = inventory(db.world, unique_json(obj["Body"].read(100000)), version)
    body = project(db.world, proof, proof["fields"]["capturedAt"], utc(db.now()))
    delivery(db, dict(id=body["id"], body=encode(body), evidence=encode(proof)))
    db.activity("published", receipt=body["id"], version=version)
    return version


class OneAttempt:
    """Persist the dispatch before the call. Simulate a lost reply at the caller only."""
    def __init__(self, db, invoke, persist):
        self.db, self.invoke, self.persist = db, invoke, persist

    def invoke_agent_runtime(self, **kwargs):
        self.persist()
        response = self.invoke(**kwargs)
        stream = response["response"]
        try:
            require(response["statusCode"] == 200 and len(stream.read(65537)) <= 65536)
        finally:
            stream.close()
        self.db.activity("injected-ack-timeout", request=response["ResponseMetadata"]["RequestId"])
        raise TimeoutError("deliberately discard reply after delivery")


def finish(db, s3, config, result):
    if "caseId" in result:
        status = result["status"]
        if status == "ambiguous":
            return
        investigate.close(db, s3, bucket=config["BUCKET"], case_id=result["caseId"],
                          status={"checked": "resolved", "expired": "expired"}.get(status, "cancelled"))


def reconcile(db, s3, config):
    pending = db.db.execute("""SELECT case_id,detail FROM case_log WHERE stage='reserved'
        AND case_id NOT IN (SELECT case_id FROM case_log WHERE stage='closed')""").fetchone()
    if pending:
        result = investigate.recover(db, s3, bucket=config["BUCKET"], case_id=pending[0])
        if result["status"] == "ambiguous" and db.now() >= instant(unique_json(pending[1])["deadline"]):
            result["status"] = "expired"
        finish(db, s3, config, result)
        db.activity("reconciled-dispatch", status=result["status"])
        return result


def assess(db, clients, s3, runtime, config, point_id, live, pending):
    """Update current state from fresh facts only. The agent cannot publish a revision."""
    a = db.a
    result = pending or {"status": "shadow"}
    point = capture(a, clients, point_id, now=db.now)
    db.observe(point)
    if not db.latest(WRITES):
        require(point["facts"].get("role.permissions", {}).get("shape") == "only-approved"
                and point["facts"].get("function.destination") == a.destination, "unapproved baseline")
        db.establish(point_id)
    elif live and not pending and config.get("BUDGET") == "1":
        result = investigate.run(db, clients, s3, runtime, bucket=config["BUCKET"],
                                 runtime_arn=config["RUNTIME"], model_id=investigate.MODEL, budget=1,
                                 note_version=config["NOTE"], deadline=db.now() + timedelta(minutes=12))
        if result["status"] != "already-reserved":
            finish(db, s3, config, result)
    if result["status"] == "ambiguous":
        # Preserve the admitted point and decision set through the next
        # read-only recovery. Never overwrite them with a confirmation.
        db.activity("unsettled", question=WRITES, reason=result["status"])
        return result
    # A second capture checks that the individual APIs still agree. Stale,
    # incomplete or diverging evidence cannot settle a newer concern.
    if db.open(WRITES) or db.open(TRUST):
        confirmation = capture(a, clients, point_id + "-confirm", now=db.now)
        db.observe(confirmation)
        if point["facts"] != confirmation["facts"]:
            db.activity("unsettled", reason="observations diverged")
            return result
        point_id = confirmation["id"]
    for question in (WRITES, TRUST):
        ids = db.open(question)
        if not ids:
            continue
        if question == WRITES and result["status"] == "source-gap":
            db.activity("unsettled", question=question, reason=result["status"])
            continue
        try:
            db.resolve(question, ids, point_id)
        except ValueError:
            db.activity("unsettled", question=question, reason="insufficient evidence")
    return result


def checkpoint(path, s3, common, etag):
    state = path.read_bytes()
    require(0 < len(state) <= 16000000)
    old = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
    resp = s3.put_object(**common, Key=STATE, Body=state, **old)
    require(resp["VersionId"] != "null")
    return resp["ETag"], resp["VersionId"]


def cycle(path, event, context, env, clients, s3, dynamo, runtime, now=clock):
    began = time.monotonic()
    a = Approval(**unique_json(env["APPROVAL"]))
    require(a.pin == env["PIN"] and a.region == env["AWS_REGION"]
            and a.destination["DESCRIPTOR_BUCKET"] != env["BUCKET"])
    require(context.invoked_function_arn == env["CONTROLLER"])
    require(clients.sts.get_caller_identity()["Account"] == a.account)
    start = instant(env["START"])
    scheduled = set(event) == {"scheduled"}
    if scheduled:
        expected = instant(event["scheduled"])
        offset = (expected - start).total_seconds()
        require(0 <= offset < SLOTS * 300 and offset % 300 == 0 and 0 <= (now() - expected).total_seconds() < 300)
        slot = int(offset / 300)
    else:
        require(event == {"shadow": True} and now() < start, "outside shadow window")
        slot = -1
    common = dict(Bucket=env["BUCKET"], ExpectedBucketOwner=a.account)
    listed = s3.list_objects_v2(**common, Prefix=STATE, MaxKeys=1)
    etag = None
    if listed.get("Contents"):
        obj = s3.get_object(**common, Key=STATE)
        require(0 < obj["ContentLength"] <= 16000000 and obj["VersionId"] != "null")
        data = obj["Body"].read(16000001)
        require(len(data) == obj["ContentLength"])
        path.write_bytes(data)
        path.chmod(0o600)
        etag = obj["ETag"]
    else:
        require(slot <= 0, "missing checkpoint")
    version = None

    def save():
        nonlocal etag, version
        etag, version = checkpoint(path, s3, common, etag)

    with Store(path, a, mode="trial", now=now) as db:
        # With a persisted dispatch, re-delivery can only reconcile. Never recapture
        # using the original point ID or submit a second paid operation.
        retry = db.point("poll-" + str(slot)) is not None
        marker = encode({"slot": slot})
        if db.db.execute("SELECT 1 FROM activity WHERE kind='complete' AND detail=?", (marker,)).fetchone():
            return {"duplicate": slot}
        if not etag:
            db.activity("schedule", start=utc(start), slots=SLOTS)
        pending = reconcile(db, s3, env)
        db.activity("begin", slot=slot)
        if scheduled:
            previous = db.db.execute("SELECT detail FROM activity WHERE kind='complete' ORDER BY id DESC LIMIT 1").fetchone()
            last_slot = unique_json(previous[0])["slot"] if previous else -1
            require(slot > last_slot, "out of order schedule")
            for missed in range(last_slot + 1, slot):
                db.activity("missed", scheduled=utc(start + timedelta(seconds=300 * missed)))
        feed_gap, receipts = None, 0
        try:
            receipts = poll(db, dynamo.Table("AttackYourselfObservationFeed"),
                            dynamo.Table("AttackYourselfObservations"), start)
        except Exception as exc:
            feed_gap = type(exc).__name__
            db.activity("journal-gap", slot=slot, reason=feed_gap)
        manifest = None
        if scheduled and slot % 12 == 0 and not retry:
            try:
                manifest = publish(db, clients, s3, env["CODE"], slot)
            except Exception as exc:
                db.activity("inventory-gap", slot=slot, reason=type(exc).__name__)
        bounded = OneAttempt(db, runtime.invoke_agent_runtime, save)
        point_id = "poll-" + str(slot) + ("-recovery" if retry else "")
        case = assess(db, clients, s3, bounded, env, point_id, scheduled and not feed_gap, pending)
        if scheduled:
            db.activity("slot", scheduled=utc(expected), capture=point_id, gaps=sorted(db.point(point_id)["gaps"]))
        if case["status"] == "checked":
            db.activity("recovery", caseId=case["caseId"], method="versioned outcome read")
        current = db.latest(WRITES)
        state = {q: db.reliance(q) for q in (WRITES, TRUST)}
        last = db.db.execute("SELECT revision,outcome,matched FROM decision WHERE input=? AND question=?",
                             (point_id, WRITES)).fetchone()
        summary = dict(slot=slot, at=utc(now()), approval=a.pin, revision=current["revision"],
                       conclusion=unique_json(current["conclusion"]), reliance=state, case=case,
                       journalRows=receipts, journalGap=feed_gap, manifest=manifest,
                       compared=dict(last) if last else None, latencyMs=int((time.monotonic()-began)*1000),
                       request=context.aws_request_id)
        db.activity("summary", **summary)
        db.activity("complete", slot=slot)
    save()
    summary["ledgerVersion"] = version
    s3.put_object(**common, Key=f"trial/slots/{slot:03d}.json", ContentType="application/json",
                  IfNoneMatch="*", Body=encode(summary).encode())
    print(encode({k: summary[k] for k in ("slot", "revision", "reliance", "journalRows", "journalGap", "latencyMs")}))
    return summary


def handler(event, context):
    import boto3
    from botocore.config import Config
    config = Config(connect_timeout=3, read_timeout=35, retries={"total_max_attempts": 1})

    def client(name):
        return boto3.client(name, config=config)

    clients = Clients(client("sts"), client("cloudformation"), client("lambda"), client("iam"))
    with tempfile.TemporaryDirectory() as root:
        return cycle(Path(root) / "trial.db", event, context, os.environ, clients, client("s3"),
                     boto3.resource("dynamodb", config=config), client("bedrock-agentcore"))
