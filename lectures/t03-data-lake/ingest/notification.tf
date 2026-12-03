# The ONLY notification configuration of the bucket data.
# PutBucketNotificationConfiguration replaces the whole configuration every time,
# so a second aws_s3_bucket_notification in another stack would overwrite this one
# and the two would fight forever. Later topics add EventBridge rules instead:
# eventbridge = true sends every event of the bucket to the default event bus.
#
# Notifications are not retroactive: objects that were already in raw/ (December
# from Topic 1) produce no event; `make backfill` re-creates them.

resource "aws_s3_bucket_notification" "data" {
  bucket      = local.data_bucket
  eventbridge = true

  queue {
    id            = "raw-trips-to-ingest"
    queue_arn     = aws_sqs_queue.ingest.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "raw/"
    filter_suffix = ".parquet"
  }

  # S3 checks that it may send to the queue while it saves the configuration.
  depends_on = [aws_sqs_queue_policy.ingest]
}
