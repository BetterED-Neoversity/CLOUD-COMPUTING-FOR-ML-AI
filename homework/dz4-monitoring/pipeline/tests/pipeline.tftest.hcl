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

  mock_data "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
    }
  }
}

# The states of core (Topic 2), ingest (Topic 3) and serve (Topic 6) as `terraform output` shows them.
override_data {
  target          = data.terraform_remote_state.core
  override_during = plan
  values = {
    outputs = {
      buckets = {
        data   = "tlc-data-student-12345"
        models = "tlc-models-student-12345"
        logs   = "tlc-logs-student-12345"
      }
      roles = {
        sagemaker_job = "arn:aws:iam::111122223333:role/tlc-sagemaker-job"
      }
      ecr_repository_url = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep"
    }
  }
}

override_data {
  target          = data.terraform_remote_state.ingest
  override_during = plan
  values = {
    outputs = {
      data_bucket = "tlc-data-student-12345"
      manifests = {
        monthly_prefix = "validated/manifests/green/"
        dataset_prefix = "curated/manifests/green/"
        eventbridge    = true
      }
    }
  }
}

override_data {
  target          = data.terraform_remote_state.serve
  override_during = plan
  values = {
    outputs = {
      endpoint = {
        name               = "tlc-eta"
        variant_name       = "AllTraffic"
        execution_role_arn = "arn:aws:iam::111122223333:role/tlc-sagemaker-job"
      }
    }
  }
}

# Computed ARNs that policies embed get real shapes.
override_resource {
  target          = aws_sns_topic.alerts
  override_during = plan
  values = {
    arn = "arn:aws:sns:us-east-1:111122223333:tlc-pipeline-alerts"
  }
}

override_resource {
  target          = aws_iam_role.pipeline
  override_during = plan
  values = {
    arn = "arn:aws:iam::111122223333:role/tlc-eta-pipeline"
  }
}

override_resource {
  target          = aws_iam_openid_connect_provider.github
  override_during = plan
  values = {
    arn = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
  }
}

# Values an assertion depends on are set here, so that your own terraform.tfvars does not change the test.
variables {
  owner                = "student"
  state_bucket         = "tlc-tfstate-student-12345"
  processing_image_uri = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  lambda_image_uri     = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:1111111111111111111111111111111111111111111111111111111111111111"
  alert_email          = "student@example.com"
  github_repository    = "student/tlc-eta"
  trigger_enabled      = false
  # pinned as well: the student's terraform.tfvars and *.auto.tfvars must not change the test
  name_prefix              = "tlc"
  permissions_boundary_arn = null
  manage_account_level     = true
  github_owner_id          = ""
  github_repo_id           = ""
  github_branch            = "main"
  endpoint_name            = ""
  variant_name             = ""
  smoke_payload            = ""
}

run "own_account_defaults" {
  command = plan

  assert {
    condition = (
      aws_iam_role.pipeline.name == "tlc-eta-pipeline" &&
      aws_iam_role.trigger.name == "tlc-eta-trigger" &&
      aws_iam_role.deploy.name == "tlc-eta-deploy" &&
      aws_iam_role.ci[0].name == "tlc-eta-ci" &&
      aws_lambda_function.deploy.function_name == "tlc-eta-deploy" &&
      aws_sns_topic.alerts.name == "tlc-pipeline-alerts" &&
      aws_cloudwatch_event_rule.new_month.name == "tlc-eta-new-month" &&
      aws_ssm_parameter.previous.name == "/tlc/eta/previous-model-package-arn" &&
      output.pipeline.name == "tlc-eta-train"
    )
    error_message = "with the default prefix the names are the plan's"
  }

  assert {
    condition     = output.cd.function_name == "tlc-eta-deploy" && output.cd.rollback_parameter == "/tlc/eta/previous-model-package-arn"
    error_message = "the outputs Topic 8 reads"
  }

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 1 && length(data.aws_iam_openid_connect_provider.github) == 0
    error_message = "in your own account the stack creates the GitHub OIDC provider"
  }

  assert {
    condition     = aws_iam_role.pipeline.permissions_boundary == null && aws_iam_role.ci[0].permissions_boundary == null
    error_message = "no boundary by default"
  }

  assert {
    condition     = aws_cloudwatch_event_rule.new_month.state == "DISABLED"
    error_message = "the trigger is off until step 3"
  }

  assert {
    condition = (
      jsondecode(aws_cloudwatch_event_rule.new_month.event_pattern).detail.object.key[0].prefix == "validated/manifests/green/" &&
      jsondecode(aws_cloudwatch_event_rule.new_month.event_pattern).detail.bucket.name[0] == "tlc-data-student-12345" &&
      jsondecode(aws_cloudwatch_event_rule.new_month.event_pattern)["detail-type"][0] == "Object Created"
    )
    error_message = "only Object Created of monthly manifests in the bucket data"
  }

  assert {
    condition = (
      aws_cloudwatch_event_target.new_month.arn == "arn:aws:sagemaker:us-east-1:111122223333:pipeline/tlc-eta-train" &&
      [for p in aws_cloudwatch_event_target.new_month.sagemaker_pipeline_target[0].pipeline_parameter_list : p.value if p.name == "NewMonthManifest"] == ["$.detail.object.key"]
    )
    error_message = "the target passes the key of the new manifest to the pipeline"
  }

  assert {
    condition     = jsondecode(aws_iam_role_policy.trigger.policy).Statement[0].Resource[0] == "arn:aws:sagemaker:us-east-1:111122223333:pipeline/tlc-eta-train" && length(jsondecode(aws_iam_role_policy.trigger.policy).Statement) == 1
    error_message = "EventBridge may start only this pipeline"
  }

  assert {
    condition = (
      jsondecode(aws_cloudwatch_event_rule.approved.event_pattern).detail.ModelApprovalStatus[0] == "Approved" &&
      jsondecode(aws_cloudwatch_event_rule.approved.event_pattern).detail.ModelPackageGroupName[0] == "tlc-eta"
    )
    error_message = "CD starts only on Approved versions of the group"
  }

  assert {
    condition     = jsondecode(aws_cloudwatch_event_rule.failed.event_pattern).detail.currentPipelineExecutionStatus[0] == "Failed"
    error_message = "a letter only for Failed executions"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.pipeline.policy).Statement :
      s.Resource == "arn:aws:iam::111122223333:role/tlc-sagemaker-job" && s.Condition.StringEquals["iam:PassedToService"] == "sagemaker.amazonaws.com"
      if contains(flatten([s.Action]), "iam:PassRole")
    ])
    error_message = "the pipeline passes only the job role, only to SageMaker"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.pipeline.policy).Statement :
      s.Resource == "arn:aws:ecr:us-east-1:111122223333:repository/tlc-prep"
      if contains(flatten([s.Action]), "ecr:BatchGetImage")
    ])
    error_message = "Register reads only the image repository of core (CreateModelPackage checks the image with the pipeline role)"
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Resource if contains(flatten([s.Action]), "sagemaker:UpdateEndpoint")
      ])) == toset([
      "arn:aws:sagemaker:us-east-1:111122223333:endpoint/tlc-eta",
      "arn:aws:sagemaker:us-east-1:111122223333:endpoint-config/tlc-eta-v*",
    ])
    error_message = "UpdateEndpoint is checked on the endpoint and on the new config: the CD function switches only the endpoint of Topic 6, only to the course's configs"
  }

  assert {
    condition     = aws_iam_role_policy.job_pipeline.role == "tlc-sagemaker-job" && strcontains(aws_iam_role_policy.job_pipeline.policy, "raw/taxi_zone_lookup.csv")
    error_message = "the steps' permissions are an inline policy of the core role, core is not edited, and they include the zone lookup that Topic 4 policy used to give"
  }

  assert {
    condition = (
      jsondecode(aws_iam_role.ci[0].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:student/tlc-eta:ref:refs/heads/main" &&
      jsondecode(aws_iam_role.ci[0].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com"
    )
    error_message = "CI may assume the role only from main of the student's repository"
  }

  assert {
    condition     = aws_lambda_function.deploy.image_config[0].command == tolist(["tlc_prep.cd_deploy.handler"]) && aws_lambda_function.deploy.logging_config[0].log_format == "JSON"
    error_message = "the image runs the CD module and writes JSON logs"
  }

  assert {
    condition = (
      aws_lambda_function.deploy.environment[0].variables.ENDPOINT_NAME == "tlc-eta" &&
      aws_lambda_function.deploy.environment[0].variables.VARIANT_NAME == "AllTraffic" &&
      aws_lambda_function.deploy.environment[0].variables.PARAM_PREVIOUS == "/tlc/eta/previous-model-package-arn"
    )
    error_message = "the CD function knows the endpoint of Topic 6, its variant and where to keep the rollback ARN"
  }

  assert {
    condition     = aws_lambda_function_event_invoke_config.deploy.maximum_retry_attempts == 0
    error_message = "no retries: the function is idempotent, a failure goes to the topic"
  }

  assert {
    condition     = aws_cloudwatch_log_group.deploy.retention_in_days == 14 && aws_cloudwatch_log_group.deploy.name == "/aws/lambda/tlc-eta-deploy"
    error_message = "the function's log group has a retention"
  }

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 1
    error_message = "with alert_email the topic gets an e-mail subscription"
  }
}

run "trigger_on" {
  command = plan

  variables {
    trigger_enabled = true
  }

  assert {
    condition     = aws_cloudwatch_event_rule.new_month.state == "ENABLED"
    error_message = "step 3 switches the trigger on"
  }
}

run "course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
    alert_email              = ""
  }

  assert {
    condition = (
      aws_iam_role.pipeline.name == "tlc-student-eta-pipeline" &&
      aws_iam_role.trigger.name == "tlc-student-eta-trigger" &&
      aws_iam_role.deploy.name == "tlc-student-eta-deploy" &&
      aws_iam_role.ci[0].name == "tlc-student-eta-ci" &&
      aws_iam_role_policy.job_pipeline.name == "tlc-student-sagemaker-job-pipeline" &&
      aws_cloudwatch_event_rule.approved.name == "tlc-student-eta-approved" &&
      aws_sns_topic.alerts.name == "tlc-student-pipeline-alerts" &&
      aws_ssm_parameter.current.name == "/tlc-student/eta/current-model-package-arn" &&
      output.pipeline.arn == "arn:aws:sagemaker:us-east-1:111122223333:pipeline/tlc-student-eta-train"
    )
    error_message = "every account-unique name starts with the prefix"
  }

  assert {
    condition = alltrue([
      for r in [aws_iam_role.pipeline, aws_iam_role.trigger, aws_iam_role.deploy, aws_iam_role.ci[0]] :
      r.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary"
    ])
    error_message = "every role of the stack has the boundary of the course account"
  }

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0 && length(data.aws_iam_openid_connect_provider.github) == 1
    error_message = "in the course account the OIDC provider belongs to the platform: read, never created"
  }

  assert {
    condition     = jsondecode(aws_cloudwatch_event_rule.approved.event_pattern).detail.ModelPackageGroupName[0] == "tlc-student-eta"
    error_message = "CD listens to the student's own group"
  }

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 0
    error_message = "no e-mail, no subscription"
  }
}

run "immutable_github_subject" {
  command = plan

  variables {
    github_owner_id = "1001"
    github_repo_id  = "2002"
  }

  assert {
    condition     = jsondecode(aws_iam_role.ci[0].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:student@1001/tlc-eta@2002:ref:refs/heads/main"
    error_message = "repositories with immutable ids get the sub with the ids of owner and repository"
  }
}

run "course_account_before_ci" {
  command = plan

  variables {
    manage_account_level = false
    github_repository    = ""
  }

  assert {
    condition     = length(data.aws_iam_openid_connect_provider.github) == 0 && length(aws_iam_openid_connect_provider.github) == 0 && output.oidc_provider_arn == null
    error_message = "before step 4 the course account needs no OIDC provider: nothing reads it"
  }
}

run "no_ci_without_repository" {
  command = plan

  variables {
    github_repository = ""
  }

  assert {
    condition     = length(aws_iam_role.ci) == 0 && output.roles.ci == null
    error_message = "no repository, no CI role"
  }
}

run "image_by_tag_is_refused" {
  command = plan

  variables {
    processing_image_uri = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep:processing-0.3.0"
  }

  expect_failures = [var.processing_image_uri]
}
