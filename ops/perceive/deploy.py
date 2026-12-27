"""Run on the trusted GitHub job after target and merged-revision checks."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from infra import BASE, FUNCTIONS, REGION, LAMBDA, bundle, runtime


def aws(*args, absent=False, unchanged=False):
    result = subprocess.run(["aws", *args, "--region", REGION, "--output", "json"],
                            text=True, capture_output=True)
    if result.returncode:
        if absent and "ValidationError" in result.stderr and "does not exist" in result.stderr:
            return None
        if unchanged and "No updates are to be performed" in result.stderr:
            return None
        # AWS errors can include environment variables and the inline template.
        raise RuntimeError(" ".join(args[:2]) + " failed. Inspect the runtime stack events privately.")
    return json.loads(result.stdout or "{}")


def deploy(path):
    name = BASE + "Runtime"
    template = path / "runtime.json"
    template.write_text(json.dumps(runtime(), separators=(",", ":")))
    if template.stat().st_size > 51200:
        raise RuntimeError("Use an approved asset bucket before exceeding the inline template limit")
    stack = aws("cloudformation", "describe-stacks", "--stack-name", name, absent=True)
    if stack and stack["Stacks"][0]["StackStatus"] not in (
            "CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"):
        raise RuntimeError("Review runtime stack status before deploying")
    op = "update" if stack else "create"
    response = aws("cloudformation", op + "-stack", "--stack-name", name, "--template-body",
                   "file://" + str(template), "--client-request-token", "perceive-" + os.environ["GITHUB_RUN_ID"]
                   + "-" + os.environ["GITHUB_RUN_ATTEMPT"], unchanged=bool(stack))
    if response is not None:
        aws("cloudformation", "wait", "stack-" + op + "-complete", "--stack-name", name)
    for which in FUNCTIONS:
        fn = BASE + which
        def config():
            return aws("lambda", "get-function-configuration", "--function-name", fn)
        before = config()
        if (before["FunctionArn"] != LAMBDA + fn or before["State"] != "Active"
                or before["LastUpdateStatus"] != "Successful" or before["Handler"] != "index.handler"):
            raise RuntimeError("Unexpected deployed function")
        check = path / "check.json"
        res = aws("lambda", "invoke", "--function-name", fn, "--cli-binary-format", "raw-in-base64-out",
                  "--payload", '{"mode":"check"}', str(check))
        expected = hashlib.sha256(json.dumps(bundle(which).strip()).encode()).hexdigest()
        if (res["StatusCode"] != 200 or "FunctionError" in res or
                json.loads(check.read_text()) != {"version": "0.1", "ready": True, "source": expected}
                or config()["RevisionId"] != before["RevisionId"]):
            raise RuntimeError("Release verification failed for " + which)
        print(which, "CodeSha256", before["CodeSha256"], "source", expected)
    print("Verified", os.environ["GITHUB_SHA"])


if __name__ == "__main__":
    with TemporaryDirectory() as path:
        deploy(Path(path))
