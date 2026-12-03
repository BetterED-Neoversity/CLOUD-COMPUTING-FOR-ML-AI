"""Audit questions to the trails: Athena over the trail table of govern, or DuckDB over the sample.

    python scripts/audit.py approvals                       # since the start of the course
    python scripts/audit.py models_readers --days 7         # the last 7 days
    python scripts/audit.py approvals --backup              # no AWS: DuckDB over data/trail-sample

Writes evidence/athena-<name>.csv (or evidence/backup-<name>.csv) and prints how many bytes
Athena scanned and what the query cost: $5.00 per TB, at least 10 MB per query
(price list of Athena, us-east-1; current prices: https://calculator.aws/).
"""
import argparse
import datetime as dt
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVIDENCE, HERE, aws, name_prefix, rag_output, tf_output, write_csv  # noqa: E402

USD_PER_TB = 5.00
MIN_BYTES = 10 * 1024 * 1024
SAMPLE = HERE / "data" / "trail-sample"


def fill(sql, **values):
    for key, value in values.items():
        sql = sql.replace("{" + key + "}", value)
    return sql


def query_cost(scanned_bytes):
    """Athena bills scanned bytes rounded up to the MB, with a 10 MB minimum."""
    billed = max(MIN_BYTES, -(-scanned_bytes // (1024 * 1024)) * 1024 * 1024)
    return billed / 1024 ** 4 * USD_PER_TB


def rows_of(results):
    """get-query-results pages → list of dicts (the first row of the first page is the header)."""
    rows = results["ResultSet"]["Rows"]
    header = [c.get("VarCharValue", "") for c in rows[0]["Data"]]
    return header, [dict(zip(header, [c.get("VarCharValue", "") for c in r["Data"]])) for r in rows[1:]]


def run_athena(sql, workgroup, poll_s=2, sleep=time.sleep):
    started = aws("athena", "start-query-execution", "--work-group", workgroup, "--query-string", sql)
    qid = started["QueryExecutionId"]
    while True:
        execution = aws("athena", "get-query-execution", "--query-execution-id", qid)["QueryExecution"]
        state = execution["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        sleep(poll_s)
    if state != "SUCCEEDED":
        sys.exit(f"query {qid} {state}: {execution['Status'].get('StateChangeReason', '')}")
    header, rows = rows_of(aws("athena", "get-query-results", "--query-execution-id", qid))
    return qid, header, rows, execution["Statistics"].get("DataScannedInBytes", 0)


def run_backup(name, since):
    import duckdb
    sql = fill((HERE / "backup" / f"{name}.sql").read_text(encoding="utf-8"),
               logs=str(SAMPLE / "**" / "*.json.gz"), since_iso=since.strftime("%Y-%m-%dT00:00:00Z"),
               models_bucket="tlc-models-student-12345", prefix="tlc", kb_id="KBSTUDENT1")
    cursor = duckdb.sql(sql)
    header = [c[0] for c in cursor.description]
    return header, [dict(zip(header, map(lambda v: "" if v is None else str(v), row))) for row in cursor.fetchall()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", choices=["approvals", "models_readers", "iam_changes"])
    parser.add_argument("--days", type=int, help="look back this many days (default: since the start of the course)")
    parser.add_argument("--since", help="first day, YYYY-MM-DD: the start of your course (default: 35 days ago)")
    parser.add_argument("--backup", action="store_true", help="DuckDB over data/trail-sample, no AWS")
    args = parser.parse_args(argv)
    since = (dt.date.today() - dt.timedelta(days=args.days) if args.days
             else dt.date.fromisoformat(args.since) if args.since else dt.date.today() - dt.timedelta(days=35))

    if args.backup:
        header, rows = run_backup(args.name, since)
        out = EVIDENCE / f"backup-{args.name}.csv"
    else:
        audit = tf_output("audit")
        kb_id = rag_output("knowledge_base")["id"] if args.name == "models_readers" else ""
        sql = fill((HERE / "athena" / f"{args.name}.sql").read_text(encoding="utf-8"),
                   database=audit["database"], since=since.strftime("%Y/%m/%d"), models_bucket=audit["models_bucket"],
                   prefix=name_prefix(), kb_id=kb_id)
        qid, header, rows, scanned = run_athena(sql, audit["workgroup"])
        out = EVIDENCE / f"athena-{args.name}.csv"
        print(f"query {qid}: scanned {scanned} bytes, ≈${query_cost(scanned):.6f}")
    write_csv(out, rows, header)
    print(f"{len(rows)} rows → {out.relative_to(HERE)}")


if __name__ == "__main__":
    main()
