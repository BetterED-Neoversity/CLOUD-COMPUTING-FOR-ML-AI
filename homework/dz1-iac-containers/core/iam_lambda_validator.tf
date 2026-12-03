# Execution role of the validator Lambda of Topic 3: reads raw/, writes validated/
# and quarantine/, logs into its own group. Later topics attach their own policies
# with aws_iam_role_policy_attachment and never edit core.

resource "aws_iam_role" "lambda_validator" {
  name                 = "${local.p}-lambda-validator"
  assume_role_policy   = templatefile("${path.module}/policies/lambda-validator-trust.json.tftpl", local.policy_vars)
  permissions_boundary = var.permissions_boundary_arn
  tags = {
    component = "access"
  }
}

resource "aws_iam_role_policy" "lambda_validator" {
  name   = "${local.p}-lambda-validator-access"
  role   = aws_iam_role.lambda_validator.name
  policy = templatefile("${path.module}/policies/lambda-validator-permissions.json.tftpl", local.policy_vars)
}

locals {
  policy_vars = {
    account_id     = local.account_id
    region         = var.region
    data_bucket    = var.data_bucket
    models_bucket  = local.models_bucket
    repository     = local.ecr_repository
    validator_name = local.validator_name
  }
}
