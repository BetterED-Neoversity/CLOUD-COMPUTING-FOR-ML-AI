# Offline test of the stack: a mock provider, `command = plan`, nothing is created
# and no AWS account is needed. Both modes of the course contract (§3).
#   terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
      arn        = "arn:aws:iam::111122223333:user/student"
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

# Pinned here, not taken from train/terraform.tfvars: after `make init` that file holds the student's
# prefix of the course account, and the run "own_account" must still see the defaults.
variables {
  name_prefix              = "tlc"
  permissions_boundary_arn = null
  manage_account_level     = true
  owner                    = "student"
  state_bucket             = "tlc-tfstate-student-12345"
}

run "own_account" {
  command = plan

  assert {
    condition     = aws_iam_role_policy.job_hw2.name == "tlc-sagemaker-job-hw2"
    error_message = "with the default prefix the policy keeps the name of the lesson"
  }

  assert {
    condition     = aws_iam_role_policy.job_hw2.role == "tlc-sagemaker-job"
    error_message = "the inline policy is added to the core role, read from the core state"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.job_hw2.policy).Statement :
      !contains(flatten([s.Action]), "*") && !contains(flatten([s.Resource]), "*")
    ])
    error_message = "no wildcard action or resource"
  }

  assert {
    condition = length([
      for s in jsondecode(aws_iam_role_policy.job_hw2.policy).Statement : s
      if contains(flatten([s.Action]), "s3:PutObject") && anytrue([for r in flatten([s.Resource]) : strcontains(r, "/raw/")])
    ]) == 0
    error_message = "the job role never writes to raw/"
  }

  assert {
    condition     = contains(jsondecode(aws_iam_role_policy.job_hw2.policy).Statement[1].Resource, "arn:aws:s3:::tlc-data-student-12345/validated/manifests/*")
    error_message = "the job reads the monthly manifests"
  }

  assert {
    condition     = output.validator_log_group == "/aws/lambda/tlc-validator"
    error_message = "the validator of Topic 3 logs to /aws/lambda/<prefix>-validator"
  }

  assert {
    condition     = toset(aws_cloudwatch_query_definition.job_errors_duration.log_group_names) == toset(["/aws/sagemaker/ProcessingJobs", "/aws/sagemaker/TrainingJobs"])
    error_message = "the job query reads both job log groups"
  }
}

run "course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
  }

  assert {
    condition     = aws_iam_role_policy.job_hw2.name == "tlc-student-sagemaker-job-hw2"
    error_message = "every account-unique name starts with the prefix"
  }

  assert {
    condition = alltrue([
      aws_cloudwatch_query_definition.validator_rejections.name == "tlc-student-hw2-validator-rejections",
      aws_cloudwatch_query_definition.job_errors_duration.name == "tlc-student-hw2-job-errors-duration",
      output.validator_log_group == "/aws/lambda/tlc-student-validator",
    ])
    error_message = "query names and the validator log group follow the prefix"
  }

  assert {
    condition     = output.data_bucket == "tlc-data-student-12345"
    error_message = "bucket names come from the core state, not from the prefix"
  }
}
