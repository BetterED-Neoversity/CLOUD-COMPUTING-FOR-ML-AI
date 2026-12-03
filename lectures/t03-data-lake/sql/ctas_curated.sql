-- CTAS: validated/ -> curated/ as Parquet partitioned by year and month.
-- `make curate` fills {database}, {location} (a new, empty prefix every time:
-- curated data is never overwritten, a new version gets a new prefix), {months_filter}
-- (the partitions of MONTHS, default October-December 2024) and {v2_columns}
-- (cbd_congestion_fee for months of schema v2, January 2025 on; empty otherwise).
-- Athena writes at most 100 partitions per CTAS; three months are three partitions.
CREATE TABLE {database}.curated_green
WITH (
  format = 'PARQUET',
  write_compression = 'ZSTD',
  external_location = '{location}',
  -- TODO: partition the table by year and month (the partition columns come last in the SELECT; the comma above already separates it)
) AS
SELECT
  -- the original TLC names, lower-case: Topic 4 reads them
  vendorid,
  lpep_pickup_datetime,
  lpep_dropoff_datetime,
  store_and_fwd_flag,
  ratecodeid,
  pulocationid,
  dolocationid,
  passenger_count,
  trip_distance,
  fare_amount,
  extra,
  mta_tax,
  tip_amount,
  tolls_amount,
  improvement_surcharge,
  total_amount,
  payment_type,
  trip_type,
  congestion_surcharge,
  {v2_columns}
  -- TODO: the target of the course, trip duration in minutes, as duration_min (date_diff in seconds / 60.0)
  year,
  month
FROM {database}.validated_green
-- ehail_fee is empty in every row (Topic 1 profile), so it does not go to curated.
WHERE {months_filter}
