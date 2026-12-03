"""Build a local copy of what Topic 3 hands over, for the offline path of homework 2.

    python scripts/local_curated.py --raw data/raw --out data/processing/input

Reads the Green taxi files of October 2024 - January 2025 and the zone lookup from --raw
(`make local-data` downloads them from the public TLC address) and writes the input layout
of the features job:
    <out>/curated/<dataset_version>/year=YYYY/month=M/part-0.parquet
    <out>/manifests/<dataset_version>.json     keys of Topic 3's dataset manifest schema
    <out>/zones/taxi_zone_lookup.csv
Two versions, as Topic 3 leaves them: October-December 2024 (schema v1) and January 2025
(schema v2 with cbd_congestion_fee). Only the month rule of Topic 3 is applied here
(pickup inside the month of the file); the features job does its own label hygiene.
This is a stand-in for `make restore-checkpoint` of Topic 3, not its code.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import shutil

import duckdb

VERSIONS = {
    "green-2024q4-local": ["2024-10", "2024-11", "2024-12"],
    "green-2025-01-v2-local": ["2025-01"],
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--raw", default="data/raw")
    p.add_argument("--out", default="data/processing/input")
    a = p.parse_args()
    con = duckdb.connect()
    for folder in ("curated", "manifests", "zones"):
        shutil.rmtree(os.path.join(a.out, folder), ignore_errors=True)
        os.makedirs(os.path.join(a.out, folder))
    shutil.copy(os.path.join(a.raw, "taxi_zone_lookup.csv"), os.path.join(a.out, "zones"))
    for version, months in VERSIONS.items():
        entries, total = [], 0
        for month in months:
            src = os.path.join(a.raw, f"green_tripdata_{month}.parquet")
            year, mon = month.split("-")
            dst_dir = os.path.join(a.out, "curated", version, f"year={year}", f"month={int(mon)}")
            os.makedirs(dst_dir)
            dst = os.path.join(dst_dir, "part-0.parquet")
            start = f"{month}-01"
            con.execute(f"""
                COPY (SELECT * FROM read_parquet('{src}')
                      WHERE lpep_pickup_datetime >= TIMESTAMP '{start}'
                        AND lpep_pickup_datetime < TIMESTAMP '{start}' + INTERVAL 1 MONTH)
                TO '{dst}' (FORMAT parquet, COMPRESSION zstd)
            """)
            rows, = con.execute(f"SELECT count(*) FROM '{dst}'").fetchone()
            total += rows
            entries.append({
                "month": month, "manifest_key": f"validated/manifests/green/{month}.json", "manifest_version_id": None,
                "key": f"validated/green/year={year}/month={int(mon)}/green_tripdata_{month}.parquet",
                "version_id": "local", "sha256": sha256(dst), "rows": rows,
                "schema_version": "v2" if month >= "2025-01" else "v1", "rules_commit": "local",
            })
        manifest = {
            "dataset_version": version, "dataset": "green", "months": entries,
            "curated_prefix": f"curated/{version}/", "curated_table": f"tlc_lake.{version.replace('-', '_')}",
            "ctas_query_id": "local-duckdb", "rows": total,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "created_by": "scripts/local_curated.py",
        }
        with open(os.path.join(a.out, "manifests", f"{version}.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        print(f"{version}: {total} rows in {len(months)} months")


if __name__ == "__main__":
    main()
