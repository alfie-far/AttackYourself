"""Drive the package's actual typed handler from the Python admission boundary."""
import sys
from tempfile import TemporaryDirectory

from perceive.observations import encode, unique_json
from correlate.fixtures import Lab
from correlate.investigate import recover, run
from correlate.store import Store


if __name__ == "__main__":
    lab = Lab()
    lab.fault = "timeout"
    with TemporaryDirectory() as d, Store(d + "/trial", lab.a, mode="simulated", now=lab.now) as db:
        db.observe(lab.point("initial"))
        db.establish("initial")
        lab.advance(300)
        db.consume(lab.change())
        lab.advance(5)
        db.observe(lab.point("changed"))
        result = run(db, **lab.admission())
        assert result["status"] == "ambiguous"
        case = result["caseId"]
        lab.objects.pop(f"publisher/{case}/attempt.json")
        if len(sys.argv) == 1:
            print(encode(dict(scope=lab.a.pin, input=lab.invocations[0], objects=lab.objects,
                              time=int(lab.now().timestamp() * 1000))))
        else:
            lab.objects = unique_json(sys.stdin.read())
            lab.advance(1)
            print(encode(recover(db, lab, bucket="example-journal", case_id=case)))
