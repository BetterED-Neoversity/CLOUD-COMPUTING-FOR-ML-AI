# Offline test of the stack: a mock provider, `command = plan`, nothing is created and no AWS
# account is needed. Two modes: your own account (the defaults) and the course account
# (name_prefix, permissions_boundary_arn, manage_account_level = false).
#   terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
      arn        = "arn:aws:iam::111122223333:user/student"
    }
  }
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }
  # The App's ARN is known only after apply (own account); give it during plan so the policies can be checked.
  mock_resource "aws_sagemaker_mlflow_app" {
    override_during = plan
    defaults = {
      arn = "arn:aws:sagemaker:us-east-1:111122223333:mlflow-app/app-abcdefgh1234"
    }
  }
}

# The core state of Topic 2, as its outputs look after `make up` there.
override_data {
  target = data.terraform_remote_state.core
  values = {
    outputs = {
      buckets = {
        data   = "tlc-data-student-12345"
        models = "tlc-models-student-12345"
        logs   = "tlc-logs-student-12345"
      }
      roles = {
        sagemaker_job    = "arn:aws:iam::111122223333:role/tlc-sagemaker-job"
        lambda_validator = "arn:aws:iam::111122223333:role/tlc-lambda-validator"
      }
      ecr_repository_url = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep"
    }
  }
}

# terraform test also reads registry/terraform.tfvars (make start and make init write it), so the
# variables it sets are pinned here to their defaults: run "course_account" sets its own.
variables {
  owner                    = "student"
  state_bucket             = "tlc-tfstate-student-12345"
  name_prefix              = "tlc"
  permissions_boundary_arn = null
  manage_account_level     = true
  mlflow_app_arn           = null
}

run "own_account" {
  command = plan

  assert {
    condition     = aws_sagemaker_model_package_group.eta.model_package_group_name == "tlc-eta"
    error_message = "with the default prefix the group keeps the plan's name tlc-eta"
  }

  assert {
    condition     = aws_sagemaker_mlflow_app.this[0].model_registration_mode == "AutoModelRegistrationDisabled"
    error_message = "sync to the Model Registry is off explicitly: only ModelBuilder.register creates versions"
  }

  assert {
    condition     = aws_sagemaker_mlflow_app.this[0].artifact_store_uri == "s3://tlc-models-student-12345/mlflow/"
    error_message = "MLflow artifacts live under mlflow/ of the models bucket of core"
  }

  assert {
    condition     = aws_iam_role_policy.job.role == "tlc-sagemaker-job"
    error_message = "the trial permissions go inline to the core job role, read from the core state"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.mlflow_app[0].policy).Statement :
      alltrue([for r in flatten([s.Resource]) : r == "arn:aws:s3:::tlc-models-student-12345" || startswith(r, "arn:aws:s3:::tlc-models-student-12345/mlflow/")])
    ])
    error_message = "the MLflow App role reaches only mlflow/ of the models bucket (the AWS example uses *)"
  }

  assert {
    condition     = contains(flatten([for s in jsondecode(aws_iam_role_policy.mlflow_app[0].policy).Statement : s.Action]), "s3:GetObject")
    error_message = "s3:GetObject stays: with sync on, the App silently skips inference spec and evaluation without it"
  }

  assert {
    condition = alltrue([
      for p in [aws_iam_role_policy.job.policy, aws_iam_role_policy.trainer.policy, aws_iam_role_policy.approver.policy] :
      alltrue([for s in jsondecode(p).Statement : !contains(flatten([s.Action]), "*") && !contains(flatten([s.Resource]), "*")])
    ])
    error_message = "no wildcard action or resource"
  }

  assert {
    condition     = jsondecode(aws_iam_role_policy.job.policy).Statement[0].Resource == "arn:aws:sagemaker:us-east-1:111122223333:mlflow-app/app-abcdefgh1234" && contains(jsondecode(aws_iam_role_policy.job.policy).Statement[0].Action, "sagemaker:CallMlflowAppApi")
    error_message = "the job may call only its own MLflow App"
  }

  assert {
    condition = length([
      for s in jsondecode(aws_iam_role_policy.trainer.policy).Statement : s
      if s.Effect == "Deny" && contains(flatten([s.Action]), "sagemaker:UpdateModelPackage")
    ]) == 1
    error_message = "the trainer is denied approval explicitly"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.approver.policy).Statement :
      alltrue([for r in flatten([s.Resource]) : strcontains(r, "tlc-eta") || startswith(r, "arn:aws:s3:::")])
    ])
    error_message = "the approver reaches only versions of tlc-eta"
  }

  assert {
    condition     = contains(jsondecode(aws_iam_role_policy.job.policy).Statement[4].Resource, "arn:aws:s3:::tlc-models-student-12345/mlflow/*")
    error_message = "the trials write their MLflow artifacts themselves: the client puts them in S3 with the job role"
  }

  assert {
    condition     = output.mlflow_experiment == "tlc-eta"
    error_message = "the experiment is named from the prefix"
  }

  assert {
    condition     = aws_iam_role.approver.permissions_boundary == null
    error_message = "no boundary in your own account"
  }
}

run "course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
    mlflow_app_arn           = "arn:aws:sagemaker:us-east-1:111122223333:mlflow-app/app-platform12345"
  }

  assert {
    condition     = aws_sagemaker_model_package_group.eta.model_package_group_name == "tlc-student-eta"
    error_message = "the group name is built from the prefix"
  }

  assert {
    condition     = length(aws_sagemaker_mlflow_app.this) == 0 && length(aws_iam_role.mlflow_app) == 0
    error_message = "the course account shares the platform's App: the stack creates no App and no App role"
  }

  assert {
    condition     = jsondecode(aws_iam_role_policy.job.policy).Statement[0].Resource == "arn:aws:sagemaker:us-east-1:111122223333:mlflow-app/app-platform12345"
    error_message = "the trials log to the shared App"
  }

  assert {
    condition     = strcontains(aws_iam_role_policy.trainer.policy, "mlflow-app/app-platform12345") && output.mlflow_app_arn == "arn:aws:sagemaker:us-east-1:111122223333:mlflow-app/app-platform12345"
    error_message = "the laptop steps and the trainer use the shared App"
  }

  assert {
    condition     = output.mlflow_experiment == "tlc-student-eta"
    error_message = "each student keeps one experiment named from the prefix"
  }

  assert {
    condition = alltrue([
      for r in [aws_iam_role.trainer, aws_iam_role.approver] :
      r.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary"
    ])
    error_message = "every role of the stack carries the boundary"
  }

  assert {
    condition     = alltrue([for r in [aws_iam_role.trainer, aws_iam_role.approver] : startswith(r.name, "tlc-student-")])
    error_message = "role names are built from the prefix"
  }

  assert {
    condition     = strcontains(aws_iam_role_policy.approver.policy, "model-package/tlc-student-eta/*")
    error_message = "the approver reaches only the student's own group"
  }
}

run "course_account_without_shared_app" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
  }

  expect_failures = [aws_sagemaker_mlflow_app.this]
}
