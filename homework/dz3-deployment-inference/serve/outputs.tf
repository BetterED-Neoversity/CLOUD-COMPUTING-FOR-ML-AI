# What later topics read from this stack (README: «Що далі використовують наступні теми»).

output "endpoint" {
  value = {
    name               = local.endpoint_name
    variant_name       = var.variant_name
    execution_role_arn = local.job_role_arn
  }
}

output "front" {
  value = {
    function_name = aws_lambda_function.front.function_name
    log_group     = aws_cloudwatch_log_group.front.name
    function_url  = aws_lambda_function_url.front.function_url
  }
}

output "prediction_log" {
  value = {
    s3_prefix = local.log_prefix
    table     = aws_glue_catalog_table.prediction_log.name
    database  = local.database
    workgroup = local.ingest.athena.workgroup
  }
}

output "replay" {
  value = {
    parameter_name       = aws_ssm_parameter.replay_start.name
    function_name        = aws_lambda_function.replay.function_name
    schedule_name        = aws_scheduler_schedule.replay.name
    switch_schedule_name = try(aws_scheduler_schedule.replay_switch[0].name, null)
    s3_prefix            = local.replay_prefix
  }
}

output "alarms" {
  value = {
    errors_5xx  = aws_cloudwatch_metric_alarm.errors_5xx.alarm_name
    latency_p95 = aws_cloudwatch_metric_alarm.latency_p95.alarm_name
  }
}

# The auto-delete schedules of the real-time endpoint (deploy/rt_ttl.py) run with this role.
output "rt_ttl" {
  value = {
    role_arn    = aws_iam_role.scheduler.arn
    name_prefix = local.realtime_names
  }
}

output "data_bucket" {
  value = local.data_bucket
}

output "name_prefix" {
  value = var.name_prefix
}

# Every IAM policy of the stack as JSON, for IAM Access Analyzer.
output "policy_documents" {
  value = {
    "eta-front-access"     = aws_iam_role_policy.front.policy
    "eta-replay-access"    = aws_iam_role_policy.replay.policy
    "eta-scheduler-access" = aws_iam_role_policy.scheduler.policy
  }
}
