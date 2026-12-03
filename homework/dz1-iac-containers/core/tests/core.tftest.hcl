# Offline test of the stack: a mock provider, `command = plan`, nothing is created
# and no AWS account is needed.
#   terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
      arn        = "arn:aws:iam::111122223333:user/student"
    }
  }
}

# A mock provider cannot import: the nine Topic 1 resources get fixed values instead.
override_resource {
  target = aws_s3_bucket.data
}

override_resource {
  target = aws_s3_bucket_versioning.data
}

override_resource {
  target = aws_s3_bucket_public_access_block.data
}

override_resource {
  target = aws_s3_bucket_lifecycle_configuration.data
}

override_resource {
  target = aws_s3_bucket_server_side_encryption_configuration.data
}

override_resource {
  target = aws_iam_role.tlc_reader
}

override_resource {
  target = aws_iam_role_policy.tlc_reader
}

override_resource {
  target = aws_iam_instance_profile.tlc_reader
}

override_resource {
  target = aws_cloudwatch_log_group.profile
}

# terraform test also reads core/terraform.tfvars: every value an assertion depends on is set
# here, so that your own tfvars (operator_can_pass_role = true, a budget scope) do not change the test.
variables {
  owner                         = "student"
  data_bucket                   = "tlc-data-student-12345"
  operator_can_pass_role        = false
  activate_cost_allocation_tags = true
  budget_tag_scope              = null
  log_retention_days            = 14
  name_prefix                   = "tlc"
  permissions_boundary_arn      = null
  manage_account_level          = true
  platform_trail_arn            = null
  platform_cur_export_arn       = null
  platform_budget_name          = null
}

run "core_plan" {
  command = plan

  variables {
    alert_email = "student@example.com"
  }

  assert {
    condition     = module.models.name == "tlc-models-student-12345" && module.logs.name == "tlc-logs-student-12345"
    error_message = "models and logs share the suffix of the Topic 1 bucket"
  }

  assert {
    condition = alltrue(concat(
      [for g in aws_cloudwatch_log_group.service : g.retention_in_days == 14],
      [aws_cloudwatch_log_group.profile.retention_in_days == 14],
    ))
    error_message = "every log group has a retention of 14 days"
  }

  assert {
    condition     = contains(keys(aws_cloudwatch_log_group.service), "/aws/sagemaker/ProcessingJobs") && contains(keys(aws_cloudwatch_log_group.service), "/aws/sagemaker/TrainingJobs")
    error_message = "the SageMaker AI log groups are created in advance"
  }

  assert {
    condition     = aws_cloudtrail.management[0].is_multi_region_trail && aws_cloudtrail.management[0].enable_log_file_validation
    error_message = "the trail covers every region and validates its log files"
  }

  assert {
    condition     = aws_bcmdataexports_export.cur2[0].export[0].refresh_cadence[0].frequency == "SYNCHRONOUS"
    error_message = "the CUR 2.0 export refreshes with the billing data"
  }

  assert {
    condition     = aws_budgets_budget.course[0].time_unit == "MONTHLY" && aws_budgets_budget.course[0].metrics == tolist(["UnblendedCost"])
    error_message = "the budget is monthly and counts unblended cost"
  }

  assert {
    condition     = length(aws_budgets_budget.course[0].notification) == 3
    error_message = "notifications at 50, 80 and 100%"
  }

  assert {
    condition     = toset(aws_budgets_budget_action.deny_at_100[0].definition[0].iam_action_definition[0].roles) == toset(["tlc-operator", "tlc-lambda-validator", "tlc-sagemaker-job"])
    error_message = "the budget action touches only the course roles"
  }

  assert {
    condition     = aws_ecr_repository.tlc_prep.image_tag_mutability == "IMMUTABLE_WITH_EXCLUSION"
    error_message = "release tags of tlc-prep cannot be overwritten"
  }

  assert {
    condition     = length(aws_iam_role_policy.operator_pass_role) == 0
    error_message = "by default tlc-operator cannot pass a role: the exercise starts with AccessDenied"
  }

  assert {
    condition     = strcontains(aws_iam_role.sagemaker_job.assume_role_policy, "aws:SourceAccount")
    error_message = "the trust policy of sagemaker-job has aws:SourceAccount"
  }

  assert {
    condition     = length(aws_ce_cost_allocation_tag.this) == 2
    error_message = "course and component are activated as cost allocation tags"
  }

  assert {
    condition = (aws_iam_role.operator.name == "tlc-operator" && aws_iam_role.sagemaker_job.name == "tlc-sagemaker-job"
      && aws_iam_role.lambda_validator.name == "tlc-lambda-validator" && aws_ecr_repository.tlc_prep.name == "tlc-prep"
      && aws_cloudtrail.management[0].name == "tlc-management" && aws_budgets_budget.course[0].name == "tlc-course-monthly"
    && aws_iam_role.tlc_reader.name == "tlc-reader" && aws_cloudwatch_log_group.profile.name == "/tlc/profile")
    error_message = "with the default prefix every name is the plan's"
  }

  assert {
    condition     = aws_iam_role.operator.permissions_boundary == null && aws_iam_role.sagemaker_job.permissions_boundary == null
    error_message = "no boundary in your own account"
  }
}

run "pass_role_fix" {
  command = plan

  variables {
    operator_can_pass_role = true
  }

  # the policy embeds the ARN of the validator role, which a plan knows only from an override
  override_resource {
    target          = aws_iam_role.lambda_validator
    override_during = plan
    values = {
      arn = "arn:aws:iam::111122223333:role/tlc-lambda-validator"
    }
  }

  assert {
    condition     = strcontains(aws_iam_role_policy.operator_pass_role[0].policy, "iam:PassedToService")
    error_message = "PassRole is allowed only to Lambda"
  }
}

run "budget_scoped_by_tag" {
  command = plan

  variables {
    budget_tag_scope = { key = "course", value = "cloud-ml" }
  }

  assert {
    condition     = length(aws_budgets_budget.course[0].filter_expression[0].and) == 2
    error_message = "with a tag scope the filter is Usage AND the tag"
  }
}

# The course account: a prefix, a boundary on every role, and no
# account-level resource; the platform's names pass through the outputs.
run "course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
    platform_trail_arn       = "arn:aws:cloudtrail:us-east-1:111122223333:trail/tlc-platform-management"
    platform_budget_name     = "tlc-platform-course-monthly"
  }

  assert {
    condition = (length(aws_cloudtrail.management) + length(aws_s3_bucket_policy.logs) + length(aws_bcmdataexports_export.cur2)
      + length(aws_ce_cost_allocation_tag.this) + length(aws_budgets_budget.course) + length(aws_budgets_budget_action.deny_at_100)
    + length(aws_iam_role.budget_action) + length(aws_iam_policy.budget_deny) + length(aws_sns_topic.budget)) == 0
    error_message = "the course account gets no trail, CUR export, cost tags or budget from core"
  }

  assert {
    condition     = keys(aws_cloudwatch_log_group.service) == ["/aws/lambda/tlc-student-validator"] && length(data.aws_cloudwatch_log_group.sagemaker) == 2
    error_message = "core creates only the validator's group and reads the two SageMaker AI groups of the platform"
  }

  assert {
    condition = alltrue([for r in [aws_iam_role.operator, aws_iam_role.sagemaker_job, aws_iam_role.lambda_validator, aws_iam_role.tlc_reader] :
    r.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary" && startswith(r.name, "tlc-student-")])
    error_message = "every role carries the prefix and the boundary"
  }

  assert {
    condition = (aws_ecr_repository.tlc_prep.name == "tlc-student-prep" && aws_cloudwatch_log_group.profile.name == "/tlc-student/profile"
    && module.models.name == "tlc-models-student-12345")
    error_message = "account-unique names take the prefix; bucket names keep tlc- and the owner"
  }

  assert {
    condition     = output.trail_arn == "arn:aws:cloudtrail:us-east-1:111122223333:trail/tlc-platform-management" && output.budget_name == "tlc-platform-course-monthly" && output.cur_export_arn == null
    error_message = "the account-level outputs pass on the platform's names"
  }
}
