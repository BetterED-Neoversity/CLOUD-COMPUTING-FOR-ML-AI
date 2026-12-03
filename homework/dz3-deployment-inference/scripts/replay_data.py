"""Day files of the replay and labels of the comparison window (homework 3, before step 2).

    python3 scripts/replay_data.py --raw data/raw --out data/replay

Uses the feature code of Topic 4 (jobs/features.py, the complete file: load_trips, add_calendar, add_pair_history),
so a replayed trip has exactly the features the model was trained on, with the pair and pair-hour history
of the months before the trip's month (point in time). Writes

    <out>/days/<YYYY-MM-DD>.jsonl.gz     every trip of the day: trip_id, pickup_datetime, 13 features
    <out>/labels/<YYYY-MM-DD>.parquet    trip_id, label duration_min and the slice features
    <out>/summary.json                   rows per day

for every day of December 2024 and January 2025. `make replay-upload` copies days/ to
s3://<data bucket>/features/replay/green/. Labels never leave your machine: the endpoint gets
features only, and the comparison of versions reads the labels of 25-31 January from here.
"""
import argparse
import gzip
import json
import sys
from pathlib import Path

import duckdb

FEATURES = ["pu_location_id", "do_location_id", "pickup_hour", "day_of_week", "is_weekend", "is_rush_hour",
            "is_airport_trip", "pair_median_distance", "pair_trips", "pair_hour_median_speed", "pair_hour_trips",
            "pu_borough", "do_borough"]
MONTHS = ["2024-10", "2024-11", "2024-12", "2025-01"]


def topic4_features(jobs_dir):
    sys.path.insert(0, str(Path(jobs_dir).resolve()))
    import features  # Topic 4, jobs/features.py

    return features


def build(con, f, raw, zones, first_day, last_day):
    files = [str(Path(raw) / f"green_tripdata_{m}.parquet") for m in MONTHS]
    missing = [p for p in files if not Path(p).exists()]
    if missing:
        sys.exit(f"missing {missing}: run `make local-data` first")
    # no holdout here: this is the replay itself, so the window lies outside the data
    f.load_trips(con, files, "1900-01-01", "1900-01-01")
    f.add_calendar(con, zones)
    f.add_pair_history(con, 3)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE replay AS
        SELECT strftime(pickup_datetime, '%Y-%m-%dT%H:%M:%S') || '|' || pu_location_id || '|' || do_location_id || '|' ||
                 row_number() OVER (PARTITION BY CAST(pickup_datetime AS DATE)
                                    ORDER BY pickup_datetime, pu_location_id, do_location_id, trip_distance, duration_min) AS trip_id,
               strftime(pickup_datetime, '%Y-%m-%dT%H:%M:%S') AS pickup_datetime,
               CAST(pickup_datetime AS DATE) AS day,
               {", ".join(FEATURES)}, duration_min, is_cbd_trip
        FROM features
        WHERE pickup_datetime >= TIMESTAMP '{first_day}' AND pickup_datetime < TIMESTAMP '{last_day}' + INTERVAL 1 DAY
    """)


def write(con, out):
    days_dir, labels_dir = Path(out) / "days", Path(out) / "labels"
    days_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)
    summary = {}
    for (day,) in con.execute("SELECT DISTINCT day FROM replay ORDER BY 1").fetchall():
        cols = ["trip_id", "pickup_datetime"] + FEATURES
        rows = con.execute(f"SELECT {', '.join(cols)} FROM replay WHERE day = ? ORDER BY trip_id", [day]).fetchall()
        with gzip.open(days_dir / f"{day.isoformat()}.jsonl.gz", "wt", encoding="utf-8", compresslevel=9) as fh:
            for r in rows:
                rec = dict(zip(cols, r))
                # NULL pair history (no earlier trips) stays null: the model treats it as missing
                fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
        con.execute(f"""COPY (SELECT trip_id, duration_min, pu_borough, is_rush_hour, is_airport_trip, is_cbd_trip
                              FROM replay WHERE day = '{day.isoformat()}' ORDER BY trip_id)
                        TO '{labels_dir / f"{day.isoformat()}.parquet"}' (FORMAT parquet)""")
        summary[day.isoformat()] = len(rows)
    (Path(out) / "summary.json").write_text(json.dumps({"rows_per_day": summary, "days": len(summary),
                                                        "rows": sum(summary.values())}, indent=1) + "\n", encoding="utf-8")
    return summary


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--raw", default="data/raw", help="TLC files of make local-data")
    p.add_argument("--zones", default=None, help="default: <raw>/taxi_zone_lookup.csv")
    p.add_argument("--jobs", default="jobs",
                   help="folder with Topic 4's complete features.py")
    p.add_argument("--out", default="data/replay")
    p.add_argument("--from", dest="first", default="2024-12-01")
    p.add_argument("--to", dest="last", default="2025-01-31")
    a = p.parse_args(argv)
    f = topic4_features(a.jobs)
    con = duckdb.connect()
    build(con, f, a.raw, a.zones or str(Path(a.raw) / "taxi_zone_lookup.csv"), a.first, a.last)
    summary = write(con, a.out)
    counts = sorted(summary.values())
    print(f"{len(summary)} day files in {a.out}/days; trips per day: min {counts[0]}, median {counts[len(counts) // 2]}, "
          f"max {counts[-1]}; 2024-12-24: {summary.get('2024-12-24')}")


if __name__ == "__main__":
    main()
