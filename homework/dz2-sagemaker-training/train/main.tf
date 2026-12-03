# Stack train of homework 2: what the Processing and Training jobs need longer than one run.
# The jobs themselves are SDK runs (launch/*.py). Earlier resources are read from the core state.

data "terraform_remote_state" "core" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.core_state_key
    region = var.region
  }
}

data "aws_caller_identity" "current" {}

locals {
  name          = { for k in ["sagemaker-job-hw2", "validator", "hw2-validator-rejections", "hw2-job-errors-duration"] : k => "${var.name_prefix}-${k}" }
  data_bucket   = data.terraform_remote_state.core.outputs.buckets.data
  models_bucket = data.terraform_remote_state.core.outputs.buckets.models
  job_role_arn  = data.terraform_remote_state.core.outputs.roles.sagemaker_job
  # the role name is the last part of its ARN (a role may also have a path)
  job_role_name = element(split("/", local.job_role_arn), length(split("/", local.job_role_arn)) - 1)
  account_id    = data.aws_caller_identity.current.account_id

  policy_vars = {
    data_bucket   = local.data_bucket
    models_bucket = local.models_bucket
  }
}

# Account-level log groups: core creates them in your own account, the platform in the course
# account. Read only, so `make down` of this stack never deletes them.
data "aws_cloudwatch_log_group" "jobs" {
  for_each = toset(["/aws/sagemaker/ProcessingJobs", "/aws/sagemaker/TrainingJobs"])
  name     = each.value
}
