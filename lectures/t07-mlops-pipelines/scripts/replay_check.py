"""Invocations of the endpoint per hour for the last 7 days: does it have the daily shape?

    python scripts/replay_check.py --endpoint tlc-eta AllTraffic

The metric AWS/SageMaker Invocations with the dimensions EndpointName and VariantName
(no ModelVersion) is the one Topic 8 puts an anomaly detection band on. A version change
through the CD function keeps the variant name, so the series does not break.
"""
import argparse
import json
from datetime import datetime, timedelta, timezone

import boto3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", nargs=2, metavar=("NAME", "VARIANT"), required=True)
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    points = boto3.client("cloudwatch").get_metric_statistics(
        Namespace="AWS/SageMaker", MetricName="Invocations",
        Dimensions=[{"Name": "EndpointName", "Value": args.endpoint[0]}, {"Name": "VariantName", "Value": args.endpoint[1]}],
        StartTime=end - timedelta(days=args.days), EndTime=end, Period=3600, Statistics=["Sum"])["Datapoints"]
    for p in points:
        p["Timestamp"] = p["Timestamp"].astimezone(timezone.utc)  # botocore returns the local time zone
    points.sort(key=lambda p: p["Timestamp"])
    by_hour = {}
    for p in points:
        by_hour.setdefault(p["Timestamp"].hour, []).append(p["Sum"])
    print(json.dumps({
        "hours_with_data": len(points),
        "first": points[0]["Timestamp"].isoformat() if points else None,
        "total": sum(p["Sum"] for p in points),
        "mean_by_hour_utc": {h: round(sum(v) / len(v), 1) for h, v in sorted(by_hour.items())},
    }, indent=2))
    if len(points) < 24:
        print("Less than a day of history: is the replay loader of homework 3 on? (make replay-on in its folder)")


if __name__ == "__main__":
    main()
