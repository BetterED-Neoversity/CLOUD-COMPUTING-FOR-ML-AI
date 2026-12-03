# CUR 2.0 through Data Exports: Parquet into logs/cur/, refreshed every time the
# billing data is refreshed (at least once a day), with resource IDs and tags.
# Data Exports lives in us-east-1 whatever the region of the bucket. One export of the
# account is enough: in the course account the platform owns it (manage_account_level = false).

# TODO(B): aws_bcmdataexports_export.cur2 with count = local.account_level, named "${local.p}-cur2": Parquet, SYNCHRONOUS, INCLUDE_RESOURCES = TRUE, prefix cur.
