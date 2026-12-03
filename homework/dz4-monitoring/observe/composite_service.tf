moved {
  from = aws_cloudwatch_composite_alarm.degraded
  to   = aws_cloudwatch_composite_alarm.degraded[0]
}

resource "aws_cloudwatch_composite_alarm" "degraded" {
  count             = var.composite_alarms_enabled ? 1 : 0
  alarm_name        = local.alarm.degraded
  alarm_description = "Latency, server errors or the volume of calls of ${local.endpoint} is off: one e-mail instead of three. Runbook: runbook.md."
  alarm_rule = join(" OR ", [
    "ALARM(\"${aws_cloudwatch_metric_alarm.latency.alarm_name}\")",
    "ALARM(\"${aws_cloudwatch_metric_alarm.errors.alarm_name}\")",
    "ALARM(\"${aws_cloudwatch_metric_alarm.invocations_anomaly.alarm_name}\")",
  ])
  alarm_actions = [aws_sns_topic.alerts.arn]
  ok_actions    = [aws_sns_topic.alerts.arn]
}
