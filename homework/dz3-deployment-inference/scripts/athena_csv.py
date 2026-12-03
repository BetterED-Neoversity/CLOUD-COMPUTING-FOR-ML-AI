"""Run one Athena query in the workgroup of Topic 3 and save the result as CSV or Parquet.

    python3 scripts/athena_csv.py --sql "SELECT ..." --database tlc_lake --workgroup tlc-lake --out evidence/ab_log.csv

The workgroup has a scan limit and either its own result location or managed query results; the prediction log is partitioned by
dt, so a query with a dt filter reads only those days. The SQL text goes next to the result
(<out>.sql): the criterion asks for the query in the repository.
"""
import argparse
import csv
import io
import time
from pathlib import Path


def run(athena, s3, sql, database, workgroup, poll=1.0):
    qid = athena.start_query_execution(QueryString=sql, QueryExecutionContext={"Database": database},
                                       WorkGroup=workgroup)["QueryExecutionId"]
    while True:
        state = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        if state["Status"]["State"] in {"SUCCEEDED", "FAILED", "CANCELLED"}:
            break
        time.sleep(poll)
    if state["Status"]["State"] != "SUCCEEDED":
        raise SystemExit(f"Athena: {state['Status'].get('StateChangeReason', state['Status']['State'])}")
    scanned = state["Statistics"].get("DataScannedInBytes", 0)
    location = state.get("ResultConfiguration", {}).get("OutputLocation")
    if location:
        bucket, key = location.removeprefix("s3://").split("/", 1)
        text = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()
        return list(csv.DictReader(io.StringIO(text))), scanned
    # a workgroup with managed query results has no S3 location: read the rows through the API
    pages = athena.get_paginator("get_query_results").paginate(QueryExecutionId=qid)
    rows = [[c.get("VarCharValue") for c in r["Data"]] for page in pages for r in page["ResultSet"]["Rows"]]
    return [dict(zip(rows[0], r)) for r in rows[1:]], scanned


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sql", required=True)
    p.add_argument("--database", required=True)
    p.add_argument("--workgroup", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    import boto3

    rows, scanned = run(boto3.client("athena"), boto3.client("s3"), a.sql, a.database, a.workgroup)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(out.suffix + ".sql").write_text(a.sql + "\n", encoding="utf-8")
    if out.suffix == ".parquet":
        import pandas as pd

        pd.DataFrame(rows).to_parquet(out, index=False)
    else:
        with out.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["empty"])
            w.writeheader()
            w.writerows(rows)
    print(f"{len(rows)} rows -> {out}; scanned {scanned / 1e6:.2f} MB (Athena bills at least 10 MB per query)")


if __name__ == "__main__":
    main()
