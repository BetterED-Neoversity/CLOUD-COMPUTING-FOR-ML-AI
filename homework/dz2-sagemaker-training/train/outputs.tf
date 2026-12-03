output "data_bucket" {
  value = local.data_bucket
}

output "models_bucket" {
  value = local.models_bucket
}

output "job_role_arn" {
  value = local.job_role_arn
}

output "ecr_repository_url" {
  value = data.terraform_remote_state.core.outputs.ecr_repository_url
}

output "validator_log_group" {
  value = local.validator_log_group
}

output "query_validator_name" {
  value = aws_cloudwatch_query_definition.validator_rejections.name
}

output "query_jobs_name" {
  value = aws_cloudwatch_query_definition.job_errors_duration.name
}

output "name_prefix" {
  value = var.name_prefix
}

# Every policy of the stack as JSON, for IAM Access Analyzer.
output "policy_documents" {
  value = {
    "sagemaker-job-hw2" = templatefile("${path.module}/policies/job-hw2.json.tftpl", local.policy_vars)
  }
}
