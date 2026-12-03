# The role a human assumes for daily work: CLI profile <prefix>-operator with role_arn and
# source_profile. Terraform itself runs with your main profile (`course` after
# `aws login --profile course-login` and `make aws-profile`, or your own profile).

resource "aws_iam_role" "operator" {
  name                 = "${local.p}-operator"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = templatefile("${path.module}/policies/tlc-operator-trust.json.tftpl", {
    principal_arn = var.operator_principal_arn != "" ? var.operator_principal_arn : data.aws_caller_identity.current.arn
  })
  tags = {
    component = "access"
  }
}

resource "aws_iam_role_policy" "operator" {
  name = "${local.p}-operator-access"
  role = aws_iam_role.operator.name
  policy = templatefile("${path.module}/policies/tlc-operator-permissions.json.tftpl", merge(local.policy_vars, {
    test_function = local.test_function
  }))
}

# The PassRole exercise: with operator_can_pass_role = false, creating the test function
# with the role <prefix>-lambda-validator is denied; the fix is this policy.
resource "aws_iam_role_policy" "operator_pass_role" {
  count = var.operator_can_pass_role ? 1 : 0
  name  = "${local.p}-operator-pass-validator-role"
  role  = aws_iam_role.operator.name
  policy = templatefile("${path.module}/policies/tlc-operator-pass-role.json.tftpl", {
    validator_role_arn = aws_iam_role.lambda_validator.arn
  })
}
