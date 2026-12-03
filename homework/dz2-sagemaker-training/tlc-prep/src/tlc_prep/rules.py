"""Row rules of the data contract of Topic 3.

A rule is a DuckDB boolean expression over one row of the file: TRUE means the row
is fine. A row whose expression is FALSE or NULL breaks the rule and goes to
quarantine/ with the names of the rules it broke. {month_start} and {month_end}
are the bounds of the file's month, filled in by the validator:

    TIMESTAMP '2024-12-01 00:00:00' and TIMESTAMP '2025-01-01 00:00:00'

The rules check one row at a time. Checks of the whole dataset (row counts, shares
of categories, duplicates) run in Athena over the table, not here.
"""

ROW_RULES = {
    # Topic 1 found pickups from 2008 in the December 2024 file.
    "pickup_in_file_month": (
        "lpep_pickup_datetime >= {month_start} AND lpep_pickup_datetime < {month_end}"
    ),
    "non_negative_amounts": "fare_amount >= 0 AND total_amount >= 0",
    "positive_distance": "trip_distance > 0",
    "plausible_duration": (
        "date_diff('second', lpep_pickup_datetime, lpep_dropoff_datetime) > 0 "
        "AND date_diff('second', lpep_pickup_datetime, lpep_dropoff_datetime) <= 3 * 3600"
    ),
}

# A file with more broken rows than this share goes to quarantine/ as a whole.
MAX_BAD_SHARE = 0.10
