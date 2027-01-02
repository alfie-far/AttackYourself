"""One private, append-only store per approved trial. No network clients here."""
import fcntl
import os
import sqlite3
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path

from perceive.observations import (HEALTH, HISTORY, NATIVE, TRAIL, World, digest, encode,
                                    instant, require, token, unique_json, utc, verify)
from .scope import clock, private

RULE = "publisher-comparison@1"
WRITES, TRUST = "writes", "trust"
PREMISES = {
    WRITES: ("function.member", "function.binding", "function.destination", "role.member",
             "role.identity", "policy.member", "role.permissions"),
    TRUST: ("role.member", "role.identity", "role.trust"),
}
QUESTIONS = {
    WRITES: "Do the binding, destination and identity-policy PutObject grants match approval?",
    TRUST: "Which trust document was observed on the approved role?",
}
LIMITS = {
    WRITES: "Positive identity grants only. No effective access, resource policies, boundaries, SCPs, "
            "session restrictions or actual writes assessed. Non-atomic point reads cannot prove an interval.",
    TRUST: "Digest comparison only. No determination of who can assume the role or continuity between reads.",
}

SCHEMA = """
CREATE TABLE trial(approval TEXT, pin TEXT, mode TEXT, freshness INTEGER, created TEXT);
CREATE TABLE receipt(id TEXT PRIMARY KEY, kind TEXT, pin TEXT, occurred TEXT, observed TEXT,
                     ingested TEXT, received TEXT, body TEXT);
CREATE TABLE rejection(id INTEGER PRIMARY KEY, received TEXT, input_hash TEXT, reason TEXT);
CREATE TABLE assessment(question TEXT, revision INTEGER, predecessor INTEGER, as_of TEXT, decided TEXT,
                        conclusion TEXT, limitations TEXT, evidence TEXT REFERENCES receipt, approval TEXT,
                        PRIMARY KEY(question,revision));
CREATE VIEW current AS SELECT * FROM assessment a WHERE revision=(
    SELECT max(revision) FROM assessment WHERE question=a.question);
CREATE TABLE dependency(world TEXT, entity TEXT, fact TEXT, question TEXT, revision INTEGER,
                        value TEXT, evidence TEXT REFERENCES receipt,
                        PRIMARY KEY(question,revision,fact),
                        FOREIGN KEY(question,revision) REFERENCES assessment);
CREATE INDEX affected ON dependency(world,entity,fact,question,revision);
CREATE TABLE decision(id INTEGER PRIMARY KEY, input TEXT REFERENCES receipt, rule TEXT, question TEXT,
                      revision INTEGER, outcome TEXT, reason TEXT, matched TEXT, decided TEXT,
                      UNIQUE(input,rule,question));
CREATE INDEX related ON decision(question,revision,outcome);
CREATE TABLE resolution(decision INTEGER PRIMARY KEY REFERENCES decision, question TEXT, revision INTEGER,
                        basis TEXT REFERENCES receipt, decided TEXT,
                        FOREIGN KEY(question,revision) REFERENCES assessment);
CREATE VIEW outstanding AS SELECT d.* FROM decision d LEFT JOIN resolution r ON r.decision=d.id
    WHERE r.decision IS NULL AND d.outcome IN ('gap','review','baseline');
CREATE VIEW drafts AS SELECT question,revision,min(id) AS first_decision,count(*) AS inputs,
    0 AS max_calls FROM outstanding WHERE outcome IN ('baseline','review') GROUP BY question,revision;
CREATE TABLE case_log(case_id TEXT, stage TEXT, at TEXT, detail TEXT, PRIMARY KEY(case_id,stage));
CREATE TABLE activity(id INTEGER PRIMARY KEY, kind TEXT, at TEXT, detail TEXT);
"""


def _premise(fact, value):
    if fact == "role.permissions" and value is not None:
        return {k: v for k, v in value.items() if k != "pages"}
    return value


class Store:
    def __init__(self, path, approval, *, mode="shadow", freshness=900, now=clock):
        require(mode in ("shadow", "simulated", "trial") and type(freshness) is int and freshness > 0)
        path = Path(path)
        private(path.parent, directory=True)
        self.a, self.now, self.mode, self.freshness = approval, now, mode, freshness
        self.world = World(approval.account, approval.region, approval.observed_stack)
        self.lock = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            private(path)
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            empty = os.fstat(self.lock).st_size == 0
            self.db = sqlite3.connect(path)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA foreign_keys=ON")
            if empty:
                with self.db:
                    self.db.executescript(SCHEMA)
                    self.db.execute("INSERT INTO trial VALUES(?,?,?,?,?)",
                                    (encode(asdict(approval)), approval.pin, mode, freshness, utc(now())))
            trial = self.db.execute("SELECT * FROM trial").fetchone()
            require(trial and trial["pin"] == approval.pin and trial["approval"] == encode(asdict(approval))
                    and trial["mode"] == mode and trial["freshness"] == freshness, "trial configuration mismatch")
        except Exception:
            self.close()
            raise

    def close(self):
        if hasattr(self, "db"):
            self.db.close()
        if self.lock is not None:
            os.close(self.lock)
            self.lock = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def activity(self, kind, **detail):
        with self.db:
            self.db.execute("INSERT INTO activity(kind,at,detail) VALUES(?,?,?)",
                            (kind, utc(self.now()), encode(detail)))

    def latest(self, question):
        return self.db.execute("SELECT * FROM current WHERE question=?", (question,)).fetchone()

    def open(self, question):
        return [r[0] for r in self.db.execute(
            "SELECT id FROM outstanding WHERE question=? ORDER BY id", (question,))]

    def entity(self, kind):
        return {"function": self.a.function_arn, "role": self.a.role_arn,
                "policy": self.a.publisher_stack + "#" + self.a.policy_logical}[kind]

    def reverse(self, entity, fact=None):
        rows = self.db.execute("""SELECT d.* FROM dependency d JOIN current USING(question,revision)
            WHERE world=? AND entity=? AND (? IS NULL OR fact=?) ORDER BY question,fact""",
                               (self.a.world, entity, fact, fact))
        return [dict(row) for row in rows]

    def healthy(self):
        if [r["name"] for r in self.db.execute("PRAGMA index_info(affected)")][:3] != ["world", "entity", "fact"]:
            return False
        for row in self.db.execute("SELECT * FROM current"):
            facts = self.point(row["evidence"])["facts"]
            actual = {r["fact"]: (r["world"], r["entity"], r["value"], r["evidence"]) for r in self.db.execute(
                "SELECT * FROM dependency WHERE question=? AND revision=?", (row["question"], row["revision"]))}
            expected = {f: (self.a.world, self.entity(f.split(".")[0]), encode(facts[f]), row["evidence"])
                        for f in PREMISES[row["question"]]}
            if actual != expected:
                return False
        return True

    def _reject(self, value, reason):
        with self.db:
            self.db.execute("INSERT INTO rejection(received,input_hash,reason) VALUES(?,?,?)",
                            (utc(self.now()), digest(str(value)), reason))
        raise ValueError(reason)

    def _insert(self, identity, kind, occurred, observed, ingested, body):
        previous = self.db.execute("SELECT * FROM receipt WHERE id=?", (identity,)).fetchone()
        if previous:
            if previous["kind"] != kind or previous["pin"] != digest(body):
                self._reject(identity, "conflicting receipt")
            return False
        self.db.execute("INSERT INTO receipt VALUES(?,?,?,?,?,?,?,?)",
                        (identity, kind, digest(body), occurred, observed, ingested, utc(self.now()), encode(body)))
        return True

    def point(self, identity=None):
        row = self.db.execute("""SELECT body FROM receipt WHERE kind='point' AND (? IS NULL OR id=?)
            ORDER BY observed DESC,rowid DESC LIMIT 1""", (identity, identity)).fetchone()
        return unique_json(row[0]) if row else None

    def fresh(self, point, at=None):
        return point and timedelta(0) <= (at or self.now()) - instant(point["started"]) <= timedelta(seconds=self.freshness)

    def _decide(self, identity, question, outcome, reason, matched=()):
        head = self.latest(question)
        self.db.execute("""INSERT INTO decision(input,rule,question,revision,outcome,reason,matched,decided)
                         VALUES(?,?,?,?,?,?,?,?)""", (identity, RULE, question, head["revision"] if head else None,
                                                     outcome, reason, encode(sorted(matched)), utc(self.now())))

    def observe(self, point):
        if point["world"] != self.a.world or point["approval"] != self.a.pin:
            self._reject(point["id"], "outside approval")
        require(instant(point["started"]) <= instant(point["as_of"]) <= self.now(), "invalid capture time")
        identity = token(point["id"])
        previous = self.point()
        if previous and instant(point["as_of"]) == instant(previous["as_of"]):
            changed = {f for fields in PREMISES.values() for f in fields
                       if _premise(f, point["facts"].get(f)) != _premise(f, previous["facts"].get(f))
                       or point["gaps"].get(f) != previous["gaps"].get(f)}
            if changed:
                # Preserve both accounts of the conflict without making the
                # rejected capture a candidate for baseline or resolution.
                conflict = "conflict-" + digest(point)
                with self.db:
                    if self._insert(conflict, "conflict", None, point["as_of"], point["as_of"], point):
                        for question, fields in PREMISES.items():
                            if changed.intersection(fields):
                                self._decide(conflict, question, "gap", "contradictory simultaneous reads",
                                             changed.intersection(fields))
                self._reject(identity, "conflicting point at same time")
        with self.db:
            if not self._insert(identity, "point", None, point["as_of"], point["as_of"], point):
                return False
            facts = point["facts"]
            # Compare against dependencies of the current revision, never the last arrival.
            for question, required in PREMISES.items():
                head = self.latest(question)
                if not head:
                    continue
                if previous and instant(point["as_of"]) <= instant(previous["as_of"]):
                    self._decide(identity, question, "historical-gap", "late point cannot replace newer evidence")
                    continue
                if not self.healthy():
                    self._decide(identity, question, "gap", "incomplete dependency index")
                    continue
                missing = {f for f in required if f not in facts or f in point["gaps"]}
                changed = set()
                for fact in set(required) - missing:
                    for edge in self.reverse(self.entity(fact.split(".")[0]), fact):
                        if (edge["question"] == question
                                and _premise(fact, unique_json(edge["value"])) != _premise(fact, facts[fact])):
                            changed.add(fact)
                if not self.fresh(point):
                    self._decide(identity, question, "gap", "stale capture", required)
                elif changed:
                    self._decide(identity, question, "review", "changed premise" +
                                 (" and missing evidence" if missing else ""), changed | missing)
                elif missing:
                    self._decide(identity, question, "gap", "missing or unsupported comparison", missing)
                else:
                    prior = self.point(head["evidence"])["facts"]
                    descriptions = [f for f in facts if f.endswith(".description") and facts[f] != prior.get(f)]
                    self._decide(identity, question, "retain", "complete comparison, premises unchanged" +
                                 ("; description differs" if descriptions else ""), descriptions)
        return True

    def _belongs(self, point, fields):
        a = self.a
        return all(point["facts"].get(k + ".member") == digest(physical)
                   for _, physical, k in a.members.values() if k in fields)

    def _bound(self, point, at=None):
        return (self.fresh(point, at) and self._belongs(point, {"function", "role", "policy"})
                and point["facts"].get("function.binding") == self.a.role_arn
                and point["facts"].get("role.identity") == [self.a.role_arn, self.a.role_id])

    def _publish(self, question, point, ids):
        require(self.healthy() and self.fresh(point) and self.point()["id"] == point["id"], "stale or missing evidence")
        facts, needed = point["facts"], PREMISES[question]
        require(all(k in facts and k not in point["gaps"] for k in needed), "incomplete evidence")
        require(self._belongs(point, {k.split(".")[0] for k in needed})
                and facts["role.identity"] == [self.a.role_arn, self.a.role_id], "identity mismatch")
        prior = self.latest(question)
        old = prior["revision"] if prior else None
        rev = (old or 0) + 1
        decided = utc(self.now())
        if question == TRUST:
            conclusion = {"trustDigest": facts["role.trust"]}
        else:
            conclusion = {"bindingApproved": facts["function.binding"] == self.a.role_arn,
                          "destinationApproved": facts["function.destination"] == self.a.destination,
                          "putObjectGrants": facts["role.permissions"]["shape"]}
        self.db.execute("INSERT INTO assessment VALUES(?,?,?,?,?,?,?,?,?)",
                        (question, rev, old, point["as_of"], decided, encode(conclusion), LIMITS[question],
                         point["id"], self.a.pin))
        for fact in needed:
            self.db.execute("INSERT INTO dependency VALUES(?,?,?,?,?,?,?)",
                            (self.a.world, self.entity(fact.split(".")[0]), fact, question, rev,
                             encode(facts[fact]), point["id"]))
        for decision in ids:
            self.db.execute("INSERT INTO resolution VALUES(?,?,?,?,?)",
                            (decision, question, rev, point["id"], decided))
        return rev

    def establish(self, identity):
        with self.db:
            point = self.point(identity)
            require(point and self._bound(point), "baseline requires verified binding")
            for question in PREMISES:
                require(not self.latest(question), "baseline already established")
                ids = self.open(question)
                if ids:
                    self._check_resolution(question, ids, point)
                self._publish(question, point, ids)

    def _check_resolution(self, question, ids, point):
        require(point and ids and sorted(ids) == self.open(question), "exact open decision set required")
        for row in self.db.execute("""SELECT d.*,r.occurred FROM outstanding d JOIN receipt r ON r.id=d.input
                                      WHERE d.question=?""", (question,)):
            if row["input"] != point["id"]:
                require(instant(point["started"]) > max(instant(row["decided"]),
                        instant(row["occurred"] or row["decided"])), "read predates unresolved work")

    def resolve(self, question, ids, identity):
        with self.db:
            point = self.point(identity)
            require(self.latest(question), "establish baseline first")
            self._check_resolution(question, ids, point)
            return self._publish(question, point, ids)

    def consume(self, item):
        """Accept plain journal Items. Verify the full projected observation before routing."""
        try:
            proof = unique_json(item["evidence"])
            body = verify(self.world, unique_json(item["body"]), proof)
            require(body["id"] == item["id"])
            require(instant(body["observedAt"]) <= instant(body["ingestedAt"]) <= self.now())
            if body["occurredAt"]:
                require(instant(body["occurredAt"]) <= self.now())
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            self._reject(item.get("id"), "journal scope, time or evidence mismatch")
        with self.db:
            if not self._insert(body["id"], "journal", body["occurredAt"], body["observedAt"],
                                body["ingestedAt"], dict(body=body, evidence=proof)):
                return False
            self._route(body, proof)
        return True

    def _route(self, body, proof):
        identity = body["id"]
        profile, fields = proof["profile"], proof["fields"]
        if profile == HEALTH and body["coverage"]["status"] != "complete":
            return self._decide(identity, "coverage", "historical-gap", "source coverage incomplete")
        if profile == TRAIL and fields["eventSource"] == "lambda.amazonaws.com" and fields["targetName"] in (
                self.a.function_name, self.a.function_arn):
            kind, verified = "function", False
        elif profile in (NATIVE, HISTORY) and proof["key"][0] == self.a.publisher_stack:
            member = self.a.members.get(fields["LogicalResourceId"])
            if not member:
                return self._decide(identity, "unmatched", "ignore", "unrelated publisher resource")
            resource, physical, kind = member
            verified = resource == fields["ResourceType"] and digest(physical) == fields["physicalHash"]
        else:
            return self._decide(identity, "unmatched", "ignore", "no scoped publisher trigger")

        point = self.point()
        healthy = self.healthy()
        if not self.latest(WRITES):
            if not healthy or not verified or not self._bound(point):
                return self._decide(identity, WRITES, "gap", "unverified binding or missing index")
            if fields["ResourceStatus"] not in ("UPDATE_COMPLETE", "CREATE_COMPLETE"):
                return self._decide(identity, "unmatched", "ignore", "ineligible discovery status")
            return self._decide(identity, WRITES, "baseline", "verified standing-question trigger")
        if not healthy:
            for q in PREMISES:
                self._decide(identity, q, "gap", "incomplete dependency index")
            return
        affected = self.reverse(self.entity(kind))
        for question in sorted({row["question"] for row in affected}):
            facts = [row["fact"] for row in affected if row["question"] == question]
            if point and body["occurredAt"] and instant(body["occurredAt"]) <= instant(point["started"]):
                self._decide(identity, question, "historical-gap", "late signal, no interval comparison", facts)
            else:
                reason = "status lacks changed fields" if verified else "unverified resource identity"
                self._decide(identity, question, "gap", reason, facts)

    def reliance(self, question):
        if not self.latest(question):
            return "unassessed"
        if not self.healthy():
            return "missing-index"
        if not self.fresh(self.point()):
            return "stale"
        reasons = {r[0] for r in self.db.execute("SELECT outcome FROM outstanding WHERE question=?", (question,))}
        return "review" if "review" in reasons else "suspended" if reasons else "supported"

    def report(self):
        result = {"world": self.a.world, "scope": self.a.pin, "mode": self.mode, "at": utc(self.now()),
                  "questions": QUESTIONS, "reliance": {q: self.reliance(q) for q in PREMISES}}
        for table in ("trial", "assessment", "dependency", "decision", "resolution", "receipt", "rejection",
                      "current", "outstanding", "drafts", "case_log", "activity"):
            rows = []
            for row in self.db.execute("SELECT * FROM " + table):
                record = dict(row)
                for k in ("body", "detail", "conclusion", "value", "matched"):
                    if k in record:
                        record[k] = unique_json(record[k])
                if table == "trial":
                    record["approval"] = unique_json(record["approval"])
                rows.append(record)
            result[table] = rows
        return result
