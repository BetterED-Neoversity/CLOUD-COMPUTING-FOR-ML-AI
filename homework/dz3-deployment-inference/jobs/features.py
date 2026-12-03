"""Features job of homework 2: curated trips -> features/ with a time split and train_stats.json.

Runs the same way in three places:
    SageMaker Processing (ScriptProcessor uploads this file, image tlc-prep:processing by digest)
    docker run with the folders mounted at /opt/ml/processing/...   (make local-features)
    python jobs/features.py --input-dir data/processing/input --output-dir data/processing/output

Inputs under --input-dir, one of two sources:
    manifests/**/*.json                 dataset version manifests of Topic 3, and
    curated/<dataset_version>/...       the Parquet of each manifest, partitioned year=/month=
  or (the pipeline of Topic 7)
    --trainset <file>                   its training-set manifest: months and the dates of each role, and
    --validated-dir <dir>               the validated files under their keys without «validated/green/»
    zones/taxi_zone_lookup.csv          the TLC zone lookup (or --zones <file>)
Output under --output-dir (one folder, uploaded to features/<features_version>/):
    train/, valid/, test/               Parquet; test rows carry baseline_speed_mph and baseline_distance,
                                        the naive baseline from the history before the test window,
                                        for the evaluation job
    _schema.json, features_manifest.json, train_stats.json
"""
import argparse
import datetime as dt
import glob
import json
import os
import sys

import duckdb

AIRPORT_ZONES = (1, 132, 138)  # EWR, JFK, LaGuardia
QUANTILES = (0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99)


def log(event, **fields):
    print(json.dumps({"job": "features", "event": event, **fields}, default=str, ensure_ascii=False), flush=True)


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="features.py")
    p.add_argument("--input-dir", default="/opt/ml/processing/input")
    p.add_argument("--output-dir", "--out", dest="output_dir", default="/opt/ml/processing/output/features")
    p.add_argument("--features-version", default=None, help="default: trainset_id of --trainset")
    p.add_argument("--trainset", default=None, help="training-set manifest of Topic 7 instead of dataset manifests")
    p.add_argument("--validated-dir", default="/opt/ml/processing/input/validated")
    p.add_argument("--zones", default=None, help="default: <input-dir>/zones/taxi_zone_lookup.csv")
    p.add_argument("--train-from", default="2024-10-01")
    p.add_argument("--train-to", default="2024-11-30")
    p.add_argument("--valid-from", default="2024-12-01")
    p.add_argument("--valid-to", default="2024-12-31")
    p.add_argument("--test-from", default="2025-01-01")
    p.add_argument("--test-to", default="2025-01-24")
    p.add_argument("--holdout-from", default="2025-01-25",
                   help="rows of the replay holdout of Topic 6 are dropped first: from this day …; "
                        "«none» keeps every day (the pipeline of Topic 7 runs after the replay, so its valid and test windows may use them)")
    p.add_argument("--holdout-to", default="2025-01-31", help="… to this day, inclusive")
    p.add_argument("--min-pair-trips", type=int, default=3,
                   help="a pair-hour or pair median needs at least this many past trips")
    p.add_argument("--manifest-ref", action="append", default=[],
                   help='JSON {"dataset_version", "key", "version_id"} of one manifest: where it lies in S3; once per manifest')
    return p.parse_args(argv)


def read_manifests(input_dir):
    manifests = []
    for path in sorted(glob.glob(os.path.join(input_dir, "manifests", "**", "*.json"), recursive=True)):
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        m["_file"] = os.path.basename(path)
        manifests.append(m)
    if not manifests:
        sys.exit(f"no dataset manifest in {input_dir}/manifests: the job reads curated/ only through manifests")
    return manifests


def sources(a):
    """Parquet files and the references of the data: from the trainset manifest or the dataset manifests."""
    if a.trainset:
        with open(a.trainset, encoding="utf-8") as f:
            ts = json.load(f)
        for role in ("train", "valid", "test"):
            setattr(a, f"{role}_from", ts["roles"][role]["from"])
            setattr(a, f"{role}_to", ts["roles"][role]["to"])
        months = {m["month"]: m for r in ts["roles"].values() for m in r["months"]}
        files = []
        for month in sorted(months):
            path = os.path.join(a.validated_dir, months[month]["key"].split("/", 2)[2])  # validated/green/<rest>
            if not os.path.exists(path):
                sys.exit(f"trainset month {month}: {path} is missing")
            files.append(path)
        refs = [{"trainset_id": ts["trainset_id"], "trainset_key": os.path.basename(a.trainset),
                 "months": [{k: months[m].get(k) for k in ("month", "manifest_key", "manifest_version_id")} for m in sorted(months)]}]
        return files, refs, a.features_version or ts["trainset_id"]
    files, manifests = [], read_manifests(a.input_dir)
    for m in manifests:
        folder = os.path.join(a.input_dir, "curated", m["dataset_version"])
        # every data file: the CTAS of Athena writes Parquet without the .parquet extension
        found = [p for p in glob.glob(os.path.join(folder, "**", "*"), recursive=True)
                 if os.path.isfile(p) and not os.path.basename(p).startswith(("_", "."))]
        if not found:
            sys.exit(f"manifest {m['_file']}: no data files under {folder}")
        files += sorted(found)
    where = {r["dataset_version"]: r for r in map(json.loads, a.manifest_ref)}
    refs = [{"dataset_version": m["dataset_version"],
             "key": where.get(m["dataset_version"], {}).get("key", m["_file"]),
             "version_id": where.get(m["dataset_version"], {}).get("version_id")} for m in manifests]
    if not a.features_version:
        sys.exit("--features-version is required with dataset manifests")
    return files, refs, a.features_version


def load_trips(con, files, holdout_from, holdout_to):
    """Union of the given Parquet files, cleaned for a duration model."""
    # union_by_name: January 2025 (schema v2) has cbd_congestion_fee, 2024 has not
    con.execute(f"CREATE OR REPLACE TEMP VIEW curated AS SELECT * FROM read_parquet({files!r}, hive_partitioning = true, union_by_name = true)")
    has_cbd = "cbd_congestion_fee" in [r[0].lower() for r in con.execute("DESCRIBE curated").fetchall()]
    cbd = "coalesce(cbd_congestion_fee, 0) > 0" if has_cbd else "false"
    if str(holdout_from).lower() in ("", "none"):
        keep = "TRUE"
    else:
        keep = (f"NOT (lpep_pickup_datetime >= TIMESTAMP '{holdout_from}' "
                f"AND lpep_pickup_datetime < TIMESTAMP '{holdout_to}' + INTERVAL 1 DAY)")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE trips AS
        SELECT
            lpep_pickup_datetime                                   AS pickup_datetime,
            CAST(PULocationID AS INTEGER)                          AS pu_location_id,
            CAST(DOLocationID AS INTEGER)                          AS do_location_id,
            trip_distance,
            date_diff('second', lpep_pickup_datetime, lpep_dropoff_datetime) / 60.0 AS duration_min,
            {cbd}                                                  AS is_cbd_trip
        FROM curated
        WHERE {keep}
    """)
    before = con.execute("SELECT count(*) FROM trips").fetchone()[0]
    # label hygiene: the model learns plausible city trips, not meter errors; the metered trip_distance
    # only decides which rows are valid examples here, it is never a feature (known only after the trip)
    con.execute("""
        DELETE FROM trips
        WHERE duration_min NOT BETWEEN 1 AND 180
           OR trip_distance NOT BETWEEN 0.1 AND 100
           OR trip_distance / (duration_min / 60.0) NOT BETWEEN 0.5 AND 80
           OR pu_location_id IS NULL OR do_location_id IS NULL
    """)
    after = con.execute("SELECT count(*) FROM trips").fetchone()[0]
    log("trips_loaded", rows=before, kept=after, dropped=before - after, has_cbd_column=has_cbd)


def add_calendar(con, zones):
    con.execute(f"CREATE OR REPLACE TEMP TABLE zones AS SELECT LocationID AS id, Borough AS borough FROM read_csv_auto('{zones}')")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE base AS
        SELECT t.*,
               coalesce(pz.borough, 'Unknown')                    AS pu_borough,
               coalesce(dz.borough, 'Unknown')                    AS do_borough,
               CAST(hour(pickup_datetime) AS TINYINT)             AS pickup_hour,
               CAST(isodow(pickup_datetime) AS TINYINT)           AS day_of_week,
               isodow(pickup_datetime) >= 6                       AS is_weekend,
               isodow(pickup_datetime) <= 5
                 AND (hour(pickup_datetime) BETWEEN 7 AND 9 OR hour(pickup_datetime) BETWEEN 16 AND 18) AS is_rush_hour,
               pu_location_id IN {AIRPORT_ZONES} OR do_location_id IN {AIRPORT_ZONES} AS is_airport_trip,
               strftime(pickup_datetime, '%Y-%m')                 AS month
        FROM trips t
        LEFT JOIN zones pz ON pz.id = t.pu_location_id
        LEFT JOIN zones dz ON dz.id = t.do_location_id
    """)


def add_pair_history(con, min_pair_trips):
    """Aggregates of the zone pair from the months BEFORE each row's month:
    the median speed of (pickup zone, dropoff zone, hour) and the median distance of (pickup zone, dropoff zone).

    The metered trip_distance of a trip is known only after the trip, so the model never sees it;
    the distance it sees is the pair's typical distance from past trips, known when the trip is ordered.
    Point in time: the aggregate of a row in month M sees only trips with pickup before the first
    day of M. October 2024 has no history, so its values are NULL; the model handles missing values.
    Returns the per-month audit used by the point-in-time test.
    """
    months = [r[0] for r in con.execute("SELECT DISTINCT month FROM base ORDER BY 1").fetchall()]
    con.execute("CREATE OR REPLACE TEMP TABLE pair_speed (month VARCHAR, pu_location_id INTEGER, "
                "do_location_id INTEGER, pickup_hour TINYINT, pair_hour_median_speed DOUBLE, pair_hour_trips BIGINT)")
    con.execute("CREATE OR REPLACE TEMP TABLE pair_distance (month VARCHAR, pu_location_id INTEGER, "
                "do_location_id INTEGER, pair_median_distance DOUBLE, pair_trips BIGINT)")
    audit = []
    for month in months:
        start = f"{month}-01"
        con.execute(f"""
            INSERT INTO pair_speed
            SELECT '{month}', pu_location_id, do_location_id, pickup_hour,
                   median(trip_distance / (duration_min / 60.0)), count(*)
            FROM base
            WHERE pickup_datetime < TIMESTAMP '{start}'
            GROUP BY ALL
            HAVING count(*) >= {min_pair_trips}
        """)
        con.execute(f"""
            INSERT INTO pair_distance
            SELECT '{month}', pu_location_id, do_location_id, median(trip_distance), count(*)
            FROM base
            WHERE pickup_datetime < TIMESTAMP '{start}'
            GROUP BY ALL
            HAVING count(*) >= {min_pair_trips}
        """)
        history_max, = con.execute(f"SELECT max(pickup_datetime) FROM base WHERE pickup_datetime < TIMESTAMP '{start}'").fetchone()
        target_min, = con.execute(f"SELECT min(pickup_datetime) FROM base WHERE month = '{month}'").fetchone()
        audit.append({"month": month, "history_max_pickup": history_max, "target_min_pickup": target_min})
    con.execute("""
        CREATE OR REPLACE TEMP TABLE features AS
        SELECT b.*, s.pair_hour_median_speed, coalesce(s.pair_hour_trips, 0) AS pair_hour_trips,
               d.pair_median_distance, coalesce(d.pair_trips, 0) AS pair_trips
        FROM base b
        LEFT JOIN pair_speed s USING (month, pu_location_id, do_location_id, pickup_hour)
        LEFT JOIN pair_distance d USING (month, pu_location_id, do_location_id)
    """)
    return audit


def split(con, a):
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE features_split AS
        SELECT *,
               CASE WHEN pickup_datetime >= TIMESTAMP '{a.train_from}' AND pickup_datetime < TIMESTAMP '{a.train_to}' + INTERVAL 1 DAY THEN 'train'
                    WHEN pickup_datetime >= TIMESTAMP '{a.valid_from}' AND pickup_datetime < TIMESTAMP '{a.valid_to}' + INTERVAL 1 DAY THEN 'valid'
                    WHEN pickup_datetime >= TIMESTAMP '{a.test_from}'  AND pickup_datetime < TIMESTAMP '{a.test_to}'  + INTERVAL 1 DAY THEN 'test'
               END AS split
        FROM features
    """)
    # the naive baseline of the evaluation job, from all trips before the test window (point in time):
    # the pair's past median distance / the past median speed of the pair and hour
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE history AS
        SELECT pu_location_id, do_location_id, pickup_hour, trip_distance, trip_distance / (duration_min / 60.0) AS speed
        FROM features_split WHERE pickup_datetime < TIMESTAMP '{a.test_from}'
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE features_split AS
        SELECT f.*,
               CASE WHEN f.split = 'test' THEN coalesce(p.s, h.s, (SELECT median(speed) FROM history)) END AS baseline_speed_mph,
               CASE WHEN f.split = 'test' THEN coalesce(d.d, (SELECT median(trip_distance) FROM history)) END AS baseline_distance
        FROM features_split f
        LEFT JOIN (SELECT pu_location_id, do_location_id, pickup_hour, median(speed) AS s FROM history GROUP BY ALL) p
          USING (pu_location_id, do_location_id, pickup_hour)
        LEFT JOIN (SELECT pickup_hour, median(speed) AS s FROM history GROUP BY ALL) h USING (pickup_hour)
        LEFT JOIN (SELECT pu_location_id, do_location_id, median(trip_distance) AS d FROM history GROUP BY ALL) d
          USING (pu_location_id, do_location_id)
    """)
    outside = con.execute("SELECT count(*) FROM features_split WHERE split IS NULL").fetchone()[0]
    con.execute("DELETE FROM features_split WHERE split IS NULL")
    counts = dict(con.execute("SELECT split, count(*) FROM features_split GROUP BY 1").fetchall())
    log("split", outside_windows=outside, **counts)
    return counts


def write_parquet(con, out):
    for name in ("train", "valid", "test"):
        os.makedirs(os.path.join(out, name), exist_ok=True)
        con.execute(f"""
            COPY (SELECT * EXCLUDE (split, month) FROM features_split WHERE split = '{name}' ORDER BY pickup_datetime)
            TO '{os.path.join(out, name, 'part-0.parquet')}' (FORMAT parquet, COMPRESSION zstd)
        """)
    schema = [{"name": n, "type": t} for n, t, *_ in con.execute("DESCRIBE SELECT * EXCLUDE (split, month) FROM features_split").fetchall()]
    with open(os.path.join(out, "_schema.json"), "w", encoding="utf-8") as f:
        json.dump({"columns": schema, "target": "duration_min"}, f, indent=2)


def train_stats(con, a):
    numeric = {}
    for col in ("pair_median_distance", "duration_min", "pickup_hour", "pair_hour_median_speed"):
        qs = ", ".join(f"quantile_cont({col}, {q})" for q in QUANTILES)
        row = con.execute(f"SELECT {qs}, avg({col}), stddev_samp({col}), avg(CASE WHEN {col} IS NULL THEN 1 ELSE 0 END) "
                          f"FROM features_split WHERE split = 'train'").fetchone()
        keys = [f"q{int(q * 100):02d}" for q in QUANTILES] + ["mean", "std", "null_share"]
        numeric[col] = {k: (None if v is None else round(float(v), 6)) for k, v in zip(keys, row)}
    categorical = {}
    for col in ("pu_borough", "do_borough", "pickup_hour", "day_of_week", "is_airport_trip", "is_rush_hour"):
        rows = con.execute(f"SELECT CAST({col} AS VARCHAR), count(*) / sum(count(*)) OVER () FROM features_split "
                           f"WHERE split = 'train' GROUP BY 1 ORDER BY 1").fetchall()
        categorical[col] = {k: round(float(v), 6) for k, v in rows}
    rows, = con.execute("SELECT count(*) FROM features_split WHERE split = 'train'").fetchone()
    return {"schema_version": "1", "window": {"from": a.train_from, "to": a.train_to}, "rows": rows,
            "numeric": numeric, "categorical": categorical}


def main(argv=None):
    a = parse_args(argv)
    out = a.output_dir
    os.makedirs(out, exist_ok=True)
    con = duckdb.connect()
    files, refs, a.features_version = sources(a)
    load_trips(con, files, a.holdout_from, a.holdout_to)
    add_calendar(con, a.zones or os.path.join(a.input_dir, "zones", "taxi_zone_lookup.csv"))
    audit = add_pair_history(con, a.min_pair_trips)
    counts = split(con, a)
    write_parquet(con, out)
    stats = train_stats(con, a)
    stats.update(features_version=a.features_version, dataset_manifest=refs,
                 created_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    with open(os.path.join(out, "train_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, ensure_ascii=False)
    manifest = {
        "features_version": a.features_version,
        "dataset_manifest": refs,
        "windows": {k: getattr(a, k) for k in ("train_from", "train_to", "valid_from", "valid_to", "test_from", "test_to", "holdout_from", "holdout_to")},
        "rows": counts,
        "point_in_time": audit,
        "created_at": stats["created_at"],
    }
    with open(os.path.join(out, "features_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, default=str)
    log("done", output=out, **counts)


if __name__ == "__main__":
    main()
