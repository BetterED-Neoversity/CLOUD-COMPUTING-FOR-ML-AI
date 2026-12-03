# Two alarms into the SNS topic of the stack ingest (Topic 3): no new topic, no new
# subscription to confirm. Together with Topic 8 keep within the free 10 alarms.

resource "aws_cloudwatch_metric_alarm" "throttles" {
  alarm_name          = local.throttles_alarm
  alarm_description   = "Bedrock throttled calls of the RAG profile: check max_tokens and the tokens-per-minute quota."
  namespace           = "AWS/Bedrock"
  metric_name         = "InvocationThrottles"
  dimensions          = { ModelId = coalesce(var.throttle_metric_model_id, aws_bedrock_inference_profile.llm.arn) }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [local.ingest.alerts.topic_arn]
}

# The EMF metric of the API function: the calculated $ of every answer. One metric, one
# dimension: tokens, latency and time to first token already come free in AWS/Bedrock.
resource "aws_cloudwatch_metric_alarm" "daily_cost" {
  alarm_name          = local.cost_alarm
  alarm_description   = "Calculated cost of the RAG service in one day reached the limit."
  namespace           = local.metric_ns
  metric_name         = "CostUSD"
  dimensions          = { Function = local.api_function }
  statistic           = "Sum"
  period              = 86400
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = var.daily_cost_alarm_usd
  treat_missing_data  = "notBreaching"
  alarm_actions       = [local.ingest.alerts.topic_arn]
}
