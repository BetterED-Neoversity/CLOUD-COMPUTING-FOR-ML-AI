# Outputs do not reference the imported Topic 1 resources: before `make generate`
# they are not described yet, and the configuration must stay valid for the generation.

output "buckets" {
  value = {
    data   = var.data_bucket
    models = module.models.id
    logs   = module.logs.id
  }
}

output "roles" {
  value = {
    tlc_reader       = "arn:aws:iam::${local.account_id}:role/${local.reader_role}"
    lambda_validator = aws_iam_role.lambda_validator.arn
    sagemaker_job    = aws_iam_role.sagemaker_job.arn
    operator         = aws_iam_role.operator.arn
  }
}

output "ecr_repository_url" {
  value = aws_ecr_repository.tlc_prep.repository_url
}

# Account-level outputs keep their names in both modes: in the course account they pass on
# the platform's values (platform_*), so that later topics read them the same way.
output "trail_arn" {
  value = var.manage_account_level ? aws_cloudtrail.management[0].arn : var.platform_trail_arn
}

output "cur_export_arn" {
  value = var.manage_account_level ? aws_bcmdataexports_export.cur2[0].arn : var.platform_cur_export_arn
}

output "budget_name" {
  value = var.manage_account_level ? aws_budgets_budget.course[0].name : var.platform_budget_name
}

# Every IAM policy of the stack as JSON, for `make validate-policies` (Access Analyzer).
output "policy_documents" {
  value = {
    "lambda-validator-trust"       = aws_iam_role.lambda_validator.assume_role_policy
    "lambda-validator-permissions" = aws_iam_role_policy.lambda_validator.policy
    "sagemaker-job-trust"          = aws_iam_role.sagemaker_job.assume_role_policy
    "sagemaker-job-permissions"    = aws_iam_role_policy.sagemaker_job.policy
    "tlc-operator-trust"           = aws_iam_role.operator.assume_role_policy
    "tlc-operator-permissions"     = aws_iam_role_policy.operator.policy
  }
}
