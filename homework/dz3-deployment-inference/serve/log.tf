# The prediction log as data: the front writes one JSON-lines object per request under
# predictions/green/dt=<YYYY-MM-DD>/, and this table reads it in the Athena database of Topic 3.
# Partition projection: no crawler and no MSCK REPAIR, the dates are computed from the query.

resource "aws_glue_catalog_table" "prediction_log" {
  name          = local.log_table
  database_name = local.database
  description   = "Prediction log of ${local.front_name} (Topic 6): one row per answered trip."
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    "classification"              = "json"
    "projection.enabled"          = "true"
    "projection.dt.type"          = "date"
    "projection.dt.format"        = "yyyy-MM-dd"
    "projection.dt.range"         = "2024-01-01,NOW"
    "projection.dt.interval"      = "1"
    "projection.dt.interval.unit" = "DAYS"
    "storage.location.template"   = "s3://${local.data_bucket}/${local.log_prefix}dt=$${dt}/"
  }

  partition_keys {
    name = "dt"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${local.data_bucket}/${local.log_prefix}"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
      parameters = {
        "ignore.malformed.json" = "true"
      }
    }

    dynamic "columns" {
      for_each = [
        ["request_id", "string"], ["time", "string"], ["model_package_arn", "string"], ["model_version", "string"],
        ["model_sha256", "string"], ["variant", "string"], ["trip_id", "string"], ["feature_hash", "string"],
        ["prediction", "double"], ["latency_ms", "double"], ["instances_in_request", "int"], ["source", "string"],
      ]
      content {
        name = columns.value[0]
        type = columns.value[1]
      }
    }
  }
}

# TODO(B): two aws_cloudwatch_query_definition (Logs Insights) — "<prefix>-serve-front-p95": p95 of latency_ms and the number of errors by model_version in the front's log group; "<prefix>-serve-endpoint-errors": lines with Error or Traceback in /aws/sagemaker/Endpoints/<endpoint>
