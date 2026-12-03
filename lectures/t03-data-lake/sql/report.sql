-- One question, three tables: average distance and duration of December trips by pickup zone.
-- `make report` runs each block in Athena and reads DataScannedInBytes.
-- name: csv
SELECT pulocationid, count(*) AS trips, avg(trip_distance) AS avg_distance
FROM {database}.green_csv
WHERE lpep_pickup_datetime >= TIMESTAMP '2024-12-01 00:00:00' AND lpep_pickup_datetime < TIMESTAMP '2025-01-01 00:00:00'
GROUP BY 1;
-- name: curated
-- December through functions of the pickup time, not through the partition columns:
-- Athena cannot skip partitions or row groups for it and reads the columns of every month.
SELECT pulocationid, count(*) AS trips, avg(trip_distance) AS avg_distance
FROM {database}.curated_green
WHERE year(lpep_pickup_datetime) = 2024 AND month(lpep_pickup_datetime) = 12
GROUP BY 1;
-- name: curated_partition
SELECT pulocationid, count(*) AS trips, avg(trip_distance) AS avg_distance
FROM {database}.curated_green
WHERE year = 2024 AND month = 12
GROUP BY 1;
