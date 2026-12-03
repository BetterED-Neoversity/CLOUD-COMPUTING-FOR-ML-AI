"""Athena and manifest steps of the Topic 3 lab, run from the topic folder.

    python scripts/lake.py csv-copy [--local-only]   CSV copy of the raw months in reports/csv/green/
    python scripts/lake.py curate [--months 2025-01 --version green-2025-01-v2]
                                                      CTAS validated -> curated/green/<version>/
    python scripts/lake.py report                     scanned bytes and $ for three tables + DuckDB
    python scripts/lake.py dataset-version [--months 2025-01 --version green-2025-01-v2]
                                                      dataset manifest in curated/manifests/green/

Every AWS call goes through the AWS CLI, as in Topic 2; the names come from
`terraform -chdir=ingest output`. Evidence goes to evidence/.
"""
import argparse
import base64
import csv
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SQL = HERE / "sql"
DATA = HERE / "data"
EVIDENCE = HERE / "evidence"
MONTHS = ["2024-10", "2024-11", "2024-12"]

# Athena SQL queries: $5 per TB scanned, at least 10 MB per successful or cancelled query
# (price list of us-east-1); scanned bytes are rounded up to whole MB
# here as an assumption. DDL and failed queries are free.
PRICE_PER_TB = 5.0
MB = 1024 * 1024
TB = 1024 * 1024 * MB
MIN_MB = 10


def athena_cost(scanned_bytes):
    billed_mb = max(MIN_MB, math.ceil(scanned_bytes / MB))
    return billed_mb, billed_mb * MB / TB * PRICE_PER_TB


def aws(*args, parse=True):
    done = subprocess.run(["aws", *args, "--output", "json"], capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"aws {args[0]} {args[1]} failed: {done.stderr.strip()}")
    return json.loads(done.stdout) if parse and done.stdout.strip() else done.stdout


def outputs():
    done = subprocess.run(["terraform", f"-chdir={HERE / 'ingest'}", "output", "-json"], capture_output=True, text=True)
    if done.returncode != 0 or not json.loads(done.stdout or "{}"):
        sys.exit(f"terraform output of ingest is empty or failed: {done.stderr.strip()} — run make init and make up first")
    return {k: v["value"] for k, v in json.loads(done.stdout).items()}


def blocks(path):
    """Named blocks of a .sql file: «-- name: x» starts a block."""
    named, name = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"--\s*name:\s*(\S+)", line)
        if m:
            name = m.group(1)
            named[name] = []
        elif name and not line.startswith("--"):
            named[name].append(line)
    return {k: "\n".join(v).strip().rstrip(";") for k, v in named.items()}


def strip_comments(sql):
    return "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--")).strip().rstrip(";")


def athena(sql, out):
    """Run one query in the workgroup of the lab and wait; return the execution."""
    qid = aws("athena", "start-query-execution", "--work-group", out["athena"]["workgroup"],
              "--query-execution-context", f"Database={out['athena']['database']}",
              "--query-string", sql)["QueryExecutionId"]
    while True:
        ex = aws("athena", "get-query-execution", "--query-execution-id", qid)["QueryExecution"]
        state = ex["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(1)
    if state != "SUCCEEDED":
        sys.exit(f"query {qid} {state}: {ex['Status'].get('StateChangeReason', '')}")
    return ex


def rows_of(qid):
    result = aws("athena", "get-query-results", "--query-execution-id", qid)["ResultSet"]["Rows"]
    header = [c.get("VarCharValue") for c in result[0]["Data"]]
    return [dict(zip(header, [c.get("VarCharValue") for c in r["Data"]])) for r in result[1:]]


# ---------------------------------------------------------------- steps

def csv_copy(args):
    """The raw months as CSV without a header: the same rows in a row format, no compression."""
    import duckdb

    folder = DATA / "csv"
    folder.mkdir(parents=True, exist_ok=True)
    print(f"{'month':8} {'parquet, bytes':>15} {'csv, bytes':>12} {'ratio':>6}")
    for month in MONTHS:
        src = DATA / f"green_tripdata_{month}.parquet"
        if not src.exists():
            sys.exit(f"{src} is missing: make download MONTH={month}")
        dst = folder / f"green_{month}.csv"
        duckdb.connect().execute(f"COPY (SELECT * FROM '{src}') TO '{dst}' (FORMAT csv, HEADER false)")
        print(f"{month:8} {src.stat().st_size:>15} {dst.stat().st_size:>12} {dst.stat().st_size / src.stat().st_size:>6.1f}")
    if args.local_only:
        return
    out = outputs()
    subprocess.run(["aws", "s3", "cp", str(folder), f"s3://{out['data_bucket']}/reports/csv/green/", "--recursive"],
                   check=True)


def months_filter(months):
    """['2024-10', '2025-01'] -> a WHERE condition on the partitions year and month of validated_green."""
    parts = []
    for m in sorted(months):
        if not re.fullmatch(r"\d{4}-\d{2}", m):
            raise ValueError(f"month {m!r} is not yyyy-mm")
        parts.append(f"(year = {int(m[:4])} AND month = {int(m[5:])})")
    if not parts:
        raise ValueError("no months")
    return "(" + " OR ".join(parts) + ")"


def v2_columns(months):
    """cbd_congestion_fee exists from January 2025 (schema v2); a version of v1 months has no such column."""
    return "cbd_congestion_fee," if any(m >= "2025-01" for m in months) else ""


def default_version(months):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dt%H%M%Sz")
    label = "2024q4" if sorted(months) == MONTHS else "-".join(sorted(months))
    return f"green-{label}-{stamp}"


def curate(args):
    template = strip_comments((SQL / "ctas_curated.sql").read_text(encoding="utf-8"))
    for needed in ("partitioned_by", "duration_min"):
        if needed not in template:
            sys.exit(f"sql/ctas_curated.sql has no {needed}: finish its TODO (step 5), then make curate")
    out = outputs()
    version = args.version or default_version(args.months)
    location = f"s3://{out['data_bucket']}/curated/green/{version}/"
    # A CTAS into a partition that already has files adds a second copy of the rows.
    listed = aws("s3api", "list-objects-v2", "--bucket", out["data_bucket"],
                 "--prefix", f"curated/green/{version}/", "--max-items", "1")
    if (listed or {}).get("Contents"):
        sys.exit(f"{location} already has files: curated data is never overwritten. "
                 "Give a new DATASET_VERSION, or leave it empty for a time-stamped one")
    database = out["athena"]["database"]
    # The table points at the newest version; DROP TABLE removes metadata only, the files stay.
    athena(f"DROP TABLE IF EXISTS {database}.curated_green", out)
    sql = strip_comments((SQL / "ctas_curated.sql").read_text(encoding="utf-8")).format(
        database=database, location=location, months_filter=months_filter(args.months),
        v2_columns=v2_columns(args.months))
    ex = athena(sql, out)
    record = {"dataset_version": version, "months": sorted(args.months), "ctas_query_id": ex["QueryExecutionId"],
              "curated_prefix": location, "curated_table": f"{database}.curated_green",
              "data_scanned_bytes": ex["Statistics"].get("DataScannedInBytes"),
              "engine_ms": ex["Statistics"].get("EngineExecutionTimeInMillis")}
    EVIDENCE.mkdir(exist_ok=True)
    text = json.dumps(record, indent=2)
    (EVIDENCE / f"ctas-{version}.json").write_text(text, encoding="utf-8")
    (EVIDENCE / "ctas.json").write_text(text, encoding="utf-8")
    print(text)


def duckdb_baseline():
    """The same question locally: $0, and the time on your laptop."""
    import duckdb

    con = duckdb.connect()
    files = [str(DATA / f"green_tripdata_{m}.parquet") for m in MONTHS]
    t = time.monotonic()
    con.execute(
        "SELECT PULocationID, count(*), avg(trip_distance) FROM read_parquet(?) "
        "WHERE lpep_pickup_datetime >= TIMESTAMP '2024-12-01' AND lpep_pickup_datetime < TIMESTAMP '2025-01-01' GROUP BY 1",
        [files],
    ).fetchall()
    return round((time.monotonic() - t) * 1000)


def report(args):
    out = outputs()
    rows = []
    for name, sql in blocks(SQL / "report.sql").items():
        ex = athena(sql.format(database=out["athena"]["database"]), out)
        scanned = ex["Statistics"]["DataScannedInBytes"]
        billed_mb, usd = athena_cost(scanned)
        rows.append({"table": name, "query_id": ex["QueryExecutionId"], "scanned_bytes": scanned,
                     "billed_mb": billed_mb, "usd": f"{usd:.8f}",
                     "engine_ms": ex["Statistics"]["EngineExecutionTimeInMillis"]})
    rows.append({"table": "duckdb_local", "query_id": "-", "scanned_bytes": "-", "billed_mb": 0, "usd": "0",
                 "engine_ms": duckdb_baseline()})
    EVIDENCE.mkdir(exist_ok=True)
    with open(EVIDENCE / "athena-report.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for r in rows:
        print(f"{r['table']:18} {str(r['scanned_bytes']):>12} B  billed {r['billed_mb']:>3} MB  ${r['usd']:>11}  {r['engine_ms']} ms")


def s3_json(bucket, key, version_id=None):
    with tempfile.NamedTemporaryFile(suffix=".json") as tmp:
        args = ["s3api", "get-object", "--bucket", bucket, "--key", key, tmp.name]
        if version_id:
            args[2:2] = ["--version-id", version_id]
        meta = aws(*args)
        return json.loads(Path(tmp.name).read_text(encoding="utf-8")), meta.get("VersionId")


def month_entries(manifests, wanted):
    """(key, VersionId, manifest) of the monthly manifests -> entries of the wanted months, in order."""
    entries = {}
    for key, version, manifest in manifests:
        if manifest["month"] in wanted:
            entries[manifest["month"]] = {"month": manifest["month"], "manifest_key": key, "manifest_version_id": version,
                                          **{k: manifest[k] for k in ("key", "version_id", "sha256", "rows", "schema_version", "rules_commit")}}
    if sorted(entries) != sorted(wanted):
        raise ValueError(f"monthly manifests found: {sorted(entries)}, needed: {sorted(wanted)}")
    return [entries[m] for m in sorted(wanted)]


def dataset_version(args):
    out = outputs()
    bucket = out["data_bucket"]
    record = EVIDENCE / (f"ctas-{args.version}.json" if args.version else "ctas.json")
    if not record.exists():
        sys.exit(f"{record} is missing: run make curate with the same MONTHS and DATASET_VERSION first")
    ctas = json.loads(record.read_text(encoding="utf-8"))
    version_id = ctas["dataset_version"]
    if sorted(ctas.get("months", MONTHS)) != sorted(args.months):
        sys.exit(f"the CTAS of {version_id} has months {ctas.get('months', MONTHS)}, asked for {sorted(args.months)}: "
                 "make curate and make dataset-version need the same MONTHS")
    listed = aws("s3api", "list-objects-v2", "--bucket", bucket, "--prefix", out["manifests"]["monthly_prefix"])
    manifests = [(o["Key"], *s3_json(bucket, o["Key"])[::-1]) for o in listed.get("Contents", [])]
    try:
        months = month_entries([(k, v, m) for k, v, m in manifests], args.months)
    except ValueError as error:
        sys.exit(str(error))

    database = out["athena"]["database"]
    stat_blocks = blocks(SQL / "stats.sql")
    q = rows_of(athena(stat_blocks["quantiles"].format(database=database), out)["QueryExecutionId"])[0]
    shares = rows_of(athena(stat_blocks["payment_type_share"].format(database=database), out)["QueryExecutionId"])
    total = sum(m["rows"] for m in months)
    if int(q["rows"]) != total:
        sys.exit(f"curated has {q['rows']} rows, the monthly manifests {total}: "
                 "run make curate with a new DATASET_VERSION and the same MONTHS")

    manifest = {
        "dataset_version": version_id,
        "dataset": "green",
        "months": months,
        "curated_prefix": ctas["curated_prefix"],
        "curated_table": ctas["curated_table"],
        "ctas_query_id": ctas["ctas_query_id"],
        "rows": total,
        "stats": {"trip_distance_q05_q50_q95": q["trip_distance_q05_q50_q95"],
                  "duration_min_q05_q50_q95": q["duration_min_q05_q50_q95"],
                  "passenger_count_null_share": float(q["passenger_count_null_share"]),
                  "payment_type_share": {r["payment_type"]: float(r["share"]) for r in shares}},
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "created_by": "make dataset-version",
    }
    body = json.dumps(manifest, indent=2).encode()
    key = f"{out['manifests']['dataset_prefix']}{version_id}.json"
    EVIDENCE.mkdir(exist_ok=True)
    local = EVIDENCE / "dataset-version.json"
    local.write_bytes(body)
    b64 = base64.b64encode(hashlib.sha256(body).digest()).decode()
    put = aws("s3api", "put-object", "--bucket", bucket, "--key", key, "--body", str(local),
              "--content-type", "application/json", "--checksum-sha256", b64, "--if-none-match", "*")
    print(f"s3://{bucket}/{key} VersionId {put.get('VersionId')}")


def main():
    parser = argparse.ArgumentParser(prog="python scripts/lake.py")
    sub = parser.add_subparsers(dest="step", required=True)
    p = sub.add_parser("csv-copy")
    p.add_argument("--local-only", action="store_true", help="only write data/csv/, do not upload")
    p.set_defaults(func=csv_copy)
    p = sub.add_parser("curate")
    p.add_argument("--months", nargs="+", default=MONTHS, help="months of the version, yyyy-mm; default October-December 2024")
    p.add_argument("--version", help="dataset version id; default green-2024q4-<UTC time>")
    p.set_defaults(func=curate)
    sub.add_parser("report").set_defaults(func=report)
    p = sub.add_parser("dataset-version")
    p.add_argument("--months", nargs="+", default=MONTHS, help="months of the version, yyyy-mm; default October-December 2024")
    p.add_argument("--version", help="dataset version id given to make curate; default the last make curate (evidence/ctas.json)")
    p.set_defaults(func=dataset_version)
    args = parser.parse_args()
    os.chdir(HERE)
    args.func(args)


if __name__ == "__main__":
    main()
