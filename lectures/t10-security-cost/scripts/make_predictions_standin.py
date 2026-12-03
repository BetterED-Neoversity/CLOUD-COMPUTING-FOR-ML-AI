"""Build a stand-in predictions.parquet for fairness.ipynb from the public TLC files.

    python scripts/make_predictions_standin.py [--data data] [--out data/predictions.parquet]

Until your evaluation job of Topic 4 has written its predictions.parquet, the notebook needs
a file with the same columns.
This one comes from real trips but not from a real model: two naive predictors fitted on
October–December 2024 and applied to the out-of-time test, 1–24 January 2025.
- y_pred: the median duration of the same pickup zone, dropoff zone and hour (a «candidate»);
- y_baseline: historical median distance divided by historical median speed, both known before pickup.
Metered distance and the actual CBD fee are retained only for post-trip analysis.
Replace it with your own file: `export PREDICTIONS=<path>` before you start Jupyter.
"""
import argparse
import os
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent.parent
TRAIN = ["2024-10", "2024-11", "2024-12"]
TEST_MONTH = "2025-01"

SQL = """
WITH zones AS (
  SELECT "LocationID"::INT AS id, "Borough" AS borough FROM read_csv_auto('{data}/taxi_zone_lookup.csv')
),
train AS (
  SELECT "PULocationID" AS pu, "DOLocationID" AS dol, hour(lpep_pickup_datetime) AS h,
         date_diff('second', lpep_pickup_datetime, lpep_dropoff_datetime) / 60.0 AS minutes, trip_distance
  FROM read_parquet([{train}])
  WHERE lpep_pickup_datetime >= TIMESTAMP '2024-10-01' AND lpep_pickup_datetime < TIMESTAMP '2025-01-01'
    AND lpep_dropoff_datetime < TIMESTAMP '2025-01-01'
),
clean AS (SELECT * FROM train WHERE minutes BETWEEN 1 AND 180 AND trip_distance > 0 AND trip_distance < 100),
by_pair_hour AS (
  SELECT pu, dol, h, median(minutes) AS med_minutes, median(trip_distance / (minutes / 60)) AS med_mph, count(*) AS n
  FROM clean GROUP BY ALL
),
by_pair AS (
  SELECT pu, dol, median(minutes) AS med_minutes, median(trip_distance) AS med_distance
  FROM clean GROUP BY ALL
),
overall AS (
  SELECT median(minutes) AS med_minutes, median(trip_distance / (minutes / 60)) AS med_mph,
         median(trip_distance) AS med_distance
  FROM clean
),
test AS (
  SELECT row_number() OVER (ORDER BY lpep_pickup_datetime, "PULocationID", "DOLocationID") AS rn,
         lpep_pickup_datetime AS pickup_datetime, "PULocationID"::INT AS pu, "DOLocationID"::INT AS dol,
         date_diff('second', lpep_pickup_datetime, lpep_dropoff_datetime) / 60.0 AS y_true,
         trip_distance, coalesce(cbd_congestion_fee, 0) AS cbd_fee
  FROM read_parquet('{data}/green_tripdata_{test_month}.parquet')
  WHERE lpep_pickup_datetime >= TIMESTAMP '2025-01-01' AND lpep_pickup_datetime < TIMESTAMP '2025-01-25'
    AND lpep_dropoff_datetime < TIMESTAMP '2025-01-25'
)
SELECT strftime(t.pickup_datetime, '%Y-%m-%dT%H:%M:%S') || '|' || t.pu || '|' || t.dol || '|' || t.rn AS trip_id,
       t.pickup_datetime,
       t.pu AS pu_location_id, t.dol AS do_location_id,
       coalesce(zp.borough, 'Unknown') AS pu_borough, coalesce(zd.borough, 'Unknown') AS do_borough,
       hour(t.pickup_datetime)::TINYINT AS pickup_hour,
       isodow(t.pickup_datetime)::TINYINT AS day_of_week,
       t.trip_distance,
       p.med_distance AS pair_median_distance,
       (isodow(t.pickup_datetime) <= 5 AND hour(t.pickup_datetime) IN (7, 8, 9, 16, 17, 18)) AS is_rush_hour,
       (t.pu IN (1, 132, 138) OR t.dol IN (1, 132, 138)) AS is_airport_trip,
       (t.cbd_fee > 0) AS is_cbd_trip,
       t.y_true,
       coalesce(ph.med_minutes, p.med_minutes, o.med_minutes) AS y_pred,
       coalesce(p.med_distance, o.med_distance) / coalesce(ph.med_mph, o.med_mph) * 60 AS y_baseline,
       CAST(NULL AS DOUBLE) AS y_previous,
       'standin-median-pair-hour' AS model_training_job
FROM test t
CROSS JOIN overall o
LEFT JOIN by_pair_hour ph ON ph.pu = t.pu AND ph.dol = t.dol AND ph.h = hour(t.pickup_datetime)
LEFT JOIN by_pair p ON p.pu = t.pu AND p.dol = t.dol
LEFT JOIN zones zp ON zp.id = t.pu
LEFT JOIN zones zd ON zd.id = t.dol
WHERE t.y_true BETWEEN 1 AND 180
"""


def build(data, out):
    train = ", ".join(f"'{data}/green_tripdata_{m}.parquet'" for m in TRAIN)
    query = SQL.format(data=data, train=train, test_month=TEST_MONTH)
    duckdb.sql(f"COPY ({query}) TO '{out}' (FORMAT parquet)")
    return duckdb.sql(f"SELECT count(*) FROM read_parquet('{out}')").fetchone()[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", default=str(HERE / "data"))
    parser.add_argument("--out", default=str(HERE / "data" / "predictions.parquet"))
    args = parser.parse_args(argv)
    print(f"{build(args.data, args.out)} trips of 1-24 January 2025 → {os.path.relpath(args.out)}")


if __name__ == "__main__":
    main()
