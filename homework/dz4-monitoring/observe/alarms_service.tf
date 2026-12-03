# Service layer: latency, errors and the volume of calls of the endpoint (Topic 6).
# These three feed the composite alarm «service degraded» and send nothing themselves.

resource "aws_cloudwatch_metric_alarm" "latency" {
  alarm_name        = local.alarm.latency
  alarm_description = "p95 of ModelLatency above ${var.latency_p95_ms} ms in 2 of 3 five-minute periods. ModelLatency is in microseconds."
  namespace         = "AWS/SageMaker"
  metric_name       = "ModelLatency"
  dimensions        = local.endpoint_dims
  # a percentile, not Average: the mean hides the slow tail that users feel
  extended_statistic  = "p95"
  period              = 300
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = var.latency_p95_ms * 1000
  comparison_operator = "GreaterThanThreshold"
  # no calls, no latency points: silence of a serverless endpoint is not slowness
  treat_missing_data = "notBreaching"
}

resource "aws_cloudwatch_metric_alarm" "errors" {
  alarm_name          = local.alarm.errors
  alarm_description   = "Server errors of the endpoint above ${var.errors_5xx_per_5min} in 2 of 3 five-minute periods (the replay sends one request per window)."
  namespace           = "AWS/SageMaker"
  metric_name         = "Invocation5XXErrors"
  dimensions          = local.endpoint_dims
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = var.errors_5xx_per_5min
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
}

resource "aws_cloudwatch_metric_alarm" "invocations_anomaly" {
  alarm_name        = local.alarm.anomaly
  alarm_description = "Calls of the endpoint per hour outside the anomaly detection band in 2 of 3 hours. The replay of homework 3 sends one request per 5-minute window with trips, so a normal hour has up to 12; no ModelVersion, so the series survives a new version."
  # the band is a metric query of the alarm: there is no separate detector resource in the AWS provider
  metric_query {
    id          = "m1"
    return_data = true
    metric {
      namespace   = "AWS/SageMaker"
      metric_name = "Invocations"
      dimensions  = local.endpoint_dims
      stat        = "Sum"
      period      = 3600
    }
  }
  metric_query {
    id          = "ad1"
    expression  = "ANOMALY_DETECTION_BAND(m1, ${var.anomaly_band_width})"
    label       = "Invocations (expected)"
    return_data = true
  }
  threshold_metric_id = "ad1"
  comparison_operator = "LessThanLowerOrGreaterThanUpperThreshold"
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  # an hour without a single call means the replay or the front stopped: the failure to catch
  treat_missing_data = "breaching"
}

# The alarm creates the detector with no excluded days. The provider has no resource for the
# configuration, so the AWS CLI sets it, and deletes the detector on destroy: a detector left
# behind keeps a model trained on a series that no longer exists.
resource "terraform_data" "anomaly_detector" {
  input = {
    region = var.region
    detector = jsonencode({
      SingleMetricAnomalyDetector = {
        Namespace  = "AWS/SageMaker"
        MetricName = "Invocations"
        Dimensions = [for k, v in local.endpoint_dims : { Name = k, Value = v }]
        Stat       = "Sum"
      }
      Configuration = {
        ExcludedTimeRanges = local.excluded
        # replay days follow real UTC time (scripts/exclusions.py)
        MetricTimezone = "UTC"
      }
    })
  }
  # a new alarm or a new list of excluded days runs the command again
  triggers_replace = [aws_cloudwatch_metric_alarm.invocations_anomaly.arn, jsonencode(local.excluded)]

  provisioner "local-exec" {
    command     = "aws cloudwatch put-anomaly-detector --region \"$REGION\" --cli-input-json \"$DETECTOR\""
    environment = { REGION = self.input.region, DETECTOR = self.input.detector }
  }

  provisioner "local-exec" {
    when        = destroy
    command     = "aws cloudwatch delete-anomaly-detector --region \"$REGION\" --single-metric-anomaly-detector \"$METRIC\""
    environment = { REGION = self.input.region, METRIC = jsonencode(jsondecode(self.input.detector).SingleMetricAnomalyDetector) }
  }
}
