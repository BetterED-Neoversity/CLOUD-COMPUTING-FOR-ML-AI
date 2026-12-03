# Every log group of the course is created here with a retention, before a service
# would create it with «Never expire»: the validator Lambda of Topic 3 writes to
# /aws/lambda/<prefix>-validator, SageMaker AI writes to the two groups below in Topic 4.
#
# The two SageMaker AI groups have fixed names, one per account. In your own account
# core creates them; in the course account the platform does, and core only reads them.

locals {
  sagemaker_log_groups = ["/aws/sagemaker/ProcessingJobs", "/aws/sagemaker/TrainingJobs"]
  service_log_groups = concat(
    ["/aws/lambda/${local.validator_name}"],
    var.manage_account_level ? local.sagemaker_log_groups : [],
  )
}

# TODO(A): aws_cloudwatch_log_group.service with for_each over local.service_log_groups, var.log_retention_days and component = "observability".

# Course account: read the platform's groups, never import them (a destroy of core would delete them).
data "aws_cloudwatch_log_group" "sagemaker" {
  for_each = var.manage_account_level ? toset([]) : toset(local.sagemaker_log_groups)
  name     = each.value
}
