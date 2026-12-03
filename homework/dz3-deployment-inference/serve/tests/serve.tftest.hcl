# Offline test of the stack: a mock provider, `command = plan`, nothing is created and no
# AWS account is needed. Both modes: your own account and the course account
# (name_prefix, permissions boundary, manage_account_level = false).
#   terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
      arn        = "arn:aws:iam::111122223333:user/student"
    }
  }
}

# The states of Topics 2 and 3, as their outputs look after `make up` there.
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

override_data {
  target = data.terraform_remote_state.ingest
  values = {
    outputs = {
      data_bucket = "tlc-data-student-12345"
      athena = {
        workgroup = "tlc-lake"
        database  = "tlc_lake"
        tables    = { validated_green = "validated_green", green_csv = "green_csv" }
      }
      alerts = {
        topic_arn  = "arn:aws:sns:us-east-1:111122223333:tlc-ingest-alerts"
        alarm_name = "tlc-ingest-dlq-not-empty"
      }
    }
  }
}

variables {
  owner                 = "student"
  state_bucket          = "tlc-tfstate-student-12345"
  lambda_image_uri      = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  client_principal_arns = ["arn:aws:iam::111122223333:role/student-role"]
  replay_end_date       = "2099-12-31T23:59:00Z"
  replay_switch_at      = "2099-12-25T06:00:00"
}

run "own_account" {
  command = plan

  # The defaults, pinned: terraform test also reads serve/terraform.tfvars (make tfvars) and replay.auto.tfvars (make replay-on).
  variables {
    name_prefix              = "tlc"
    permissions_boundary_arn = null
    manage_account_level     = true
    replay_enabled           = false
  }

  assert {
    condition = alltrue([
      output.endpoint.name == "tlc-eta",
      output.endpoint.variant_name == "AllTraffic",
      output.endpoint.execution_role_arn == "arn:aws:iam::111122223333:role/tlc-sagemaker-job",
    ])
    error_message = "output endpoint = { name, variant_name, execution_role_arn } with the plan's names"
  }

  assert {
    condition = alltrue([
      output.front.function_name == "tlc-eta-front",
      output.front.log_group == "/aws/lambda/tlc-eta-front",
      output.prediction_log.s3_prefix == "predictions/green/",
      output.prediction_log.table == "prediction_log",
      output.replay.parameter_name == "/tlc/eta/replay-start",
    ])
    error_message = "front, prediction_log and replay outputs that Topics 7 and 8 read"
  }

  assert {
    condition     = aws_lambda_function_url.front.authorization_type == "AWS_IAM"
    error_message = "the Function URL is never public"
  }

  assert {
    condition = alltrue([
      aws_lambda_permission.url_invoke_url["arn:aws:iam::111122223333:role/student-role"].action == "lambda:InvokeFunctionUrl",
      aws_lambda_permission.url_invoke_url["arn:aws:iam::111122223333:role/student-role"].function_url_auth_type == "AWS_IAM",
      aws_lambda_permission.url_invoke_function["arn:aws:iam::111122223333:role/student-role"].action == "lambda:InvokeFunction",
      aws_lambda_permission.url_invoke_function["arn:aws:iam::111122223333:role/student-role"].invoked_via_function_url == true,
    ])
    error_message = "a caller needs both permissions of a Function URL"
  }

  assert {
    condition = (
      length([for s in jsondecode(aws_iam_role_policy.front.policy).Statement : s if strcontains(join(",", flatten([s.Action])), "sagemaker:")]) == 1
      && jsondecode(aws_iam_role_policy.front.policy).Statement[0].Action == "sagemaker:InvokeEndpoint"
      && jsondecode(aws_iam_role_policy.front.policy).Statement[0].Resource == "arn:aws:sagemaker:us-east-1:111122223333:endpoint/tlc-eta"
    )
    error_message = "the front may only call sagemaker:InvokeEndpoint on its own endpoint"
  }

  assert {
    condition = alltrue(flatten([
      for p in [aws_iam_role_policy.front.policy, aws_iam_role_policy.replay.policy, aws_iam_role_policy.scheduler.policy] : [
        for s in jsondecode(p).Statement : !contains(flatten([s.Action]), "*") && !contains(flatten([s.Resource]), "*")
      ]
    ]))
    error_message = "no wildcard action or resource"
  }

  assert {
    condition = alltrue([
      aws_cloudwatch_metric_alarm.errors_5xx.alarm_name == "tlc-serve-5xx",
      aws_cloudwatch_metric_alarm.errors_5xx.metric_name == "Invocation5XXErrors",
      aws_cloudwatch_metric_alarm.latency_p95.extended_statistic == "p95",
      aws_cloudwatch_metric_alarm.latency_p95.threshold == 500000,
      aws_cloudwatch_metric_alarm.latency_p95.dimensions.EndpointName == "tlc-eta",
    ])
    error_message = "alarms 5XX and p95 on the endpoint; ModelLatency is in microseconds"
  }

  assert {
    condition = alltrue([
      aws_scheduler_schedule.replay.state == "DISABLED",
      aws_scheduler_schedule.replay.schedule_expression == "rate(5 minutes)",
      aws_scheduler_schedule.replay.end_date == "2099-12-31T23:59:00Z",
      aws_ssm_parameter.replay_start.value == "2024-12-24",
      jsondecode(aws_scheduler_schedule.replay_switch[0].target[0].input).Value == "2025-01-03",
      strcontains(aws_scheduler_schedule.replay.target[0].input, "<aws.scheduler.scheduled-time>"),
    ])
    error_message = "the replay is off until make replay-on, starts at 2024-12-24 and switches to 2025-01-03"
  }

  assert {
    condition     = aws_glue_catalog_table.prediction_log.storage_descriptor[0].location == "s3://tlc-data-student-12345/predictions/green/"
    error_message = "the table reads the prefix the front writes"
  }

  assert {
    condition     = aws_iam_role.front.permissions_boundary == null
    error_message = "no boundary in your own account"
  }

  assert {
    condition     = aws_lambda_function.front.environment[0].variables.EMF_NAMESPACE == "tlc/eta-front"
    error_message = "the EMF namespace of homework 4 is <prefix>/eta-front"
  }
}

run "course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
    replay_switch_at         = null
  }

  assert {
    condition = alltrue([
      output.endpoint.name == "tlc-student-eta",
      output.front.function_name == "tlc-student-eta-front",
      output.replay.parameter_name == "/tlc-student/eta/replay-start",
      aws_cloudwatch_metric_alarm.latency_p95.alarm_name == "tlc-student-serve-latency-p95",
      aws_iam_role.scheduler.name == "tlc-student-eta-scheduler",
    ])
    error_message = "every account-unique name starts with the prefix"
  }

  assert {
    condition = alltrue([
      aws_iam_role.front.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary",
      aws_iam_role.replay.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary",
      aws_iam_role.scheduler.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary",
    ])
    error_message = "every role of the stack carries the permissions boundary"
  }

  assert {
    condition     = contains(jsondecode(aws_iam_role_policy.scheduler.policy).Statement[2].Resource, "arn:aws:sagemaker:us-east-1:111122223333:endpoint/tlc-student-eta-rt*")
    error_message = "the scheduler deletes only the real-time comparison endpoints of this prefix"
  }

  assert {
    condition = alltrue([
      aws_iam_role_policy.job_alarms.role == "tlc-sagemaker-job",
      jsondecode(aws_iam_role_policy.job_alarms.policy).Statement[0].Action == "cloudwatch:DescribeAlarms",
      jsondecode(aws_iam_role_policy.job_alarms.policy).Statement[0].Resource == "arn:aws:cloudwatch:us-east-1:111122223333:alarm:*",
    ])
    error_message = "the execution role reads the rollback alarms of the deployment guardrails, or the blue/green deployment fails without a rollback by the alarm"
  }

  assert {
    condition = alltrue([
      aws_iam_role_policy.job_endpoint_logs.role == "tlc-sagemaker-job",
      jsondecode(aws_iam_role_policy.job_endpoint_logs.policy).Statement[0].Resource == "arn:aws:logs:us-east-1:111122223333:log-group:/aws/sagemaker/Endpoints/tlc-student-*:*",
    ])
    error_message = "the containers of the endpoints write their logs, or /aws/sagemaker/Endpoints/<name> stays empty"
  }

  assert {
    condition     = length(aws_scheduler_schedule.replay_switch) == 0
    error_message = "no switch schedule without replay_switch_at"
  }

  assert {
    condition     = output.prediction_log.s3_prefix == "predictions/green/" && output.data_bucket == "tlc-data-student-12345"
    error_message = "bucket names come from the earlier stacks, not from the prefix"
  }

  assert {
    condition     = aws_lambda_function.front.environment[0].variables.EMF_NAMESPACE == "tlc-student/eta-front"
    error_message = "in the course account the EMF namespace starts with the prefix of the student"
  }
}
