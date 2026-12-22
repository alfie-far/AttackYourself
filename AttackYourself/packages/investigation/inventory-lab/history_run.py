# /// script
# requires-python = ">=3.11"
# dependencies = ["boto3[crt]>=1.42.0,<2"]
# ///
"""Read-only Codespaces adapter. Bedrock Runtime makes all model decisions."""
import argparse
import asyncio
import hashlib
import json
import sys

from history import REGION, retrospective


def collect(pages, field):
    rows, seen = [], set()
    pending = True
    marker = ("", "")
    for number, page in enumerate(pages, 1):
        if (not pending or number > 12 or not isinstance(page, dict)
                or not isinstance(page.get(field), list)
                or any(not isinstance(row, dict) for row in page[field]) or page.get("DeleteMarkers")):
            raise ValueError("Invalid or unexpected inventory page")
        rows.extend(page[field])
        if field == "Versions":
            pending = page.get("IsTruncated")
            keys = ("NextKeyMarker", "NextVersionIdMarker")
            if (type(pending) is not bool or "NextToken" in page
                    or page.get("KeyMarker", marker[0]) != marker[0]
                    or page.get("VersionIdMarker", marker[1]) != marker[1]
                    or any((k in page) != pending for k in keys)):
                raise ValueError("Inconsistent version markers")
        else:
            if page.get("IsTruncated") or "NextKeyMarker" in page or "NextVersionIdMarker" in page:
                raise ValueError("Unexpected CloudFormation continuation")
            pending = "NextToken" in page
            keys = ("NextToken",)
        if pending:
            marker = tuple(page[k] for k in keys)
            if (number == 12 or any(not isinstance(v, str) or not v.strip() or len(v) > 4096 for v in marker)
                    or marker in seen):
                raise ValueError("Invalid continuation or page limit reached")
            seen.add(marker)
    if pending:
        raise ValueError("Incomplete inventory listing")
    return {field: rows}


def reader(session, config):
    clients = {}
    pages = {"ListObjectVersions": "Versions", "DescribeStackEvents": "StackEvents",
             "ListStackResources": "StackResourceSummaries"}

    async def request(*, service_name, operation_name, region_name, params):
        if region_name != REGION:
            raise ValueError("Unexpected region")
        if service_name not in clients:
            clients[service_name] = session.client(service_name, region_name=REGION, config=config)
        client = clients[service_name]
        methods = {api_name: name for name, api_name in client.meta.method_to_api_mapping.items()}
        name = methods[operation_name]
        if operation_name in pages:
            return collect(client.get_paginator(name).paginate(**params), pages[operation_name])
        result = getattr(client, name)(**params)
        if operation_name == "GetObject" and result.get("VersionId") == params["VersionId"]:
            result["VersionSha256"] = hashlib.sha256(params["VersionId"].encode()).hexdigest()
        return result

    return request


def main():
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", required=True, help="Expected AWS account number")
    parser.add_argument("--judge", action="store_true", help="Also request and strictly validate model verdicts")
    args = parser.parse_args()
    if not (args.account.isascii() and args.account.isdigit() and len(args.account) == 12):
        parser.error("Expected a 12-digit account")
    cfg = Config(connect_timeout=4, read_timeout=15, retries={"total_max_attempts": 1},
                 ignore_configured_endpoint_urls=True)
    try:
        print(json.dumps(asyncio.run(retrospective(reader(boto3.Session(), cfg), args.account, args.judge)), indent=2))
    except ClientError as exc:
        sys.exit("AWS stopped the comparison: " + exc.response["Error"]["Code"])
    except Exception as exc:
        sys.exit(f"Comparison incomplete ({type(exc).__name__}). Check the stack, date range and credentials.")


if __name__ == "__main__":
    main()
