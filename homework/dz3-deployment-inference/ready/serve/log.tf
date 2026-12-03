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

resource "aws_cloudwatch_query_definition" "front_p95" {
  name            = "${local.p}-serve-front-p95"
  log_group_names = [aws_cloudwatch_log_group.front.name]
  query_string    = <<-EOT
    fields @timestamp, model_version, latency_ms, request_id
    | filter message = "prediction" or message = "endpoint_error"
    | stats pct(latency_ms, 95) as p95_ms, pct(latency_ms, 50) as p50_ms, count_distinct(request_id) as requests,
            sum(strcontains(message, "endpoint_error")) as errors by model_version
  EOT
}

resource "aws_cloudwatch_query_definition" "endpoint_errors" {
  name            = "${local.p}-serve-endpoint-errors"
  log_group_names = ["/aws/sagemaker/Endpoints/${local.endpoint_name}"]
  query_string    = <<-EOT
    fields @timestamp, @logStream, @message
    | filter @message like /(?i)(error|traceback|exception)/
    | stats count(*) as lines, earliest(@message) as first_line by @logStream
    | sort lines desc
  EOT
}
