-- Prediction log of homework 3 in Athena (workgroup and database of Topic 3, table of the stack serve).
-- Partition projection on dt: always filter by dt, so a query reads only the days it needs.

-- 1. How many rows, by day, version and variant (criterion: at least 1 000 rows of replay)
SELECT dt, model_version, variant, source, count(*) AS rows, count(DISTINCT request_id) AS requests,
       approx_percentile(latency_ms, 0.95) AS p95_ms
FROM prediction_log
WHERE dt >= date_format(current_date - interval '7' day, '%Y-%m-%d')
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3, 4;

-- 2. A sample for evidence/predictions_sample.parquet (make sample runs this query and saves the result)
--    The ARN carries the account number, and make mask leaves binary files alone, so the query hides it.
SELECT request_id, time, regexp_replace(model_package_arn, ':[0-9]{12}:', ':111122223333:') AS model_package_arn, model_version, variant, trip_id, feature_hash, prediction, latency_ms, source
FROM prediction_log
WHERE dt >= date_format(current_date - interval '2' day, '%Y-%m-%d') AND source = 'replay'
ORDER BY time
LIMIT 2000;
