# Athena reads the lake through the Glue Data Catalog. The workgroup forces its own
# settings on every query: a scan limit and managed query results (kept 24 hours by
# Athena, no results bucket). CTAS and UNLOAD write to explicit locations in data.

resource "aws_athena_workgroup" "lake" {
  name          = local.workgroup
  description   = "Queries of the data lake of Topic 3, with a scan limit."
  force_destroy = true

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = var.athena_bytes_scanned_cutoff

    managed_query_results_configuration {
      enabled = true
    }
  }

  tags = {
    component = "analytics"
  }
}

resource "aws_glue_catalog_database" "lake" {
  name        = local.database
  description = "Tables of the data lake of the course (Topic 3)."
  tags = {
    component = "analytics"
  }
}

locals {
  # Glue types of the contract green v1 (tlc_prep/contracts/green_v1.json)
  green_columns = [
    { name = "vendorid", type = "int" },
    { name = "lpep_pickup_datetime", type = "timestamp" },
    { name = "lpep_dropoff_datetime", type = "timestamp" },
    { name = "store_and_fwd_flag", type = "string" },
    { name = "ratecodeid", type = "bigint" },
    { name = "pulocationid", type = "int" },
    { name = "dolocationid", type = "int" },
    { name = "passenger_count", type = "bigint" },
    { name = "trip_distance", type = "double" },
    { name = "fare_amount", type = "double" },
    { name = "extra", type = "double" },
    { name = "mta_tax", type = "double" },
    { name = "tip_amount", type = "double" },
    { name = "tolls_amount", type = "double" },
    { name = "ehail_fee", type = "double" },
    { name = "improvement_surcharge", type = "double" },
    { name = "total_amount", type = "double" },
    { name = "payment_type", type = "bigint" },
    { name = "trip_type", type = "bigint" },
    { name = "congestion_surcharge", type = "double" },
  ]
}

# validated/green/year=YYYY/month=MM/: partition projection computes the partitions
# from these properties at query time, so nothing is registered after a new month.
resource "aws_glue_catalog_table" "validated_green" {
  name          = "validated_green"
  database_name = aws_glue_catalog_database.lake.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    "classification"            = "parquet"
    "projection.enabled"        = "true"
    "projection.year.type"      = "integer"
    "projection.year.range"     = "2024,2030"
    "projection.month.type"     = "integer"
    "projection.month.range"    = "1,12"
    "projection.month.digits"   = "2"
    "storage.location.template" = "s3://${local.data_bucket}/validated/${local.dataset}/year=$${year}/month=$${month}/"
    "parquet.compression"       = "ZSTD"
    "has_encrypted_data"        = "false"
    "EXTERNAL"                  = "TRUE"
    "projection.year.interval"  = "1"
    "projection.month.interval" = "1"
  }

  partition_keys {
    name = "year"
    type = "int"
  }
  partition_keys {
    name = "month"
    type = "int"
  }

  storage_descriptor {
    location      = "s3://${local.data_bucket}/validated/${local.dataset}/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
    }

    # cbd_congestion_fee: schema v2 (January 2025 on); files of schema v1 read it as NULL
    dynamic "columns" {
      for_each = concat(local.green_columns, [{ name = "cbd_congestion_fee", type = "double" }])
      content {
        name = columns.value.name
        type = columns.value.type
      }
    }
  }
}

# The CSV copy that `make csv-copy` writes with DuckDB from the raw files in data/
# (all rows, before validation), in a row format. Only for the report «scanned
# bytes and $»: the bytes are compared, the results differ from curated.
resource "aws_glue_catalog_table" "green_csv" {
  name          = "green_csv"
  database_name = aws_glue_catalog_database.lake.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    "classification" = "csv"
    "EXTERNAL"       = "TRUE"
  }

  storage_descriptor {
    location      = "s3://${local.data_bucket}/reports/csv/${local.dataset}/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.serde2.lazy.LazySimpleSerDe"
      parameters = {
        "field.delim"          = ","
        "serialization.format" = ","
      }
    }

    dynamic "columns" {
      for_each = local.green_columns
      content {
        name = columns.value.name
        type = columns.value.type
      }
    }
  }
}
