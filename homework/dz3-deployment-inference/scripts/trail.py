"""CloudTrail Event history of the homework: who created and changed the endpoints and approved the version.

    python3 scripts/trail.py --out evidence/cloudtrail_events.json

Management events only. InvokeEndpoint and the calls of the Function URL are data events: Event
history never shows them, a trail with data events does (Topic 10).

The session name of IAM Identity Center is usually an e-mail: it is replaced with «<session>»
before the file is written, so the evidence carries the role and not the person.
"""
import argparse
import json
from pathlib import Path

EVENTS = ["CreateEndpointConfig", "CreateEndpoint", "UpdateEndpoint", "UpdateEndpointWeightsAndCapacities",
          "UpdateModelPackage", "DeleteEndpoint", "InvokeEndpoint"]


def mask_session(arn):
    """arn:aws:sts::<acct>:assumed-role/<role>/<session> -> the same with the session hidden."""
    if arn and ":assumed-role/" in arn and arn.count("/") >= 2:
        return arn.rsplit("/", 1)[0] + "/<session>"
    return arn


def lookup(ct, names, days=14):
    import datetime as dt

    start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    found = []
    for name in names:
        pages = ct.get_paginator("lookup_events").paginate(
            LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": name}], StartTime=start)
        for page in pages:
            for e in page["Events"]:
                detail = json.loads(e["CloudTrailEvent"])
                found.append({"event": e["EventName"], "time": e["EventTime"].isoformat(),
                              "identity": mask_session(detail.get("userIdentity", {}).get("arn")),
                              "via": detail.get("userIdentity", {}).get("sessionContext", {}).get("sessionIssuer", {}).get("arn"),
                              "request": detail.get("requestParameters")})
    counts = {n: sum(e["event"] == n for e in found) for n in names}
    return found, counts


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", default="evidence/cloudtrail_events.json")
    p.add_argument("--days", type=int, default=14)
    a = p.parse_args(argv)
    import boto3

    found, counts = lookup(boto3.client("cloudtrail"), EVENTS, a.days)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"counts": counts, "events": found}, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps(counts, indent=1))
    if counts["InvokeEndpoint"] == 0:
        print("InvokeEndpoint: 0 in Event history, as expected: it is a data event")


if __name__ == "__main__":
    main()
