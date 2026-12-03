# One topic for every alarm of the topic. Only CloudWatch and EventBridge of this account
# may publish into it. An e-mail comes only after you confirm the subscription.

resource "aws_sns_topic" "alerts" {
  name = local.topic_name
}

resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = templatefile("${path.module}/policies/alerts-topic.json.tftpl", {
    topic_arn  = aws_sns_topic.alerts.arn
    account_id = local.account_id
  })
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
