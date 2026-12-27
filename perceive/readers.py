"""Two deterministic projections of the journal. No source clients or model calls."""

import os
from pathlib import Path
from observations import World, unique_json, verify, require, utc, instant, INVENTORY, HISTORY, NATIVE, TRAIL, HEALTH, digest


def timeline(core):
    return {"channel": "timeline", "kind": core["kind"], "subject": core["subject"],
            "source": core["source"]["kind"], "coverage": core["coverage"]["status"],
            **core["facts"]}


def specialist(body):
    schema, fields = body["detail"]["schema"], body["detail"]["data"]
    if schema == INVENTORY:
        return {"channel": "inventory", **fields}
    if schema in {NATIVE, HISTORY}:
        role = fields["ResourceType"] == "AWS::IAM::Role" and fields["ResourceStatus"] == "UPDATE_COMPLETE"
        return {"channel": "role-updates" if role else "deployments", **fields,
                "source": "eventbridge" if schema == NATIVE else "stack-history"}
    if schema == TRAIL:
        return {"channel": "cloudtrail", **fields, "outcome": body["facts"]["outcome"]}
    if schema == HEALTH:
        return {"channel": "health", **fields}
    raise ValueError("unknown detail profile")


def views(world, item):
    body = verify(world, unique_json(item["body"]), unique_json(item["evidence"]))
    require(body["id"] == item["id"])
    timestamp = utc(instant(body["occurredAt"] or body["observedAt"]))
    link = {"position": timestamp + "#" + body["id"], "id": body["id"],
            "worldRef": world.ref, "reference": body["source"]["reference"],
            "occurredAt": body["occurredAt"], "observedAt": body["observedAt"],
            "ingestedAt": body["ingestedAt"], "expires": int(item["expires"])}
    core = {k: v for k, v in body.items() if k != "detail"}
    return [{**link, **timeline(core)}, {**link, **specialist(body)}]


def handler(event, context):
    import boto3
    world = World(os.environ["OWNER"], os.environ["AWS_REGION"], os.environ["OBSERVED"])
    world.own(context.invoked_function_arn.split(":")[4], context.invoked_function_arn.split(":")[3])
    table = boto3.resource("dynamodb").Table(os.environ["FEED"])
    if event == {"mode": "check"}:
        return {"version": "0.1", "ready": table.table_status == "ACTIVE",
                "source": digest(Path(__file__).read_text().strip())}
    for record in event["Records"]:
        require(record["eventSourceARN"].startswith(os.environ["STREAM_PREFIX"]))
        if record["eventName"] != "INSERT":
            continue
        image = record["dynamodb"]["NewImage"]
        item = {k: image[k]["S"] for k in ("id", "body", "evidence")}
        item["expires"] = image["expires"]["N"]
        for row in views(world, item):
            table.put_item(Item=row)
