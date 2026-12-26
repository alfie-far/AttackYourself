"""Release only the scheduled StackDescription publisher. Run from the repo root."""

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

REPO = "alfie-far/AttackYourself"
REGION = "ap-southeast-2"
ACCOUNT = "610034861450"
SOURCE = Path("AttackYourself/packages/investigation/stack-description")
FILES = {"index.mjs", "refresh.mjs"}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def command(*args):
    # Never echo function configuration, invocation responses or command arguments.
    result = subprocess.run(args, capture_output=True, text=True)
    require(result.returncode == 0, f"{' '.join(args[:3])} failed")
    return result.stdout.strip()


def check_merge():
    sha = os.environ["GITHUB_SHA"]
    require(os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/main"
            and os.environ["GITHUB_EVENT_NAME"] == "push", "Expected a push to the project main branch")
    require(command("git", "rev-parse", "HEAD") == sha, "Unexpected checkout")
    pulls = json.loads(command("gh", "api", f"repos/{REPO}/commits/{sha}/pulls"))
    require(any(p["merged_at"] and p["merge_commit_sha"] == sha and p["base"]["ref"] == "main"
                and p["base"]["repo"]["full_name"] == REPO for p in pulls), "No matching merged PR")
    head = command("gh", "api", f"repos/{REPO}/git/ref/heads/main", "--jq", ".object.sha")
    require(head == sha, "Stale release. Reconcile the current main revision before deploying.")


def package(source, target):
    require({p.name for p in source.iterdir()} == FILES, "Review collector packaging changes first")
    with ZipFile(target, "w") as archive:
        for name in sorted(FILES):
            path = source / name
            require(path.is_file() and not path.is_symlink(), "Expected regular collector sources")
            entry = ZipInfo(name)
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, path.read_bytes())
    return base64.b64encode(hashlib.sha256(target.read_bytes()).digest()).decode()


def aws(*args):
    return json.loads(command("aws", *args, "--region", REGION, "--output", "json") or "{}")


def ready(function, digest=None):
    state = aws("lambda", "get-function-configuration", "--function-name", function)
    require(state["FunctionArn"] == f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{function}"
            and state["Handler"] == "index.handler" and state["Runtime"] == "nodejs22.x"
            and state["PackageType"] == "Zip", "Unexpected target or runtime")
    require(state["State"] == "Active" and state["LastUpdateStatus"] == "Successful",
            "Collector is not ready")
    require(digest is None or state["CodeSha256"] == digest, "Deployed ZIP differs from the tested ZIP")
    return state


def deploy(directory):
    archive = directory / "collector.zip"
    digest = package(SOURCE, archive)
    resource = aws("cloudformation", "describe-stack-resource", "--stack-name", "StackDescription",
                   "--logical-resource-id", "Refresh684FB233")["StackResourceDetail"]
    function = resource["PhysicalResourceId"]
    require(resource["ResourceType"] == "AWS::Lambda::Function"
            and function.startswith("StackDescription-Refresh684FB233-"), "Unexpected stack resource")
    current = ready(function)
    check_merge()
    if current["CodeSha256"] != digest:
        aws("lambda", "update-function-code", "--function-name", function,
            "--revision-id", current["RevisionId"], "--zip-file", f"fileb://{archive}")
        command("aws", "lambda", "wait", "function-updated", "--function-name", function, "--region", REGION)
    deployed = ready(function, digest)
    receipt = directory / "capture.json"
    response = aws("lambda", "invoke", "--function-name", function, "--invocation-type", "RequestResponse",
                   "--cli-read-timeout", "150", "--cli-binary-format", "raw-in-base64-out",
                   "--payload", "{}", str(receipt))
    require(response["StatusCode"] == 200 and "FunctionError" not in response, "Collector invocation failed")
    version = json.loads(receipt.read_text()).get("sourceVersion")
    require(isinstance(version, str) and version.strip() and version != "null", "Missing S3 version receipt")
    require(ready(function, digest)["RevisionId"] == deployed["RevisionId"], "Revision changed during capture")
    print("Commit", os.environ["GITHUB_SHA"])
    print("Lambda CodeSha256", digest)
    print("S3 version ID SHA-256", hashlib.sha256(version.encode()).hexdigest())


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        check_merge()
    elif sys.argv[1:] == ["deploy"]:
        with TemporaryDirectory() as temp:
            deploy(Path(temp))
    else:
        sys.exit("Expected check or deploy")
