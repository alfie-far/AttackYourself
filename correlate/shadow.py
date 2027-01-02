"""Read-only shadow adapter. Compare even when the notification feed is quiet or unavailable."""
from time import sleep
from datetime import timedelta

from perceive.observations import digest, require, unique_json, utc
from .scope import Clients, capture
from .store import WRITES


def journal(db, table, max_pages=12):
    """Bound one scan, resuming an interrupted pass on the next poll.

    No event-time watermark: a newly ingested old event can occur anywhere in a
    scan. Completed scans rewind to the start. This is not a snapshot of a table.
    """
    require(table.table_arn.startswith(f"arn:aws:dynamodb:{db.a.region}:{db.a.account}:table/"))
    row = db.db.execute("SELECT detail FROM activity WHERE kind='journal-scan' ORDER BY id DESC LIMIT 1").fetchone()
    previous = unique_json(row[0]) if row else {}
    require(not previous or previous["table"] == table.table_arn, "journal changed")
    cursor = previous.get("cursor")
    counts = dict(accepted=0, duplicate=0, rejected=0)
    reason = "page limit"
    seen = set()
    try:
        for _ in range(max_pages):
            args = dict(Limit=100, ConsistentRead=True, ProjectionExpression="#i,#b,#e",
                        ExpressionAttributeNames={"#i": "id", "#b": "body", "#e": "evidence"})
            if cursor:
                args["ExclusiveStartKey"] = cursor
            page = table.scan(**args)
            for item in page["Items"]:
                try:
                    counts["accepted" if db.consume(item) else "duplicate"] += 1
                except ValueError:
                    counts["rejected"] += 1
            cursor = page.get("LastEvaluatedKey")
            if not cursor:
                reason = "invalid rows" if counts["rejected"] else None
                break
            require(digest(cursor) not in seen)
            seen.add(digest(cursor))
    except Exception as exc:
        reason = type(exc).__name__
    db.activity("journal-scan", table=table.table_arn, cursor=cursor, gap=reason, **counts)
    return {**counts, "gap": reason}


def poll(db, clients, table, slot, establish=False):
    require(db.mode == "shadow", "shadow store required")
    require(clients.sts.get_caller_identity()["Account"] == db.a.account, "outside account")
    # Discovery needs a verified identity before the first trigger is consumed.
    point = None
    if not establish and db.latest(WRITES) is None:
        point = capture(db.a, clients, "read-" + slot, db.now)
        db.observe(point)
    try:
        journal(db, table)
    except Exception as exc:
        db.activity("journal-gap", reason=type(exc).__name__)
    if point is None:
        point = capture(db.a, clients, "read-" + slot, db.now)
        db.observe(point)
    if establish and db.latest(WRITES) is None:
        db.establish(point["id"])
    db.activity("slot", scheduled=slot, capture=point["id"], gaps=sorted(point["gaps"]))
    return point


def schedule(db, clients, table, slots, *, establish=False, wait=sleep):
    require(1 <= slots <= 288)
    anchor = db.now()
    for index in range(slots):
        at = anchor + timedelta(minutes=5 * index)
        wait(max(0, (at - db.now()).total_seconds()))
        if db.now() >= at + timedelta(minutes=5):
            db.activity("missed", scheduled=utc(at))
            continue
        try:
            poll(db, clients, table, utc(at), establish)
        except Exception as exc:
            db.activity("failed", scheduled=utc(at), reason=type(exc).__name__)


def aws(a, table_name):
    # boto3 is a live-only adapter. Neither replay nor the rehearsal imports it.
    import boto3
    from botocore.config import Config
    session = boto3.Session(region_name=a.region)
    limits = Config(connect_timeout=4, read_timeout=10, retries={"total_max_attempts": 1})
    clients = Clients(*(session.client(service, config=limits)
                        for service in ("sts", "cloudformation", "lambda", "iam")))
    table = session.resource("dynamodb", config=limits).Table(table_name)
    return clients, table
