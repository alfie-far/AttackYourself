"""Run from the repository root with python3 -B -m correlate."""
import argparse
from pathlib import Path

from perceive.observations import encode, instant, require
from .scope import Approval
from .shadow import aws, schedule
from .store import Store
from .trial import rehearse, summary, write_private


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("rehearse").add_argument("directory", type=Path)
    for name in ("report", "shadow"):
        command = commands.add_parser(name)
        command.add_argument("--approval", required=True)
        command.add_argument("--store", required=True)
        command.add_argument("--freshness", type=int, default=900, help="seconds")
        if name == "report":
            command.add_argument("--mode", choices=["shadow", "trial", "simulated"], default="shadow")
            command.add_argument("--export", help="new owner-only file for the full private record")
        else:
            command.add_argument("--journal", required=True, help="reviewed journal table name")
            command.add_argument("--slots", type=int, required=True)
            command.add_argument("--reviewed-scope", required=True, help="canonical approval digest")
            command.add_argument("--authorised-isolated-reads", required=True, action="store_true")
            command.add_argument("--establish", action="store_true", help="establish from a verified first read")

    args = parser.parse_args()
    if args.operation == "rehearse":
        print(encode(rehearse(args.directory)))
        return
    approval = Approval.load(args.approval)
    if args.operation == "shadow":
        require(args.reviewed_scope == approval.pin, "scope mismatch")
        clients, journal = aws(approval, args.journal)
        with Store(args.store, approval, freshness=args.freshness) as db:
            schedule(db, clients, journal, args.slots, establish=args.establish)
            print(encode(summary(db.report())))
        return
    require(Path(args.store).is_file(), "missing trial")
    with Store(args.store, approval, mode=args.mode, freshness=args.freshness) as db:
        if db.mode == "simulated":
            end = db.db.execute("SELECT at FROM activity WHERE kind='end'").fetchone()
            require(end, "incomplete rehearsal")
            db.now = lambda: instant(end["at"])
        history = db.report()
        result = summary(history)
        if args.export:
            write_private(args.export, dict(history=history, summary=result))
        print(encode(result))


if __name__ == "__main__":
    main()
