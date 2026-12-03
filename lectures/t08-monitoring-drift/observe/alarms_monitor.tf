# Data and model layers: the metrics the monitoring job publishes once a day with the time of
# its run. Thresholds and M of N come from calibration.csv; a signal without a threshold has
# no alarm (only its dashboard panel). Period × evaluation periods may not exceed 7 days.

locals {
  monitor_alarms = {
    distance = {
      key = "DriftPSI:pair_median_distance", metric = "DriftPSI", dims = { Feature = "pair_median_distance" }
      # a missed run leaves the alarm without data: INSUFFICIENT_DATA, visible on the dashboard
      missing = "missing", actions = true
      what    = "PSI of pair_median_distance against train_stats.json"
    }
    predicted = {
      key     = "DriftPSI:prediction", metric = "DriftPSI", dims = { Feature = "prediction" }
      missing = "missing", actions = true
      what    = "PSI of the predictions against v1 on October-November 2024"
    }
    mae_cbd = {
      key = "MAE:CBD", metric = "MAE", dims = { Slice = "CBD" }
      # a missed run keeps the state: no retraining, and no fall to OK that the next point would undo
      missing = "ignore", actions = false
      what    = "MAE on CBD trips, minutes"
    }
    cbd_fee = {
      key     = "CbdFeeShare:", metric = "CbdFeeShare", dims = {}
      missing = "ignore", actions = false
      what    = "share of trips with cbd_congestion_fee > 0: the regime of the data changed"
    }
  }
  # only the signals calibration.csv gives a threshold
  monitor_enabled = { for k, a in local.monitor_alarms : k => a if contains(keys(local.calibration), a.key) }
}

resource "aws_cloudwatch_metric_alarm" "monitor" {
  for_each = local.monitor_enabled

  alarm_name          = local.alarm[each.key]
  alarm_description   = "${each.value.what} above ${local.calibration[each.value.key].threshold} in ${local.calibration[each.value.key].datapoints_to_alarm} of ${local.calibration[each.value.key].evaluation_periods} days (calibration.csv)."
  namespace           = local.monitor_namespace
  metric_name         = each.value.metric
  dimensions          = length(each.value.dims) > 0 ? each.value.dims : null
  statistic           = "Maximum"
  period              = 86400
  evaluation_periods  = tonumber(local.calibration[each.value.key].evaluation_periods)
  datapoints_to_alarm = tonumber(local.calibration[each.value.key].datapoints_to_alarm)
  threshold           = tonumber(local.calibration[each.value.key].threshold)
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = each.value.missing
  # drift goes to people; the two retraining signals act through the composite alarm
  alarm_actions = each.value.actions ? [aws_sns_topic.alerts.arn] : []
  ok_actions    = each.value.actions ? [aws_sns_topic.alerts.arn] : []

  lifecycle {
    precondition {
      condition     = 86400 * tonumber(local.calibration[each.value.key].evaluation_periods) <= 604800
      error_message = "Period × EvaluationPeriods may not exceed 604 800 s: with a daily metric N is at most 7."
    }
  }
}
