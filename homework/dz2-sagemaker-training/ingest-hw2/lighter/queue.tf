# Homework 2, lighter level: copy over ingest/queue.tf (make ingest-hw2-start LEVEL=lighter) and write the TODO blocks.
# S3 -> SQS: the queue buffers the events, gives retries and keeps a broken file
# away from the others. Homework 2 returns to five settings of this file and lambda.tf:
# visibility timeout, redrive policy, queue policy, partial batch response, MaximumConcurrency.

resource "aws_sqs_queue" "dlq" {
  name                      = local.dlq_name
  message_retention_seconds = 1209600 # 14 days, the maximum: time to read the reason
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "ingest" {
  name                      = local.queue_name
  message_retention_seconds = 345600 # 4 days, the default
  receive_wait_time_seconds = 20     # long polling
  sqs_managed_sse_enabled   = true

  # TODO(A): visibility timeout of at least 6 × the function timeout

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

# Only the main queue may move messages into the DLQ.
resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id
  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.ingest.arn]
  })
}

# Who may send into the queue: S3, for this bucket of this account only.
resource "aws_sqs_queue_policy" "ingest" {
  queue_url = aws_sqs_queue.ingest.id
  policy = templatefile("${path.module}/policies/sqs-from-s3.json.tftpl", {
    queue_arn  = aws_sqs_queue.ingest.arn
    bucket_arn = local.data_bucket_arn
    account_id = local.account_id
  })
}
