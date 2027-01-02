"""A simulated day and a private, reconstructable report. Never a live attestation."""
import os
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path

from perceive.observations import encode, instant, require, utc
from .fixtures import Lab
from .investigate import recover, run
from .scope import Approval, private
from .store import Store, WRITES


def write_private(path, record):
    private(Path(path).parent, directory=True)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
        out.write(encode(record) + "\n")


def summary(report):
    events = report["activity"]
    slots = [e for e in events if e["kind"] == "slot"]
    missed = [e["detail"]["scheduled"] for e in events if e["kind"] in ("missed", "failed")]
    schedule = next((e["detail"] for e in events if e["kind"] == "schedule"), None)
    expected, pending = len(slots) + len(missed), 0
    if schedule:
        expected, start = schedule["slots"], instant(schedule["start"])
        require(type(expected) is int and 1 <= expected <= 288)
        period = timedelta(minutes=5)
        plan = [start + i * period for i in range(expected)]
        captures = {instant(e["detail"]["scheduled"]): e for e in slots}
        failures = {instant(t) for t in missed}
        slots = [captures[t] for t in plan if t in captures]
        missed = [utc(t) for t in plan if t not in captures
                  and (t in failures or t + period <= instant(report["at"]))]
        pending = expected - len(slots) - len(missed)
    gaps = [d["id"] for d in report["decision"] if d["outcome"] == "historical-gap"]
    stages = {s["stage"]: s for s in report["case_log"]}
    simulated = report["mode"] == "simulated"
    timings = [(instant(r["received"]) - instant(r["occurred"])).total_seconds()
               for r in report["receipt"] if r["occurred"]]
    latency = None
    if "dispatch" in stages and "result" in stages:
        latency = (instant(stages["result"]["at"]) - instant(stages["dispatch"]["at"])).total_seconds()
    return dict(mode=report["mode"], simulated=simulated, scheduled=expected, expected=expected, pending=pending,
                captures=len(slots), missed=missed, intervalGaps=gaps, currentReliance=report["reliance"],
                captureGaps=[s["detail"]["scheduled"] for s in slots if s["detail"]["gaps"]],
                stages=list(stages), recoveries=[e["detail"] for e in events if e["kind"] == "recovery"],
                maxDeliverySeconds=max(timings, default=None), dispatchToRecoverySeconds=latency,
                reservations=int("reserved" in stages), actualSpendUSD=0 if simulated else None,
                costBasis="offline mocks only" if simulated else "unknown pending billing evidence",
                modelCalls=0 if simulated else None, usage=stages.get("result", {}).get("detail", {}).get("usage"),
                operationalAcceptance=False,
                required=["isolated approved subject and spend", "actual continuous 24-hour traces",
                          "capture, Perceive receipt, decision, invocation and checked outcome",
                          "independent fresh retrieval, latency, recovery and spend reconciliation"])


def rehearse(directory):
    directory = Path(directory)
    directory.mkdir(mode=0o700, exist_ok=True)
    private(directory, directory=True)
    lab = Lab()
    write_private(directory / "approval.json", asdict(lab.a))
    approval = Approval.load(directory / "approval.json")
    path = directory / "trial.sqlite"
    require(not path.exists(), "new trial directory required")
    epoch = lab.now()
    original = lab.list_role_policies
    original_read = lab.get_object
    for i in range(288):
        lab.time = epoch + timedelta(minutes=i * 5)
        scheduled = utc(lab.now())
        # Reopen the durable store on every interval, including the silent ones.
        with Store(path, approval, mode="simulated", now=lab.now) as db:
            if i in (21, 22):
                db.activity("missed", scheduled=scheduled)
                continue
            if i == 23:
                db.activity("recovery", reason="two missed polls", action="resumed without backfilling history")
            if i == 30:
                lab.function["Description"] = "Description only"
            if i == 43:
                late = lab.event("delayed", member="function", when=lab.time - timedelta(minutes=18))
                db.consume(late)
            if i == 44:
                require(not db.consume(late))
                db.activity("duplicate", receipt=late["id"])
            if i == 60:
                lab.list_role_policies = lambda **_: {"PolicyNames": [], "IsTruncated": True}
            if i == 61:
                lab.list_role_policies = original
            if i == 120:
                event = lab.change()
                db.consume(event)
                require(not db.consume(event))
                db.activity("duplicate", receipt=event["id"])
            lab.advance(2)
            point = lab.point("sample-" + str(i))
            db.observe(point)
            db.activity("slot", scheduled=scheduled, capture=point["id"], gaps=sorted(point["gaps"]))
            if i == 0:
                db.establish(point["id"])
            if i == 61:
                db.resolve(WRITES, db.open(WRITES), point["id"])
                db.activity("recovery", reason="missing IAM page", action="fresh complete comparison")
            if i == 120:
                # The runtime persisted the result. The caller timed out and
                # its first attempt to recover the lost acknowledgement failed.
                lab.fault = "lost-reply"
                def delayed(**kwargs):
                    if kwargs["Key"].endswith("/outcome.json"):
                        raise TimeoutError()
                    return original_read(**kwargs)
                lab.get_object = delayed
                ambiguous = run(db, **lab.admission())
                require(ambiguous["status"] == "ambiguous")
                lab.get_object = original_read
            elif i == 122:
                lab.grant["Resource"] = lab.a.object_arn
            else:
                count = len(lab.invocations)
                run(db, **lab.admission())
                require(count == len(lab.invocations), "unexpected quiet-window invocation")
            if i == 124:
                db.resolve(WRITES, db.open(WRITES), point["id"])
        if i == 120:
            lab.advance(9)
            with Store(path, approval, mode="simulated", now=lab.now) as db:
                require(run(db, **lab.admission())["status"] == "already-reserved")
                result = recover(db, lab, bucket="example-journal", case_id=ambiguous["caseId"])
                require(result["status"] == "checked")
                db.activity("recovery", reason="timeout and lost reply", action="read pinned outcome after restart")
                db.resolve(WRITES, db.open(WRITES), point["id"])
    require(len(lab.invocations) == 1)
    with Store(path, approval, mode="simulated", now=lab.now) as db:
        db.activity("end", intervals=288, cadenceSeconds=300, simulatedInvocations=len(lab.invocations))
        return summary(db.report())
