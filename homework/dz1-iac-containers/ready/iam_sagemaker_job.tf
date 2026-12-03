# Execution role of the SageMaker AI Processing and Training jobs of Topics 4-7.
# The condition aws:SourceAccount in the trust policy lets only SageMaker AI acting
# for this account assume the role.

resource "aws_iam_role" "sagemaker_job" {
  name                 = "${local.p}-sagemaker-job"
  assume_role_policy   = templatefile("${path.module}/policies/sagemaker-job-trust.json.tftpl", local.policy_vars)
  permissions_boundary = var.permissions_boundary_arn
  tags = {
    component = "access"
  }
}

resource "aws_iam_role_policy" "sagemaker_job" {
  name   = "${local.p}-sagemaker-job-access"
  role   = aws_iam_role.sagemaker_job.name
  policy = templatefile("${path.module}/policies/sagemaker-job-permissions.json.tftpl", local.policy_vars)
}
