# What later topics read from this stack (README: «Що далі використовують наступні теми»).
# Topic 10 / homework 5 attaches a guardrail to the API, logs the data events of the
# knowledge base in its own trail and estimates the cost of the service.

output "knowledge_base" {
  value = {
    id             = aws_bedrockagent_knowledge_base.rag.id
    arn            = aws_bedrockagent_knowledge_base.rag.arn
    name           = aws_bedrockagent_knowledge_base.rag.name
    data_source_id = aws_bedrockagent_data_source.docs.data_source_id
    docs_uri       = "s3://${local.data_bucket}/${var.docs_prefix}"
    log_group      = try(aws_cloudwatch_log_group.kb[0].name, null)
  }
}

output "vectors" {
  value = {
    bucket    = aws_s3vectors_vector_bucket.rag.vector_bucket_name
    index     = aws_s3vectors_index.docs.index_name
    index_arn = aws_s3vectors_index.docs.index_arn
  }
}

output "api" {
  value = {
    function_name = aws_lambda_function.api.function_name
    function_arn  = aws_lambda_function.api.arn
    function_url  = aws_lambda_function_url.api.function_url
    role_arn      = aws_iam_role.api.arn
    log_group     = aws_cloudwatch_log_group.api.name
  }
}

output "sync" {
  value = {
    function_name = aws_lambda_function.sync.function_name
    queue_url     = aws_sqs_queue.sync.id
    dlq_url       = aws_sqs_queue.sync_dlq.id
    rule_name     = aws_cloudwatch_event_rule.docs.name
    log_group     = aws_cloudwatch_log_group.sync.name
  }
}

output "llm" {
  value = {
    profile_arn  = aws_bedrock_inference_profile.llm.arn
    profile_name = aws_bedrock_inference_profile.llm.name
    copied_from  = local.llm_source_arn
    model_arns   = local.llm_model_arns
  }
}

output "observability" {
  value = {
    invocation_log_group = local.invocation_log_group
    metric_namespace     = local.metric_ns
    alarms               = [aws_cloudwatch_metric_alarm.throttles.alarm_name, aws_cloudwatch_metric_alarm.daily_cost.alarm_name]
  }
}

# Every IAM policy of the stack as JSON, for the tests and IAM Access Analyzer.
output "policy_documents" {
  value = {
    "bedrock-kb-trust"       = aws_iam_role.kb.assume_role_policy
    "bedrock-kb-access"      = aws_iam_role_policy.kb.policy
    "lambda-rag-access"      = aws_iam_role_policy.api.policy
    "lambda-rag-sync-access" = aws_iam_role_policy.sync.policy
    "sqs-from-eventbridge"   = aws_sqs_queue_policy.sync.policy
  }
}
