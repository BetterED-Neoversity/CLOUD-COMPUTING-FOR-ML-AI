-- Dataset-level rule of homework 2: one query over the whole version, not one row.
-- In Athena {table} is the Glue table of curated/ (tlc_lake.<table>); in the test it is a DuckDB view.
-- A month fails when more than 5% of its trips have zero or negative distance, or when it has
-- less than half the rows of the median month (a truncated file).
-- Contract of the query (tests/test_dataset_rule.py relies on it): columns year, month first and
-- failed (boolean) last; the median written as approx_percentile(rows, 0.5) (Athena/Trino; the test
-- swaps it for DuckDB's quantile_cont); the table as {table}: in Athena <prefix with _>_lake.curated_green.
WITH by_month AS (
  SELECT year, month, count(*) AS rows,
         avg(CASE WHEN trip_distance <= 0 THEN 1.0 ELSE 0.0 END) AS zero_distance_share
  FROM {table}
  GROUP BY year, month
)
SELECT year, month, rows, zero_distance_share,
       zero_distance_share > 0.05 OR rows < 0.5 * (SELECT approx_percentile(rows, 0.5) FROM by_month) AS failed
FROM by_month
ORDER BY year, month
