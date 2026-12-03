# Two alarms of the plan on the endpoint: server errors and the slow tail. They are the
# condition of a rollback (deployment guardrails) and send a letter through the alerts topic
# of Topic 3. ModelLatency is in microseconds.

resource "aws_cloudwatch_metric_alarm" "errors_5xx" {
  alarm_name          = local.alarm.errors
  alarm_description   = "More than ${var.errors_5xx_per_5min} server errors of ${local.endpoint_name} in 5 minutes: read /aws/sagemaker/Endpoints/${local.endpoint_name}."
  namespace           = "AWS/SageMaker"
  metric_name         = "Invocation5XXErrors"
  dimensions          = { EndpointName = local.endpoint_name, VariantName = var.variant_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = var.errors_5xx_per_5min
  comparison_operator = "GreaterThanThreshold"
  # a serverless endpoint without calls sends no points: silence is not an error
  treat_missing_data = "notBreaching"
  alarm_actions      = [local.alerts_topic]
  ok_actions         = [local.alerts_topic]
}

resource "aws_cloudwatch_metric_alarm" "latency_p95" {
  alarm_name          = local.alarm.latency
  alarm_description   = "p95 of ModelLatency of ${local.endpoint_name} above ${var.latency_p95_ms} ms in 2 of 3 five-minute periods."
  namespace           = "AWS/SageMaker"
  metric_name         = "ModelLatency"
  dimensions          = { EndpointName = local.endpoint_name, VariantName = var.variant_name }
  extended_statistic  = "p95"
  period              = 300
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = var.latency_p95_ms * 1000
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [local.alerts_topic]
  ok_actions          = [local.alerts_topic]
}
