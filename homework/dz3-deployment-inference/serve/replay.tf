# The replay loader of homework 3: every 5 minutes it sends the TLC trips of one replay day
# to the front through the Function URL. Replay day = ReplayStart + whole days since the
# parameter was set; each trip goes at its own UTC time of day.
# Topics 7 and 8 need days of endpoint metrics, so it is switched on at step 2 and lives
# until the end of homework 4 (EndDate of the schedule).

resource "aws_ssm_parameter" "replay_start" {
  name        = local.replay_param
  description = "ReplayStart: the TLC day that the replay sent when this value was set. Replay day = value + whole real days since LastModifiedDate."
  type        = "String"
  value       = var.replay_start

  # make replay-on, the January switch and Topic 8 change it; Terraform does not fight them
  lifecycle {
    ignore_changes = [value]
  }
}

resource "aws_cloudwatch_log_group" "replay" {
  name              = local.replay_log_group
  retention_in_days = var.log_retention_days
  tags = {
    component = "observability"
  }
}

resource "aws_lambda_function" "replay" {
  function_name = local.replay_name
  role          = aws_iam_role.replay.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  architectures = ["x86_64"]
  memory_size   = 256
  timeout       = 120

  image_config {
    command = ["tlc_prep.replay.handler"]
  }

  logging_config {
    log_format            = "JSON"
    log_group             = aws_cloudwatch_log_group.replay.name
    application_log_level = "INFO"
    system_log_level      = "INFO"
  }

  environment {
    variables = {
      REPLAY_PARAMETER = aws_ssm_parameter.replay_start.name
      DATA_BUCKET      = local.data_bucket
      REPLAY_PREFIX    = local.replay_prefix
      FRONT_URL        = aws_lambda_function_url.front.function_url
      WINDOW_MINUTES   = "5"
      BATCH_SIZE       = tostring(var.max_instances)
    }
  }

  depends_on = [aws_iam_role_policy.replay]
}

resource "aws_scheduler_schedule" "replay" {
  name                = local.replay_name
  description         = "Replay of TLC trips into ${local.front_name} every 5 minutes (homework 3 to homework 4)."
  schedule_expression = "rate(5 minutes)"
  end_date            = var.replay_end_date
  state               = var.replay_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.replay.arn
    role_arn = aws_iam_role.scheduler.arn
    # the scheduled time, not the moment of delivery: windows of 5 minutes never overlap.
    # A literal string: jsonencode writes < > as \u003c \u003e, and Scheduler then sends the text unchanged
    input = "{\"scheduled_time\": \"<aws.scheduler.scheduled-time>\"}"

    retry_policy {
      maximum_retry_attempts       = 0
      maximum_event_age_in_seconds = 300
    }
  }
}

# The switch homework 4 relies on: on the first day of week 4 ReplayStart becomes 2025-01-03.
resource "aws_scheduler_schedule" "replay_switch" {
  count               = var.replay_switch_at == null ? 0 : 1
  name                = "${local.replay_name}-jan"
  description         = "One-time switch of ReplayStart to ${var.replay_switch_to} (start of homework 4)."
  schedule_expression = "at(${var.replay_switch_at})"
  # Terraform owns this schedule, so it stays after it fires and make down deletes it
  action_after_completion = "NONE"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:ssm:putParameter"
    role_arn = aws_iam_role.scheduler.arn
    input = jsonencode({
      Name      = aws_ssm_parameter.replay_start.name
      Value     = var.replay_switch_to
      Type      = "String"
      Overwrite = true
    })
  }
}
