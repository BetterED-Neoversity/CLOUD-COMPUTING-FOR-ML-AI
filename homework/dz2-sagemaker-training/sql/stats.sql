-- Dataset-level statistics for the dataset manifest: the seed of the drift baseline (Topic 8).
-- name: quantiles
SELECT
  count(*) AS rows,
  approx_percentile(trip_distance, ARRAY[0.05, 0.5, 0.95]) AS trip_distance_q05_q50_q95,
  approx_percentile(duration_min, ARRAY[0.05, 0.5, 0.95]) AS duration_min_q05_q50_q95,
  avg(CASE WHEN passenger_count IS NULL THEN 1.0 ELSE 0.0 END) AS passenger_count_null_share
FROM {database}.curated_green;
-- name: payment_type_share
SELECT coalesce(CAST(payment_type AS varchar), 'null') AS payment_type, count(*) * 1.0 / sum(count(*)) OVER () AS share
FROM {database}.curated_green
GROUP BY 1
ORDER BY 1;
