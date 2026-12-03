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
    # TODO(B): the ARN of <prefix>-sagemaker-job
    operator = aws_iam_role.operator.arn
  }
}

output "ecr_repository_url" {
  value = aws_ecr_repository.tlc_prep.repository_url
}

# Account-level outputs keep their names in both modes: in the course account they pass on
# the platform's values (platform_*), so that later topics read them the same way.
# TODO(B): outputs trail_arn, cur_export_arn and budget_name: the created resource when var.manage_account_level, otherwise var.platform_trail_arn, var.platform_cur_export_arn, var.platform_budget_name

# Every IAM policy of the stack as JSON, for `make validate-policies` (Access Analyzer).
output "policy_documents" {
  value = {
    "lambda-validator-trust"       = aws_iam_role.lambda_validator.assume_role_policy
    "lambda-validator-permissions" = aws_iam_role_policy.lambda_validator.policy
    # TODO(B): the two policies of tlc-sagemaker-job
    "tlc-operator-trust"       = aws_iam_role.operator.assume_role_policy
    "tlc-operator-permissions" = aws_iam_role_policy.operator.policy
  }
}
