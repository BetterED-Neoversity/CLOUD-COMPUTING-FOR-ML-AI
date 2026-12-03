-- Quality of the served predictions on delayed labels (homework 4, step 6).
-- The prediction log of Topic 6 joined with the validated Green trips of Topic 3 by trip_id
-- (<pickup ISO time>|<PULocationID>|<DOLocationID>|<row>): time and zones identify the TLC
-- row, a time and zones shared by two trips are dropped. MAE and bias (prediction - actual,
-- minutes) by day, model version and CBD.
-- `make quality-sql FROM=2025-01-01 TO=2025-02-01` fills the placeholders in braces and runs it in
-- the workgroup of Topic 3 (scan limit 1 GiB). The same text runs in DuckDB in the tests.
WITH log AS (
  SELECT CAST(replace(split_part(trip_id, '|', 1), 'T', ' ') AS TIMESTAMP) AS pickup_datetime,
         CAST(split_part(trip_id, '|', 2) AS INTEGER) AS pu_location_id,
         CAST(split_part(trip_id, '|', 3) AS INTEGER) AS do_location_id,
         model_version,
         prediction
  FROM "${database}"."${log_table}"
),
trips AS (
  SELECT lpep_pickup_datetime AS pickup_datetime,
         PULocationID AS pu_location_id,
         DOLocationID AS do_location_id,
         date_diff('second', lpep_pickup_datetime, lpep_dropoff_datetime) / 60.0 AS duration_min,
         count(*) OVER (PARTITION BY lpep_pickup_datetime, PULocationID, DOLocationID) AS same_key
  FROM "${database}"."${trips_table}"
  WHERE lpep_pickup_datetime >= TIMESTAMP '${from} 00:00:00' AND lpep_pickup_datetime < TIMESTAMP '${to} 00:00:00'
),
joined AS (
  SELECT l.pickup_datetime, l.pu_location_id, l.do_location_id, l.model_version, t.duration_min,
         CASE WHEN l.pu_location_id IN (${cbd_zones}) OR l.do_location_id IN (${cbd_zones}) THEN 'CBD' ELSE 'not CBD' END AS cbd,
         l.prediction - t.duration_min AS error
  FROM log l
  JOIN trips t
    ON l.pickup_datetime = t.pickup_datetime
   AND l.pu_location_id = t.pu_location_id
   AND l.do_location_id = t.do_location_id
  WHERE t.duration_min BETWEEN 1 AND 180 AND t.same_key = 1
)
SELECT CAST(date_trunc('day', pickup_datetime) AS DATE) AS day,
       model_version,
       cbd,
       count(*) AS n,
       round(avg(abs(error)), 3) AS mae,
       round(avg(error), 3) AS bias
FROM joined
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3
