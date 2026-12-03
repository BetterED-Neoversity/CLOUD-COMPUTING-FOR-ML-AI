# Stack registry of Topic 5, lives until the final project: the model package group name("eta"),
# the roles around it and, in your own account, the MLflow App (free while idle). In the course
# account the App is shared by the cohort: var.mlflow_app_arn names
# it, and the stack creates no App. Earlier resources are read from the core state of Topic 2;
# names are never written by hand.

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
  name = { for k in ["mlflow", "mlflow-app", "eta", "trainer", "approver", "sagemaker-job-registry",
  "trainer-registry", "approver-registry", "mlflow-app-artifacts", "registry-trial-errors"] : k => "${var.name_prefix}-${k}" }
  account_id    = data.aws_caller_identity.current.account_id
  data_bucket   = data.terraform_remote_state.core.outputs.buckets.data
  models_bucket = data.terraform_remote_state.core.outputs.buckets.models
  job_role_arn  = data.terraform_remote_state.core.outputs.roles.sagemaker_job
  job_role_name = element(split("/", local.job_role_arn), length(split("/", local.job_role_arn)) - 1)
  principals    = length(var.assume_role_principals) > 0 ? var.assume_role_principals : ["arn:aws:iam::${local.account_id}:root"]
  own_app       = var.mlflow_app_arn == null
  mlflow_arn    = local.own_app ? aws_sagemaker_mlflow_app.this[0].arn : var.mlflow_app_arn

  group_arn    = "arn:aws:sagemaker:${var.region}:${local.account_id}:model-package-group/${local.name["eta"]}"
  packages_arn = "arn:aws:sagemaker:${var.region}:${local.account_id}:model-package/${local.name["eta"]}/*"

  policy_vars = {
    data_bucket   = local.data_bucket
    models_bucket = local.models_bucket
    mlflow_arn    = local.mlflow_arn
    group_arn     = local.group_arn
    packages_arn  = local.packages_arn
    region        = var.region
    account_id    = local.account_id
    job_role_arn  = local.job_role_arn
  }
}

# Account-level log groups of the jobs: read only, so `make down` never deletes them.
data "aws_cloudwatch_log_group" "training" {
  name = "/aws/sagemaker/TrainingJobs"
}

resource "aws_sagemaker_model_package_group" "eta" {
  model_package_group_name        = local.name["eta"]
  model_package_group_description = "Trip duration of NYC Green taxi: versions from homework 2, tuning and the pipeline of Topic 7"
}

# MLflow App of your own account: serverless, no hourly price. Metadata live in the service;
# artifacts in our models bucket under mlflow/ (same Region). Creation takes about 2-3 minutes.
# In the course account the cohort shares one App of the platform (an account holds at most 3).
resource "aws_sagemaker_mlflow_app" "this" {
  count                   = local.own_app ? 1 : 0
  name                    = local.name["mlflow"]
  artifact_store_uri      = "s3://${local.models_bucket}/mlflow/"
  role_arn                = aws_iam_role.mlflow_app[0].arn
  model_registration_mode = var.mlflow_model_registration_mode

  lifecycle {
    precondition {
      condition     = var.manage_account_level
      error_message = "In the course account the MLflow App is shared: set mlflow_app_arn (make init FORCE=1 finds it)."
    }
  }

  # A change to the service role's permissions takes up to 15 minutes to reach the App.
  depends_on = [aws_iam_role_policy.mlflow_app]
}

resource "aws_cloudwatch_query_definition" "trial_errors" {
  name            = local.name["registry-trial-errors"]
  log_group_names = [data.aws_cloudwatch_log_group.training.name]
  query_string    = <<-EOT
    fields @timestamp, @logStream, @message
    | filter @logStream like /${substr(var.name_prefix, 0, 15)}-tune/
    | filter @message like /Traceback|Error|valid_mae=|mlflow:/
    | parse @logStream "*/algo-*" as job, host
    | stats count(*) as lines, sum(strcontains(@message, "Traceback")) as tracebacks,
            latest(@message) as last_line by job
    | sort job
  EOT
}
