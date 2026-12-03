output "mlflow_app_arn" {
  value = local.mlflow_arn
}

output "mlflow_experiment" {
  description = "Your experiment in the MLflow App, in your workspace <prefix>; its artifacts go to mlflow/ of the models bucket."
  value       = local.name["eta"]
}

output "model_package_group" {
  value = {
    name = aws_sagemaker_model_package_group.eta.model_package_group_name
    arn  = aws_sagemaker_model_package_group.eta.arn
  }
}

output "roles" {
  value = {
    trainer    = aws_iam_role.trainer.arn
    approver   = aws_iam_role.approver.arn
    mlflow_app = local.own_app ? aws_iam_role.mlflow_app[0].arn : null
    job        = local.job_role_arn
  }
}

output "job_role_arn" {
  value = local.job_role_arn
}

output "data_bucket" {
  value = local.data_bucket
}

output "models_bucket" {
  value = local.models_bucket
}

output "ecr_repository_url" {
  value = data.terraform_remote_state.core.outputs.ecr_repository_url
}

output "query_trial_errors" {
  value = aws_cloudwatch_query_definition.trial_errors.name
}

output "name_prefix" {
  value = var.name_prefix
}

# Every policy of the stack as JSON, for IAM Access Analyzer.
output "policy_documents" {
  value = {
    "mlflow-app-trust" = data.aws_iam_policy_document.mlflow_app_trust.json
    "mlflow-app"       = local.own_app ? aws_iam_role_policy.mlflow_app[0].policy : null
    "job-registry"     = aws_iam_role_policy.job.policy
    "people-trust"     = data.aws_iam_policy_document.people_trust.json
    "trainer"          = aws_iam_role_policy.trainer.policy
    "approver"         = aws_iam_role_policy.approver.policy
  }
}
