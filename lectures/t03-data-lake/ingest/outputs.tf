# What later topics read from this stack (README: «Що далі використовують наступні теми»).

output "data_bucket" {
  value = local.data_bucket
}

output "queue" {
  value = {
    url      = aws_sqs_queue.ingest.id
    arn      = aws_sqs_queue.ingest.arn
    name     = aws_sqs_queue.ingest.name
    dlq_url  = aws_sqs_queue.dlq.id
    dlq_arn  = aws_sqs_queue.dlq.arn
    dlq_name = aws_sqs_queue.dlq.name
  }
}

output "validator" {
  value = {
    function_name = aws_lambda_function.validator.function_name
    function_arn  = aws_lambda_function.validator.arn
    log_group     = local.log_group
    image_uri     = aws_lambda_function.validator.image_uri
  }
}

output "alerts" {
  value = {
    topic_arn  = aws_sns_topic.alerts.arn
    alarm_name = aws_cloudwatch_metric_alarm.dlq_not_empty.alarm_name
  }
}

output "athena" {
  value = {
    workgroup = aws_athena_workgroup.lake.name
    database  = aws_glue_catalog_database.lake.name
    tables = {
      validated_green = aws_glue_catalog_table.validated_green.name
      green_csv       = aws_glue_catalog_table.green_csv.name
    }
  }
}

# Topic 7 triggers its pipeline on Object Created under this prefix (EventBridge),
# Topic 4 reads curated/ through the dataset manifests.
output "manifests" {
  value = {
    monthly_prefix = local.manifests_prefix
    dataset_prefix = local.dataset_manifests_prefix
    eventbridge    = aws_s3_bucket_notification.data.eventbridge
  }
}

# Every policy of the stack as JSON, for IAM Access Analyzer.
output "policy_documents" {
  value = {
    "sqs-from-s3"      = aws_sqs_queue_policy.ingest.policy
    "validator-ingest" = aws_iam_role_policy.validator_ingest.policy
  }
}
