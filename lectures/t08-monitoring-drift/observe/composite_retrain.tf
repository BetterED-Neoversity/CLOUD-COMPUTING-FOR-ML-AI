locals {
  retrain_inputs = [for k in ["mae_cbd", "cbd_fee"] : aws_cloudwatch_metric_alarm.monitor[k].alarm_name if contains(keys(local.monitor_enabled), k)]
}

moved {
  from = aws_cloudwatch_composite_alarm.retrain
  to   = aws_cloudwatch_composite_alarm.retrain[0]
}

resource "aws_cloudwatch_composite_alarm" "retrain" {
  count             = var.composite_alarms_enabled ? 1 : 0
  alarm_name        = local.alarm.retrain
  alarm_description = "Quality on CBD or the regime of the data changed: the rule ${local.p}-eta-retrain starts the pipeline of Topic 7 when this goes to ALARM."
  alarm_rule        = join(" OR ", [for name in local.retrain_inputs : "ALARM(\"${name}\")"])
  alarm_actions     = [aws_sns_topic.alerts.arn]
  ok_actions        = [aws_sns_topic.alerts.arn]

  lifecycle {
    precondition {
      condition     = length(local.retrain_inputs) > 0
      error_message = "calibration.csv gives no threshold for MAE:CBD or CbdFeeShare, so there is nothing to combine."
    }
  }
}
