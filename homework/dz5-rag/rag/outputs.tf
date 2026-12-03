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

output "llm" {
  value = {
    profile_arn  = aws_bedrock_inference_profile.llm.arn
    profile_name = aws_bedrock_inference_profile.llm.name
    copied_from  = local.llm_source_arn
    model_arns   = local.llm_model_arns
  }
}

# Every IAM policy of the stack as JSON, for review and IAM Access Analyzer.
output "policy_documents" {
  value = {
    "bedrock-kb-trust"  = aws_iam_role.kb.assume_role_policy
    "bedrock-kb-access" = aws_iam_role_policy.kb.policy
    "lambda-rag-access" = aws_iam_role_policy.api.policy
  }
}
