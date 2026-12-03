"""Run a saved Logs Insights query of the stack serve and export the result as CSV (homework 3, step 6).

    python3 scripts/logs_query.py --name tlc-serve-front-p95 --hours 24 --out evidence/logs_insights_lambda.csv

The text of the query lives in the account (aws_cloudwatch_query_definition), so the console and
this script run the same thing. A query is billed by the data it scans: keep the window short.
"""
import argparse
import csv
import datetime as dt
import time
from pathlib import Path


def run(logs, name, hours, poll=2.0):
    found = logs.describe_query_definitions(queryDefinitionNamePrefix=name)["queryDefinitions"]
    query = next((q for q in found if q["name"] == name), None)
    if query is None:
        raise SystemExit(f"no saved query {name}: run make up first")
    end = dt.datetime.now(dt.timezone.utc)
    qid = logs.start_query(logGroupNames=query["logGroupNames"], queryString=query["queryString"],
                           startTime=int((end - dt.timedelta(hours=hours)).timestamp()), endTime=int(end.timestamp()))["queryId"]
    while True:
        result = logs.get_query_results(queryId=qid)
        if result["status"] in {"Complete", "Failed", "Cancelled", "Timeout"}:
            break
        time.sleep(poll)
    if result["status"] != "Complete":
        raise SystemExit(f"query {name}: {result['status']}")
    rows = [{f["field"]: f["value"] for f in row if not f["field"].startswith("@ptr")} for row in result["results"]]
    return rows, result.get("statistics", {})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--name", required=True)
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    import boto3

    rows, stats = run(boto3.client("logs"), a.name, a.hours)
    fields = sorted({k for r in rows for k in r})
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} rows -> {a.out}; scanned {stats.get('bytesScanned', 0) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
