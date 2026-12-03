# The monitoring pipeline name("eta-monitor") runs once a day. The pipeline itself is created
# by the SDK (`make pipeline`), so its ARN is built from the name.

resource "aws_iam_role" "monitor_schedule" {
  name                 = "${local.p}-eta-monitor-schedule"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = templatefile("${path.module}/policies/service-trust.json.tftpl", {
    service    = "scheduler.amazonaws.com"
    account_id = local.account_id
  })
}

resource "aws_iam_role_policy" "monitor_schedule" {
  name = "${local.p}-eta-monitor-start"
  role = aws_iam_role.monitor_schedule.name
  policy = templatefile("${path.module}/policies/start-pipeline.json.tftpl", {
    pipeline_arn = local.monitor_pipeline_arn
  })
}

resource "aws_scheduler_schedule" "monitor" {
  name                         = "${local.p}-eta-monitor-daily"
  description                  = "Drift, quality and regime of the last complete replay day."
  schedule_expression          = var.monitor_schedule
  schedule_expression_timezone = "UTC"
  state                        = var.monitor_schedule_enabled ? "ENABLED" : "DISABLED"
  # the daily paid run lives only as long as homework 4: `make tfvars` sets the end two weeks ahead
  end_date = var.monitor_schedule_end

  lifecycle {
    precondition {
      condition     = !var.monitor_schedule_enabled || can(formatdate("YYYY-MM-DD", var.monitor_schedule_end))
      error_message = "An enabled monitoring schedule needs an RFC 3339 end date."
    }
  }

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = local.monitor_pipeline_arn
    role_arn = aws_iam_role.monitor_schedule.arn

    sagemaker_pipeline_parameters {
      pipeline_parameter {
        name  = "Day"
        value = var.monitor_day
      }
    }

    retry_policy {
      maximum_event_age_in_seconds = 60
      maximum_retry_attempts       = 0
    }
  }
}
