"""Inspect the last versioned lab checkpoint offline. Never infer a successful live trial from a timer."""
import argparse
from datetime import timedelta
from pathlib import Path

from correlate.scope import Approval, clock
from correlate.store import Store
from perceive.observations import digest, encode, instant, require, utc


def response(history):
    """Render the most recent write assessment independently of the investigator."""
    revisions = {r["revision"]: r for r in history["assessment"] if r["question"] == "writes"}
    if not revisions:
        return {"action": "Acquire complete baseline evidence before relying on this question."}
    head = revisions[max(revisions)]
    previous = revisions.get(head["predecessor"])
    facts = head["conclusion"]
    decisions = {r["id"]: r for r in history["decision"]}
    receipts = {r["id"]: r for r in history["receipt"]}
    basis = receipts[head["evidence"]]
    require(basis["body"]["approval"] == head["approval"] == history["scope"])
    evidence = []
    for resolution in history["resolution"]:
        if resolution["question"] == "writes" and resolution["revision"] == head["revision"]:
            item = decisions[resolution["decision"]]
            require(resolution["basis"] == head["evidence"] and item["revision"] == head["predecessor"])
            evidence.append(dict(receipt=item["input"], pin=receipts[item["input"]]["pin"],
                                 reason=item["reason"], affected=item["matched"]))
    next_read = next((d for d in sorted(decisions.values(), key=lambda d: d["id"])
                      if d["question"] == "writes" and d["revision"] == head["revision"]), None)
    actions = []
    if history["reliance"]["writes"] != "supported":
        actions.append("Obtain a fresh complete read before relying on this recorded conclusion.")
    if not facts["bindingApproved"] or not facts["destinationApproved"]:
        actions.append("Verify the binding and destination with the workload owner against the pinned approval.")
    if facts["putObjectGrants"] == "outside-approval":
        actions.append("Review the additional grant with the owner. Remove it through change control if unapproved.")
    if facts["putObjectGrants"] == "absent":
        actions.append("Verify delivery and review the missing grant before the next inventory publication.")
    return dict(question=history["questions"]["writes"], revision=head["revision"], asOf=head["as_of"],
                prior=previous["conclusion"] if previous else None, current=facts,
                reliance=history["reliance"]["writes"], scope=head["approval"], evidence=basis["pin"],
                resolvedByComparison=evidence, nextDecision=next_read, limits=head["limitations"],
                actions=actions or ["Continue scheduled comparison."])


def inspect(history, start, now):
    require(history["mode"] == "trial")
    records = history["activity"]
    summaries = [r["detail"] for r in records if r["kind"] == "summary" and r["detail"]["slot"] >= 0]
    by_slot = {s["slot"]: s for s in summaries}
    require(len(by_slot) == len(summaries) and set(by_slot) <= set(range(288)), "duplicate or invalid slot")
    require(all(s["approval"] == history["scope"] for s in summaries))
    expected = {i for i in range(288) if start + timedelta(seconds=300*(i+1)) <= now}
    wrong_time = [i for i, s in by_slot.items()
                  if not 0 <= (instant(s["at"]) - start).total_seconds() - 300*i < 300]
    reservations = [s for s in history["case_log"] if s["stage"] == "reserved"]
    results = [s for s in history["case_log"] if s["stage"] == "result"]
    dispatches = [s for s in history["case_log"] if s["stage"] == "dispatch"]
    require(len(results) <= len(dispatches) <= len(reservations) <= 1, "unreconciled attempts")
    require(len({s["case_id"] for s in history["case_log"]}) <= 1)
    require(all(digest(r["body"]) == r["pin"] for r in history["receipt"]), "receipt mismatch")
    case = results[0]["detail"] if results else None
    require(not case or case["status"] in {"checked", "inconclusive"})
    closure = next((r["detail"]["status"] for r in history["case_log"] if r["stage"] == "closed"), None)
    revisions = [r for r in history["assessment"] if r["question"] == "writes"]
    held = {r["detail"]["receipt"] for r in records if r["kind"] == "held"}
    recovered = {r["detail"]["receipt"] for r in records if r["kind"] == "late-recovery"}
    return dict(start=utc(start), end=utc(start+timedelta(days=1)), inspected=utc(now),
                elapsed24h=now >= start+timedelta(days=1), completed=len(summaries),
                missing=sorted(expected - set(by_slot)), outsideWindow=wrong_time,
                inventoryVersions=len({s["manifest"] for s in summaries if s["manifest"]}),
                missingInventory=sorted(i for i in expected if i % 12 == 0 and not by_slot.get(i, {}).get("manifest")),
                journalGaps=[i for i,s in by_slot.items() if s["journalGap"]],
                partialReads=[r["detail"]["scheduled"] for r in records
                              if r["kind"] == "slot" and r["detail"]["gaps"]],
                recoveredReceipts=len(held & recovered), pendingReceipts=len(held - recovered),
                duplicates=sum(r["kind"] == "duplicate-rejected" for r in records),
                injectedAckTimeouts=sum(r["kind"] == "injected-ack-timeout" for r in records),
                maxDurationMs=max((s["latencyMs"] for s in summaries), default=None),
                revisions=[(r["revision"],r["conclusion"]["putObjectGrants"]) for r in revisions],
                followUp=[i for i,s in by_slot.items() if (s["compared"] or {}).get("revision") == 2][:1],
                outstanding=[r["id"] for r in history["outstanding"]], dispatches=len(dispatches),
                results=len(results), checked=int(bool(case and case["status"] == "checked")),
                inconclusive=int(bool(case and case["status"] == "inconclusive")), closure=closure, case=case,
                response=response(history), actualSpendAUD=None, requiresIndependentReview=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approval", type=Path)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("start")
    parser.add_argument("pin")
    args = parser.parse_args()
    a = Approval.load(args.approval)
    require(a.pin == args.pin and args.checkpoint.is_file() and args.checkpoint.stat().st_size > 0)
    with Store(args.checkpoint, a, mode="trial") as ledger:
        require(ledger.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and ledger.healthy())
        print(encode(inspect(ledger.report(), instant(args.start), clock())))
