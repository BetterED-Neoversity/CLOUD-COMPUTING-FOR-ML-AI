"""Who started each execution of the pipeline: StartPipelineExecution in CloudTrail Event history.

    python scripts/who_started.py --pipeline tlc-eta-train --hours 24

userIdentity tells the trigger apart from a person and from CI: the role of EventBridge
(<prefix>-eta-trigger), your own session (make start-january), the OIDC session of CI.
Event history shows management events with a delay of a few minutes. Lookup is limited to two
requests per second for the whole account, which the cohort shares, so the client waits and retries.
"""
import argparse
import json
from datetime import datetime, timedelta, timezone

import boto3
from botocore.config import Config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pipeline", required=True)
    parser.add_argument("--hours", type=int, default=24)
    args = parser.parse_args()
    trail = boto3.client("cloudtrail", config=Config(retries={"mode": "adaptive", "max_attempts": 10}))
    start = datetime.now(timezone.utc) - timedelta(hours=args.hours)
    rows = []
    for page in trail.get_paginator("lookup_events").paginate(
            LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": "StartPipelineExecution"}], StartTime=start):
        for event in page["Events"]:
            record = json.loads(event["CloudTrailEvent"])
            params = record.get("requestParameters") or {}  # null in some events
            if params.get("pipelineName") != args.pipeline:
                continue
            identity = record.get("userIdentity", {})
            rows.append({
                "time": record["eventTime"],
                "who": identity.get("arn"),
                "type": identity.get("type"),
                "via": record.get("sourceIPAddress"),
                "parameters": params.get("pipelineParameters"),
                "error": record.get("errorCode"),
            })
    print(json.dumps(sorted(rows, key=lambda r: r["time"]), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
