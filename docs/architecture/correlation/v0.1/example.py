"""Executable Correlate v0.1 design. All AWS entities and comparisons are fixtures."""

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

WORLD = "lab@7"
ROLE = "identity.role:r1"
FUNCTION = "compute.function:report"
BUCKET = "storage.bucket:b1"
RULE = "review@1"
AS_OF = "2026-12-06T09:00:00Z"
WRITE = "report-write"
TRUST = "role-trust"

# This trusted catalogue supplies the verified bindings and standing questions
# for the exercise. A dependency consists of an entity, fact and evidence pin.
QUESTIONS = {
    WRITE: ("Can the reporting Lambda write to B while using R?",
            "No write access in the assessed configuration.",
            [(FUNCTION, "execution-role", "binding@1"),
             (ROLE, "permissions", "policy@7"),
             (BUCKET, "bucket-policy", "bucket-policy@4")]),
    TRUST: ("Which principals can assume R?",
            "Only the approved principal in the assessed configuration.",
            [(ROLE, "trust", "trust-policy@2")]),
}


@dataclass(frozen=True)
class Change:
    id: str
    world: str
    entity: str
    occurred: str | None
    pin: str
    # None denotes an unresolved comparison. A known set is exhaustive.
    changed: tuple[str, ...] | None
    coverage_gap: bool = False


def role_event():
    path = Path(__file__).resolve().parents[2] / "observation/v0.1/examples.json"
    row = next(r for r in json.loads(path.read_text()) if r["id"] == "obs-101")
    return Change(row["id"], row["worldRef"], row["subject"], row["occurredAt"],
                  row["source"]["reference"], None)


def comparison(name, *fields):
    return Change(name, WORLD, ROLE, "2026-12-06T09:20:00Z",
                  f"fixture:{name}@1", tuple(sorted(set(fields))))


def journal(path=":memory:"):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS assessment(
            world TEXT, question TEXT, revision TEXT, as_of TEXT, conclusion TEXT,
            PRIMARY KEY(world, question), UNIQUE(world, revision));
        CREATE TABLE IF NOT EXISTS dependency(
            world TEXT, revision TEXT, entity TEXT, fact TEXT, evidence TEXT,
            PRIMARY KEY(world, revision, entity, fact),
            FOREIGN KEY(world, revision) REFERENCES assessment(world, revision));
        CREATE INDEX IF NOT EXISTS affected ON dependency(world, entity, fact, revision);
        CREATE TABLE IF NOT EXISTS signal(
            world TEXT, id TEXT, payload TEXT, PRIMARY KEY(world, id));
        CREATE TABLE IF NOT EXISTS decision(
            world TEXT, input TEXT, rule TEXT, question TEXT, revision TEXT,
            outcome TEXT, reason TEXT, matched TEXT,
            PRIMARY KEY(world, input, rule, question),
            FOREIGN KEY(world, input) REFERENCES signal(world, id),
            FOREIGN KEY(world, revision) REFERENCES assessment(world, revision));
        CREATE VIEW IF NOT EXISTS reliance AS
            SELECT a.world, a.question, a.revision,
                CASE WHEN max(d.outcome='review') THEN 'due for review'
                     WHEN max(d.outcome='gap') THEN 'evidence needed'
                     ELSE 'unchanged' END AS status
            FROM assessment a LEFT JOIN decision d USING(world, revision)
            GROUP BY a.world, a.question, a.revision;
        CREATE TABLE IF NOT EXISTS mandate(
            world TEXT, question TEXT, basis TEXT, first_input TEXT, rule TEXT,
            objective TEXT, scope TEXT, stop TEXT, max_calls INTEGER CHECK(max_calls=0),
            PRIMARY KEY(world, question, basis),
            FOREIGN KEY(world, first_input, rule, question)
              REFERENCES decision(world, input, rule, question));
    """)
    return db


def seed(db, *questions):
    with db:
        for question in questions:
            _, claim, premises = QUESTIONS[question]
            revision = question + "@1"
            db.execute("INSERT INTO assessment VALUES(?,?,?,?,?)",
                       (WORLD, question, revision, AS_OF, claim))
            db.executemany("INSERT INTO dependency VALUES(?,?,?,?,?)",
                           [(WORLD, revision, *edge) for edge in premises])


def affected(db, change):
    # Unknown fields expand to the entity. A complete diff narrows the lookup.
    sql = """SELECT revision, fact FROM dependency WHERE world=? AND entity=?"""
    args = [change.world, change.entity]
    if change.changed is not None:
        if not change.changed:
            return {}
        sql += " AND fact IN (" + ",".join("?" for _ in change.changed) + ")"
        args.extend(change.changed)
    matches = {}
    for revision, fact in db.execute(sql + " ORDER BY revision, fact", args):
        matches.setdefault(revision, []).append(fact)
    return matches


def correlate(db, change):
    """Persist one decision per candidate and at most one draft per open question."""
    if change.world != WORLD:
        raise ValueError("outside the fixture World")
    if not change.pin or not change.id:
        raise ValueError("missing evidence identity")
    if change.changed and set(change.changed) - {"execution-role", "permissions", "bucket-policy", "trust", "description"}:
        raise ValueError("unknown field in fixture comparison")
    payload = json.dumps(asdict(change), sort_keys=True)
    key = (change.world, change.id, RULE)

    def results():
        return dict(db.execute("""SELECT question, outcome FROM decision
            WHERE world=? AND input=? AND rule=? ORDER BY question""", key))

    with db:
        db.execute("INSERT INTO signal VALUES(?,?,?) ON CONFLICT DO NOTHING", (*key[:2], payload))
        stored = db.execute("SELECT payload FROM signal WHERE world=? AND id=?", key[:2]).fetchone()
        if stored["payload"] != payload:
            raise ValueError("conflicting observation identity")
        if results():
            return results()

        if change.coverage_gap and change.changed is not None:
            raise ValueError("a coverage gap cannot supply an exhaustive comparison")
        hits = affected(db, change)
        # One explicit first-assessment rule. The fixture establishes that the
        # reporting function uses R. An arbitrary new role cannot trigger it.
        discover = change.entity == ROLE and (
            change.changed is None or "permissions" in change.changed)
        candidates = {q: (rev, time) for q, rev, time in db.execute("""
            SELECT DISTINCT a.question, a.revision, a.as_of
            FROM assessment a JOIN dependency d USING(world,revision)
            WHERE d.world=? AND d.entity=?""", (WORLD, change.entity))}
        if discover and not db.execute("SELECT 1 FROM assessment WHERE world=? AND question=?",
                                       (WORLD, WRITE)).fetchone():
            candidates[WRITE] = (None, None)
        if not candidates:
            candidates["unmatched"] = (None, None)

        for question, (revision, as_of) in sorted(candidates.items()):
            facts = hits.get(revision, [])
            if question == "unmatched":
                outcome, reason = "ignore", "No scoped question matches this entity and trigger."
            elif change.coverage_gap:
                outcome, reason = "gap", "The required monitoring interval is incomplete."
            elif change.occurred is None:
                outcome, reason = "gap", "The effective time is unknown."
            elif revision is None:
                outcome, reason = "baseline", "The reporting role matches the initial assessment rule."
            elif not facts:
                outcome, reason = "unaffected", "No relied-upon field changed in this complete comparison."
            elif datetime.fromisoformat(change.occurred) <= datetime.fromisoformat(as_of):
                outcome, reason = "gap", "Check whether the assessment included this earlier evidence."
            elif change.changed is None:
                outcome, reason = "gap", "The event does not identify the changed fields."
            else:
                outcome, reason = "review", "A relied-upon premise changed. Reassess its effect."
            db.execute("INSERT INTO decision VALUES(?,?,?,?,?,?,?,?)",
                       (*key, question, revision, outcome, reason, json.dumps(facts)))
            if outcome in {"baseline", "review"}:
                objective, _, premises = QUESTIONS[question]
                scope = sorted({entity for entity, _, _ in premises})
                db.execute("""INSERT INTO mandate VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(world, question, basis) DO NOTHING""",
                           (WORLD, question, revision or "initial", change.id, RULE,
                            objective, json.dumps(scope), "Answer from pinned evidence or identify a gap.", 0))
        return results()


if __name__ == "__main__":
    db = journal()
    seed(db, WRITE, TRUST)
    for event in (role_event(), comparison("edit", "description"),
                  comparison("policy", "permissions"), comparison("trust", "trust")):
        print(event.id, correlate(db, event))
    print("Reliance", dict(db.execute("SELECT question, status FROM reliance ORDER BY question")))
    print("Drafts", db.execute("SELECT count(*) FROM mandate").fetchone()[0])
    db.close()

    empty = journal()
    print("First sighting", correlate(empty, role_event()))
    empty.close()
