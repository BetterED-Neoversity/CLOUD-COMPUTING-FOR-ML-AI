# The first alarm of the course: a message in the DLQ means a file the validator
# could not process five times. An e-mail comes only after you confirm the
# subscription from the letter of AWS.

resource "aws_sns_topic" "alerts" {
  name = local.topic_name
  tags = {
    component = "observability"
  }
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name        = local.alarm_name
  alarm_description = "A file failed ${var.max_receive_count} times and is in ${local.dlq_name}: read the reason in the log group ${local.log_group}."
  namespace         = "AWS/SQS"
  metric_name       = "ApproximateNumberOfMessagesVisible"
  dimensions = {
    QueueName = aws_sqs_queue.dlq.name
  }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  # An empty queue that nobody touches sends no metrics: no data is not an alarm.
  treat_missing_data = "notBreaching"
  alarm_actions      = [aws_sns_topic.alerts.arn]
  ok_actions         = [aws_sns_topic.alerts.arn]
  tags = {
    component = "observability"
  }
}
