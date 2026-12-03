"""Run quality/quality.sql in Athena (the workgroup of Topic 3) and save the result as CSV.

    python3 quality/athena.py --from 2025-01-01 --to 2025-02-01 --out evidence/quality/athena_jan.csv

The ${...} values come from monitor.env (`make env`) and cbd_zones.json. The workgroup of
Topic 3 enforces a scan limit of 1 GiB per query and keeps the results itself.
"""
import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# tlc_prep.naming of Topic 2: the folder next to this topic in the course repository
sys.path.insert(0, str(HERE.parents[1] / "t02-iac-containers" / "tlc-prep" / "src"))
from tlc_prep.naming import name, name_prefix  # noqa: E402


def render(sql, values):
    for k, v in values.items():
        sql = sql.replace("${" + k + "}", str(v))
    if "${" in sql:
        sys.exit("a ${...} value of quality.sql is not filled")
    return sql


def run(client, sql, workgroup, poll_s=1.0):
    qid = client.start_query_execution(QueryString=sql, WorkGroup=workgroup)["QueryExecutionId"]
    while True:
        state = client.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        if state["Status"]["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(poll_s)
    if state["Status"]["State"] != "SUCCEEDED":
        raise SystemExit(f"query {qid}: {state['Status'].get('StateChangeReason', state['Status']['State'])}")
    rows = []
    for page in client.get_paginator("get_query_results").paginate(QueryExecutionId=qid):
        for r in page["ResultSet"]["Rows"]:
            rows.append([c.get("VarCharValue", "") for c in r["Data"]])
    scanned = state.get("Statistics", {}).get("DataScannedInBytes", 0)
    return rows, scanned, qid


def main(argv=None, client=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--from", dest="start", required=True)
    p.add_argument("--to", dest="end", required=True)
    p.add_argument("--cbd-zones", default=str(HERE.parent / "monitor" / "config" / "cbd_zones.json"))
    p.add_argument("--trips-table", default=os.environ.get("ATHENA_TRIPS_TABLE", "validated_green"))
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    zones = json.loads(Path(a.cbd_zones).read_text(encoding="utf-8"))["zones"]
    sql = render((HERE / "quality.sql").read_text(encoding="utf-8"), {
        "database": os.environ.get("ATHENA_DATABASE", name_prefix().replace("-", "_") + "_lake"),
        "log_table": os.environ.get("PREDICTION_LOG_TABLE", "prediction_log"),
        "trips_table": a.trips_table, "from": a.start, "to": a.end, "cbd_zones": ", ".join(map(str, zones)),
    })
    if client is None:
        import boto3

        client = boto3.client("athena")
    rows, scanned, qid = run(client, sql, os.environ.get("ATHENA_WORKGROUP", name("lake")))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    # Athena bills at least 10 MB per query: a calculation at $5 per TB, not a bill line
    print(f"{out}: {len(rows) - 1} rows, {scanned} bytes scanned, query {qid}")


if __name__ == "__main__":
    main()
