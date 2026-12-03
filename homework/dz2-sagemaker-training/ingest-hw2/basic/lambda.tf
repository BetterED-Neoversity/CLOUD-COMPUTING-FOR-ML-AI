# Homework 2, basic level: copy over ingest/lambda.tf (make ingest-hw2-start LEVEL=basic) and write the TODO blocks.
# The validator: image target lambda of tlc-prep (Topic 2), the module
# tlc_prep.validator instead of the image's default command.

resource "aws_cloudwatch_log_group" "validator" {
  count             = var.create_log_group ? 1 : 0
  name              = local.log_group
  retention_in_days = var.log_retention_days
  tags = {
    component = "observability"
  }
}

resource "aws_lambda_function" "validator" {
  function_name = local.function_name
  role          = local.validator_role_arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  architectures = ["x86_64"]
  memory_size   = var.function_memory_mb
  timeout       = var.function_timeout_s

  image_config {
    command = ["tlc_prep.validator.handler"]
  }

  # Every record is JSON, the system ones too: REPORT becomes type = "platform.report".
  logging_config {
    log_format            = "JSON"
    log_group             = local.log_group
    application_log_level = "INFO"
    system_log_level      = "INFO"
  }

  environment {
    variables = {
      DATA_BUCKET    = local.data_bucket
      SCHEMA_VERSION = var.schema_version
      RULES_COMMIT   = var.rules_commit
    }
  }

  depends_on = [
    aws_iam_role_policy.validator_ingest,
    aws_cloudwatch_log_group.validator,
  ]
}

resource "aws_lambda_event_source_mapping" "ingest" {
  event_source_arn = aws_sqs_queue.ingest.arn
  function_name    = aws_lambda_function.validator.arn
  batch_size       = var.batch_size

  # TODO(B): partial batch response: only the failed messages return to the queue

  # TODO(A): MaximumConcurrency (2-1000), below the concurrency quota of the account
}
