"""Closed v0.1 producers. Only selected evidence fields cross the store boundary."""

import hashlib
import json
import re
from datetime import datetime, timezone

INVENTORY = "aws.cloudformation.inventory@1"
HISTORY = "aws.cloudformation.stack-event@1"
NATIVE = "aws.cloudformation.status@1"
TRAIL = "aws.cloudtrail.management-write@1"
HEALTH = "perceive.collection@1"


def require(condition, message="invalid observation"):
    if not condition:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def token(value):
    require(isinstance(value, str) and 0 < len(value) <= 1024 and not re.search(r"\s", value))
    return value


def instant(value):
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", token(value)))
    return datetime.fromisoformat(value)


def utc(t):
    require(t.tzinfo is not None)
    return t.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def unique_json(data):
    def pairs(items):
        require(len(items) == len(dict(items)), "duplicate JSON key")
        return dict(items)
    return json.loads(data, object_pairs_hook=pairs)


class World:
    def __init__(self, account, region, stack):
        require(re.fullmatch("[0-9]{12}", account) and re.fullmatch("[a-z0-9-]+", region))
        self.account, self.region = account, region
        self.ref = f"aws-{account}-{region}@1"
        self.prefix = f"arn:aws:cloudformation:{region}:{account}:stack/"
        self.stack = self.checked(stack)

    def checked(self, arn):
        require(token(arn).startswith(self.prefix)
                and re.fullmatch(r"[a-zA-Z][-a-zA-Z0-9]*/[0-9a-fA-F-]{36}", arn[len(self.prefix):]),
                "wrong stack identity")
        return arn

    def own(self, account, region):
        require(account == self.account and region == self.region, "outside World")


def evidence(profile, key, fields):
    return {"profile": profile, "key": key, "fields": fields}


def inventory(world, raw, version):
    stack = world.checked(raw["source"]["stackArn"])
    require(stack == world.stack and raw["region"] == world.region and raw["schemaVersion"] == 1)
    require(raw["source"]["scope"] == "direct-stack-resources"
            and raw["source"]["operation"] == "cloudformation:ListStackResources")
    require(token(version) != "null")
    instant(raw["capturedAt"])
    rows = raw["source"]["rows"]
    cov = raw["coverage"]
    require(cov["paginationComplete"] is True and cov["pageCount"] > 0)
    require(len(set(token(r["logicalId"]) for r in rows)) == len(rows))
    require(isinstance(cov["unsupportedRowCount"], int) and cov["unsupportedRowCount"] >= 0)
    kinds = {"AWS::S3::Bucket": "s3", "AWS::Lambda::Function": "lambda"}
    mapped = []
    for row in rows:
        kind = kinds[row["type"]]
        if row["disposition"] == "mapped":
            require(row["status"] in {"CREATE_COMPLETE", "UPDATE_COMPLETE", "IMPORT_COMPLETE"})
            mapped.append([kind, row["logicalId"], digest(token(row["physicalId"]))])
        else:
            require(row["disposition"] in {"missing-physical-id", "excluded-status"})
    require(sorted((a, c) for a, _, c in mapped) ==
            sorted((r["type"], digest(token(r["name"]))) for r in raw["resources"]))
    return evidence(INVENTORY, [stack, version], {
        "capturedAt": raw["capturedAt"], "unsupportedRowCount": cov["unsupportedRowCount"],
        "excluded": len(rows) - len(mapped), "mapped": mapped, "documentHash": digest(raw)})


def stack_change(world, event, native=False):
    if native:
        world.own(event["account"], event["region"])
        require(event["source"] == "aws.cloudformation")
        typ = event["detail-type"]
        require(typ in {"CloudFormation Stack Status Change", "CloudFormation Resource Status Change"})
        d = event["detail"]
        root = typ == "CloudFormation Stack Status Change"
        arn = world.checked(d["stack-id"])
        logical = arn.split("/")[-2] if root else d["logical-resource-id"]
        kind = "AWS::CloudFormation::Stack" if root else d["resource-type"]
        status, ts, event_id = d["status-details"]["status"], event["time"], event["id"]
        physical = d.get("physical-resource-id")
    else:
        arn = world.checked(event["StackId"])
        require(arn == world.stack)
        logical, kind = event["LogicalResourceId"], event["ResourceType"]
        status, ts, event_id = event["ResourceStatus"], utc(event["Timestamp"]), event["EventId"]
        physical = event.get("PhysicalResourceId")
    instant(ts)
    return evidence(NATIVE if native else HISTORY, [arn, token(event_id)], {
        "LogicalResourceId": token(logical), "ResourceType": token(kind),
        "ResourceStatus": token(status), "at": ts,
        "physicalHash": digest(physical) if physical else None})


def trail_write(world, record):
    event = unique_json(record["CloudTrailEvent"])
    world.own(event["recipientAccountId"], event["awsRegion"])
    require(event["eventID"] == record["EventId"] and event["eventName"] == record["EventName"])
    require(event["eventSource"] == record["EventSource"])
    require(event.get("eventCategory") == "Management" and event["readOnly"] is False)
    instant(event["eventTime"])
    service, operation = token(event["eventSource"]), token(event["eventName"])
    # Keep names only for known resource fields. Never persist parameter values,
    # policy documents, status reasons, tokens, user data or raw requests.
    fields = {"ssm.amazonaws.com": "name", "cloudformation.amazonaws.com": "stackName",
              "lambda.amazonaws.com": "functionName", "sqs.amazonaws.com": "queueName",
              "s3.amazonaws.com": "bucketName", "dynamodb.amazonaws.com": "tableName"}
    params = event.get("requestParameters")
    name = params.get(fields.get(service)) if isinstance(params, dict) else None
    identity = event.get("userIdentity") or {}
    actor = identity.get("principalId") or identity.get("arn")
    return evidence(TRAIL, token(event["eventID"]), {
        "eventTime": event["eventTime"], "eventName": operation, "eventSource": service,
        "errorCode": str(event.get("errorCode") or "")[:120],
        "actorHash": digest(actor) if actor else None,
        "targetName": name if isinstance(name, str) and re.fullmatch(r"[-\w.:/]{1,256}", name) else None})


def action_for(name):
    name = name.lower()
    for prefixes, action in [(("create", "runinstances", "import"), "create"),
                             (("delete", "remove", "terminate"), "delete"),
                             (("update", "modify", "add", "put", "set", "tag", "untag", "attach",
                               "detach", "change", "enable", "disable", "replace"), "update"),
                             (("connect",), "connect")]:
        if name.startswith(prefixes):
            return action
    return "execute"


def project(world, proof, observed, ingested):
    instant(observed)
    instant(ingested)
    profile, key, data = proof["profile"], proof["key"], proof["fields"]
    source = profile.rsplit(".", 1)[0]
    oid = "obs-" + digest([world.ref, profile, key])
    pin = "evidence-" + digest([world.ref, proof]) + "@1"
    related, occurred = [], None
    if profile in {INVENTORY, HISTORY, NATIVE}:
        stack = world.checked(key[0])
        require(profile == NATIVE or stack == world.stack)
        stack_ref = "deployment.stack:" + digest(stack)
    if profile == INVENTORY:
        require(data["capturedAt"] == observed)
        kind, subject, facts = "state", stack_ref, {"category": "inventory"}
        counts = {"lambda": 0, "s3": 0, "unsupportedRowCount": data["unsupportedRowCount"]}
        for resource, logical, physical in data["mapped"]:
            counts[resource] += 1
            ref = ("storage.bucket:" if resource == "s3" else "compute.function:")
            related.append({"role": "target", "ref": ref + digest([stack, logical, physical])})
        detail = counts
        coverage = {"scope": "direct-stack-lambda-and-s3", "status": "complete",
                    "limitations": ["Only mapped direct Lambda and S3 resources. No role or change history."]}
    elif profile in {HISTORY, NATIVE}:
        kind, occurred = "activity", data["at"]
        resource, status = data["ResourceType"], data["ResourceStatus"]
        role = resource == "AWS::IAM::Role"
        if resource == "AWS::CloudFormation::Stack" and data["LogicalResourceId"] == stack.split("/")[-2]:
            subject = stack_ref
        else:
            prefix = {"AWS::IAM::Role": "identity.role", "AWS::Lambda::Function": "compute.function",
                      "AWS::S3::Bucket": "storage.bucket"}.get(resource, "deployment.member")
            subject = prefix + ":" + digest([stack, data["LogicalResourceId"], data["physicalHash"] or key[1]])
            related.append({"role": "container", "ref": stack_ref})
        outcome = ("failed" if status.endswith("_FAILED") else
                   "succeeded" if status in {"CREATE_COMPLETE", "UPDATE_COMPLETE", "IMPORT_COMPLETE",
                                              "DELETE_COMPLETE"} else "unknown")
        facts = {"category": "identity" if role else "configuration",
                 "action": action_for(status), "outcome": outcome}
        detail = {k: data[k] for k in ["LogicalResourceId", "ResourceType", "ResourceStatus"]}
        detail["EventId"] = key[1]
        if profile == NATIVE:
            detail["stackName"] = stack.split("/")[-2]
        coverage = {"scope": "single-stack-event", "status": "partial",
                    "limitations": ["One reported status. No effective policy or final workload state."]}
    elif profile == TRAIL:
        kind, occurred = "activity", data["eventTime"]
        error = data["errorCode"]
        outcome = ("denied" if any(x in error for x in ["AccessDenied", "Unauthorized", "Forbidden"])
                   else "failed" if error else "unknown")
        subject = "management.request:" + digest(key)
        if data["actorHash"]:
            related.append({"role": "actor", "ref": "principal.reported:" + data["actorHash"]})
        if data["targetName"]:
            related.append({"role": "target", "ref": "resource.name:" +
                            digest([data["eventSource"], data["targetName"]])})
        facts = {"category": "configuration", "action": action_for(data["eventName"]), "outcome": outcome}
        detail = {field: data[field] for field in ("eventName", "eventSource", "targetName", "errorCode")}
        coverage = {"scope": "regional-management-write", "status": "partial",
                    "limitations": ["One recorded request. No data events or proof of final state."]}
    else:
        require(profile == HEALTH)
        kind, subject = "report", "collector:" + token(data["source"])
        require(data["status"] in {"partial", "complete", "failed"})
        coverage = {"scope": token(data["source"]), "status": data["status"],
                    "limitations": [data["limit"]]}
        facts = {"category": "inventory", "outcome": "failed" if data["status"] == "failed" else "unknown"}
        detail = data
    if occurred is not None:
        instant(occurred)
    return {"schemaVersion": "0.1", "id": oid, "worldRef": world.ref, "kind": kind,
            "subject": subject, "related": related, "occurredAt": occurred,
            "observedAt": observed, "ingestedAt": ingested,
            "source": {"kind": source, "reference": pin}, "coverage": coverage, "facts": facts,
            "detail": {"schema": profile, "data": detail}}


def verify(world, body, proof):
    require(body == project(world, proof, body["observedAt"], body["ingestedAt"]), "evidence mismatch")
    return body
