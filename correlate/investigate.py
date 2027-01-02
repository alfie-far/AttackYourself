"""Optional single-case controller. An admission never changes an assessment."""
import re
from datetime import timedelta
from uuid import uuid4

from perceive.observations import NATIVE, digest, encode, instant, require, token, unique_json, utc
from .store import WRITES

MODEL = "amazon.nova-lite-v1:0"
POLICY = "publisher-operation@1"
NOTE_KEY = "publisher-control/change-note.json"
NOTE = ("A second object was proposed only for a temporary cutover. "
        "Publishing should continue to the original object.")
FAILURES = {"provider-error", "incomplete", "invalid-json", "schema", "citation", "reason", "deadline"}
REASONS = {"review_scope_expansion": "extra_grant", "verify_rollback": "temporary_intent",
           "undetermined": "intent_unclear"}


def request(case_id):
    require(re.fullmatch("[a-f0-9]{64}", case_id))
    return {"operation": "investigatePublisher", "caseId": case_id}


def _append(db, case, stage, **record):
    with db.db:
        db.db.execute("INSERT INTO case_log VALUES (?,?,?,?)", (case, stage, utc(db.now()), encode(record)))


def _load(db, case, stage):
    row = db.db.execute("SELECT detail FROM case_log WHERE case_id=? AND stage=?", (case, stage)).fetchone()
    return unique_json(row[0]) if row else None


def _lab_change(a, baseline, current):
    # The trial concerns exactly one named inline policy. Do not pool unrelated
    # policy grants into an apparent change in the CloudFormation resource.
    key = "inline/InventoryObject"
    old, new = baseline["policies"], current.get("policies", {})
    for policies in (old, new):
        if {k for k in policies if k.startswith("inline/")} != {key}:
            return False
    if old.keys() != new.keys() or any(old[k] != new[k] or old[k]["grants"] for k in old if k != key):
        return False
    before, after = old[key]["grants"], new[key]["grants"]
    extra = "arn:aws:s3:::" + a.destination["DESCRIPTOR_BUCKET"] + "/control/unused.json"
    return (len(before) == 1 and before[0]["resource"] == digest(a.object_arn) and before[0] in after
            and all(g["action"].lower() == "s3:putobject" for g in after)
            and sorted(g["resource"] for g in after) == sorted([digest(a.object_arn), digest(extra)]))


def _candidate(db, at=None):
    at = at or db.now()
    head = db.latest(WRITES)
    if not head or not db.open(WRITES) or not db.healthy():
        return None
    point = db.point()
    if not db._bound(point, at):
        return None
    # Delivery order matters even for a delayed or unverified identity signal.
    if db.db.execute("""SELECT 1 FROM receipt r JOIN decision d ON d.input=r.id
                         WHERE d.question=? AND r.rowid > (SELECT rowid FROM receipt WHERE id=?) LIMIT 1""",
                     (WRITES, point["id"])).fetchone():
        return None
    before = unique_json(head["conclusion"])
    grants = point["facts"].get("role.permissions", {})
    baseline = db.point(head["evidence"])
    if (before["putObjectGrants"] != "only-approved" or not before["bindingApproved"]
            or not before["destinationApproved"] or point["facts"].get("function.destination") != db.a.destination
            or grants.get("shape") != "outside-approval"
            or not _lab_change(db.a, baseline["facts"]["role.permissions"], grants)):
        return None
    for row in db.db.execute("""SELECT d.id,d.outcome,d.reason,r.body,r.pin FROM decision d
             JOIN receipt r ON r.id=d.input WHERE d.question=? AND d.revision=?
             AND r.kind='journal' ORDER BY r.occurred DESC""", (WRITES, head["revision"])):
        evidence = unique_json(row["body"])
        proof, body = evidence["evidence"], evidence["body"]
        fields = proof["fields"]
        if (proof["profile"] == NATIVE and proof["key"][0] == db.a.publisher_stack
                and fields["ResourceType"] == "AWS::IAM::Policy"
                and fields["LogicalResourceId"] == db.a.policy_logical
                and fields["physicalHash"] == digest(db.a.policy_physical)
                and fields["ResourceStatus"] == "UPDATE_COMPLETE"
                and instant(head["as_of"]) < instant(fields["at"]) <= instant(point["as_of"])
                and at - instant(fields["at"]) <= timedelta(seconds=db.freshness)):
            basis = dict(journal=row["pin"], baseline=digest(baseline), point=digest(point))
            return dict(decision=row["id"], signal=body["id"], signalPin=digest(basis), basis=basis,
                        at=fields["at"], revision=head["revision"], evidence=point["id"],
                        after="additional-lab-object", ids=db.open(WRITES))
    return None


def _operation(a, cfn, at):
    """One bounded source, one publisher stack, one uniquely matching status.

    Pin the relevant operation rows for a later independent check. Native
    notification IDs are not CloudFormation history event IDs.
    """
    options = {"StackName": a.publisher_stack}
    seen, events = set(), {}
    start = instant(at) - timedelta(seconds=30)
    for _ in range(6):
        page = cfn.describe_stack_events(**options)
        require(isinstance(page["StackEvents"], list))
        for event in page["StackEvents"]:
            require(event["StackId"] == a.publisher_stack)
            identity = token(event["EventId"])
            require(identity not in events)
            events[identity] = event
        if not page.get("NextToken") or any(e["Timestamp"] < start for e in events.values()):
            break
        marker = token(page["NextToken"])
        require(marker not in seen)
        seen.add(marker)
        options["NextToken"] = marker
    else:
        raise ValueError("truncated operation search")
    candidates = [e for e in events.values() if e["ResourceType"] == "AWS::IAM::Policy"
                  and e["LogicalResourceId"] == a.policy_logical and e.get("PhysicalResourceId") == a.policy_physical
                  and e["ResourceStatus"] == "UPDATE_COMPLETE"
                  and abs(e["Timestamp"] - instant(at)) <= timedelta(seconds=30)]
    require(len(candidates) == 1, "missing or ambiguous source")
    match = candidates[0]
    key = "OperationId" if match.get("OperationId") else "ClientRequestToken"
    operation = token(match[key])
    parent = []
    for row in events.values():
        if (row.get(key) == operation and row["ResourceType"] == "AWS::CloudFormation::Stack"
                and row["LogicalResourceId"] == a.publisher_stack.split("/")[-2]
                and row.get("PhysicalResourceId") == a.publisher_stack
                and row["Timestamp"] >= match["Timestamp"]):
            parent.append(dict(id=digest(row["EventId"]), status=row["ResourceStatus"], at=utc(row["Timestamp"])))
    return dict(stack=digest(a.publisher_stack), operation=digest([key, operation]), event=digest(match["EventId"]),
                at=utc(match["Timestamp"]), parents=parent)


def _create(s3, bucket, owner, key, record):
    result = s3.put_object(Bucket=bucket, ExpectedBucketOwner=owner, Key=key, IfNoneMatch="*",
                           Body=encode(record).encode(), ContentType="application/json")
    require(token(result["VersionId"]) != "null", "versioned case storage required")
    return result["VersionId"]


def _read(s3, bucket, owner, key, version=None):
    args = dict(Bucket=bucket, ExpectedBucketOwner=owner, Key=key)
    if version:
        args["VersionId"] = version
    result = s3.get_object(**args)
    stream = result["Body"]
    try:
        require(token(result["VersionId"]) != "null" and (not version or result["VersionId"] == version))
        data = stream.read(65537)
        require(0 < len(data) <= 65536 and len(data) == result["ContentLength"])
        return unique_json(data), result["VersionId"]
    finally:
        stream.close()


def run(db, clients, s3, runtime, *, bucket, runtime_arn, model_id, budget, deadline, note_version=None):
    """Explicit opt-in only. One attempt across the entire trial, including uncertain calls."""
    now = db.now()
    a = db.a
    if (db.mode == "shadow" or type(budget) is not int or budget != 1 or model_id != MODEL or not bucket
            or bucket == a.destination["DESCRIPTOR_BUCKET"]
            or not re.fullmatch(fr"arn:aws:bedrock-agentcore:{a.region}:{a.account}:runtime/[A-Za-z0-9_-]+",
                                runtime_arn)
            or not timedelta(0) < deadline - now <= timedelta(minutes=15)):
        db.activity("admission-refused", reason="scope, deadline or budget")
        return {"status": "refused"}
    reserved = db.db.execute("SELECT case_id FROM case_log WHERE stage='reserved'").fetchone()
    if reserved:
        return {"status": "already-reserved", "caseId": reserved[0]}
    candidate = _candidate(db)
    if candidate is None:
        return {"status": "no-open-question"}
    try:
        require(clients.sts.get_caller_identity()["Account"] == a.account)
        require(token(note_version) != "null")
        note, _ = _read(s3, bucket, a.account, NOTE_KEY, note_version)
        require(note == dict(version=1, scope=a.pin, kind="temporary-cutover", text=NOTE)
                and type(note["version"]) is int)
        ancestry = _operation(a, clients.cloudformation, candidate["at"])
    except Exception as exc:
        db.activity("investigation-source-gap", reason=type(exc).__name__, decision=candidate["decision"])
        return {"status": "source-gap"}
    operation = digest(ancestry)
    case = digest([POLICY, a.pin, candidate["revision"], ancestry["operation"]])
    prefix = f"publisher/{case}/"
    evidence = dict(caseId=case, scope=a.pin, signalPin=candidate["signalPin"], operationPin=operation,
                    status="UPDATE_COMPLETE", resource="inline-policy", before="only-approved",
                    after=candidate["after"], destination="unchanged", notePin=digest(note))
    if candidate != _candidate(db) or db.now() >= deadline:
        return {"status": "expired"}
    _append(db, case, "reserved", policy=POLICY, scope=a.pin, candidate=candidate, operation=ancestry,
            evidence=evidence, bucket=bucket, runtime=runtime_arn, deadline=utc(deadline), maxCalls=1,
            note=note, noteVersion=note_version, admittedAt=utc(db.now()),
            question="Which review should take priority given the extra grant and proposed temporary use?",
            capability="DescribeStackEvents on the approved publisher stack only", stop="one proposal or gap")
    try:
        version = _create(s3, bucket, a.account, prefix + "evidence.json", evidence)
        mandate = dict(version=1, scope=a.pin, caseId=case, policy=POLICY, model=model_id, maxCalls=1, maxTokens=256,
                       issuedMs=int(db.now().timestamp() * 1000), deadlineMs=int(deadline.timestamp() * 1000),
                       evidencePin=digest(evidence), evidenceVersion=version, noteVersion=note_version)
        require(candidate == _candidate(db) and db.now() < deadline)
        mandate_version = _create(s3, bucket, a.account, prefix + "mandate.json", mandate)
        session = str(uuid4())
        _append(db, case, "dispatch", mandate=mandate, version=mandate_version, session=session)
        require(not _load(db, case, "closed") and candidate == _candidate(db) and db.now() < deadline)
        response = runtime.invoke_agent_runtime(agentRuntimeArn=runtime_arn, qualifier="DEFAULT",
            runtimeSessionId=session, contentType="application/json", accept="text/event-stream",
            payload=encode(request(case)).encode())
        stream = response["response"]
        try:
            # Transport is a wake-up only. Verify the durable, pinned result independently.
            require(response["statusCode"] == 200 and len(stream.read(65537)) <= 65536)
        finally:
            stream.close()
        _append(db, case, "acknowledged", requestId=response.get("ResponseMetadata", {}).get("RequestId"))
    except Exception as exc:
        _append(db, case, "uncertain", reason=type(exc).__name__)
    return recover(db, s3, bucket=bucket, case_id=case)


def close(db, s3, *, bucket, case_id, status):
    """Fence future dispatch before local closure. Never cancel a claim already in flight."""
    request(case_id)
    reserved = _load(db, case_id, "reserved")
    require(reserved and reserved["scope"] == db.a.pin and bucket == reserved["bucket"])
    require(status in ("resolved", "superseded", "cancelled", "expired"))
    marker = dict(caseId=case_id, scope=db.a.pin, status=status)
    previous = _load(db, case_id, "closed")
    if previous:
        require(previous["status"] == status, "conflicting closure")
        return previous
    key = f"publisher/{case_id}/closed.json"
    try:
        version = _create(s3, bucket, db.a.account, key, marker)
    except Exception:
        # The stream may have lost the confirmation of a successful conditional write.
        existing, version = _read(s3, bucket, db.a.account, key)
        require(existing == marker, "conflicting closure")
    receipt = dict(marker, version=version)
    _append(db, case_id, "closed", **receipt)
    return receipt


def recover(db, s3, *, bucket, case_id):
    """Read only. A missing reply can never authorise another invocation."""
    request(case_id)
    reserved = _load(db, case_id, "reserved")
    dispatch = _load(db, case_id, "dispatch")
    require(reserved and reserved["scope"] == db.a.pin and bucket == reserved["bucket"])
    previous = _load(db, case_id, "result")
    if previous:
        return previous
    ambiguous = {"status": "ambiguous", "caseId": case_id}
    if not dispatch:
        return ambiguous
    prefix = f"publisher/{case_id}/"
    try:
        outcome, outcome_version = _read(s3, bucket, db.a.account, prefix + "outcome.json")
        attempt, _ = _read(s3, bucket, db.a.account, prefix + "attempt.json", token(outcome["attemptVersion"]))
        mandate = dispatch["mandate"]
        fields = {"caseId", "scope", "evidencePin", "mandateVersion", "started", "ended",
                  "status", "proposal", "attemptVersion", "usage"}
        if "failure" in outcome:
            require(outcome["status"] == "inconclusive" and outcome["failure"] in FAILURES)
            fields.add("failure")
        require(set(outcome) == fields)
        expected = dict(caseId=case_id, scope=db.a.pin, evidencePin=mandate["evidencePin"],
                        mandateVersion=dispatch["version"], started=outcome["started"])
        require(attempt == expected and all(outcome[k] == v for k, v in expected.items()))
        require(type(outcome["started"]) is int and type(outcome["ended"]) is int
                and mandate["issuedMs"] <= outcome["started"] < mandate["deadlineMs"]
                and outcome["started"] <= outcome["ended"] <= int(db.now().timestamp() * 1000))
        usage = outcome["usage"]
        require(usage is None or (set(usage) == {"inputTokens", "outputTokens"}
                                  and all(type(n) is int and n >= 0 for n in usage.values())))
        if outcome["status"] == "inconclusive":
            require(outcome["proposal"] is None)
            result = dict(caseId=case_id, status="inconclusive", usage=usage, outcomeVersion=outcome_version,
                          failure=outcome.get("failure", "unspecified"), stop="runtime returned no valid proposal")
            _append(db, case_id, "result", **result)
            return result
        require(outcome["status"] == "proposed" and outcome["ended"] < mandate["deadlineMs"])
        proposal = outcome["proposal"]
        candidate = reserved["candidate"]
        require(proposal == {"lead": proposal["lead"], "reason": REASONS[proposal["lead"]],
                             "citation": candidate["signalPin"], "noteCitation": digest(reserved["note"]),
                             "next": "check_operation_ancestry"})
        require(not _load(db, case_id, "closed"))
        # Freshness governed admission. Recovery verifies the provider's
        # original deadline and that the exact evidence and open set still hold.
        require(_candidate(db, instant(reserved["admittedAt"])) == candidate)
        ancestry = reserved["operation"]
        require(digest(ancestry) == reserved["evidence"]["operationPin"]
                and ancestry["stack"] == digest(db.a.publisher_stack))
        terminal = [p for p in ancestry["parents"] if p["status"] in (
            "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE", "UPDATE_ROLLBACK_FAILED")]
        finding = terminal[0]["status"] if len(terminal) == 1 else "unresolved"
        result = dict(caseId=case_id, status="checked", usage=usage, hypothesis=proposal, outcomeVersion=outcome_version,
                      operationOutcome=finding, citations=[candidate["signalPin"], digest(reserved["note"]), digest(ancestry)],
                      checkedFacts=["approved binding and destination", "one additional named lab object"],
                      limits="Untrusted triage. No determination of intent, interval history or effective access.",
                      stop="one authorised comparison" if finding != "unresolved" else "missing unique terminal status")
    except Exception as exc:
        db.activity("unvalidated-outcome", caseId=case_id, reason=type(exc).__name__)
        return ambiguous
    _append(db, case_id, "result", **result)
    return result
