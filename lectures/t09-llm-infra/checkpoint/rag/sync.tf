# Keeping the index in step with docs/: EventBridge rule -> SQS (batching window) ->
# Lambda rag-sync -> StartIngestionJob.
#
# The bucket data has exactly one notification configuration, in the stack ingest of
# Topic 3, with eventbridge = true. This stack never adds a second
# aws_s3_bucket_notification: it would replace the first one and break the validator.

resource "aws_sqs_queue" "sync_dlq" {
  name                      = local.sync_dlq
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "sync" {
  name = local.sync_queue
  # At least 6 × the function timeout (30 s).
  visibility_timeout_seconds = 180
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.sync_dlq.arn
    maxReceiveCount     = var.sync_max_receive_count
  })
}

resource "aws_cloudwatch_event_rule" "docs" {
  name        = local.docs_rule
  description = "Documents created or deleted under docs/ of the bucket data: re-sync the knowledge base."

  # >>> TODO(1): the event pattern: source aws.s3, detail-type Object Created and Object Deleted, the bucket data, keys that start with var.docs_prefix.
  # starter: event_pattern = jsonencode({ source = ["aws.s3"] })
  event_pattern = jsonencode({
    source        = ["aws.s3"]
    "detail-type" = ["Object Created", "Object Deleted"]
    detail = {
      bucket = { name = [local.data_bucket] }
      object = { key = [{ prefix = var.docs_prefix }] }
    }
  })
  # <<< TODO

  lifecycle {
    precondition {
      condition     = try(local.ingest.manifests.eventbridge, false)
      error_message = "The bucket data does not send events to EventBridge: apply the stack ingest of Topic 3 (its single notification has eventbridge = true) first."
    }
  }
}

resource "aws_cloudwatch_event_target" "docs_to_queue" {
  rule = aws_cloudwatch_event_rule.docs.name
  arn  = aws_sqs_queue.sync.arn
}

resource "aws_sqs_queue_policy" "sync" {
  queue_url = aws_sqs_queue.sync.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "OnlyTheDocsRule"
      Effect    = "Allow"
      Principal = { Service = "events.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = aws_sqs_queue.sync.arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_cloudwatch_event_rule.docs.arn } }
    }]
  })
}

resource "aws_cloudwatch_log_group" "sync" {
  name              = "/aws/lambda/${local.sync_function}"
  retention_in_days = var.log_retention_days
  tags = {
    component = "observability"
  }
}

resource "aws_lambda_function" "sync" {
  function_name = local.sync_function
  role          = aws_iam_role.sync.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  architectures = ["x86_64"]
  timeout       = 30
  memory_size   = 256

  image_config {
    command = ["tlc_prep.kb_sync.handler"]
  }

  environment {
    variables = {
      KB_ID          = aws_bedrockagent_knowledge_base.rag.id
      DATA_SOURCE_ID = aws_bedrockagent_data_source.docs.data_source_id
    }
  }

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.sync.name
  }
}

resource "aws_lambda_event_source_mapping" "sync" {
  event_source_arn = aws_sqs_queue.sync.arn
  function_name    = aws_lambda_function.sync.arn
  # One ingestion job for everything that arrived within the window, not one per file:
  # a knowledge base runs one ingestion job at a time.
  batch_size                         = 100
  maximum_batching_window_in_seconds = var.sync_batching_window_s
  function_response_types            = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 2
  }
}
