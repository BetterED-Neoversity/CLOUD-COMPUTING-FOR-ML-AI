# One dashboard for the five layers. Panels show what has no alarm too (TargetPSI, the DLQ,
# the EMF metrics by ModelVersion). The provider's dashboard resource takes no tags.

locals {
  ep = ["EndpointName", local.endpoint, "VariantName", local.variant]

  dashboard_alarms = concat(
    [aws_cloudwatch_metric_alarm.latency.alarm_name, aws_cloudwatch_metric_alarm.errors.alarm_name, aws_cloudwatch_metric_alarm.invocations_anomaly.alarm_name, local.dlq_alarm],
    [for alarm in values(aws_cloudwatch_metric_alarm.monitor) : alarm.alarm_name],
    aws_cloudwatch_composite_alarm.degraded[*].alarm_name,
    aws_cloudwatch_composite_alarm.retrain[*].alarm_name,
  )

  widgets = [
    {
      type = "metric", x = 0, y = 0, width = 12, height = 6
      properties = {
        title = "Сервіс: виклики ендпоінта за годину і смуга anomaly detection", region = var.region, view = "timeSeries", period = 3600
        metrics = [
          concat(["AWS/SageMaker", "Invocations"], local.ep, [{ id = "m1", stat = "Sum", label = "Invocations" }]),
          [{ expression = "ANOMALY_DETECTION_BAND(m1, ${var.anomaly_band_width})", id = "ad1", label = "очікувано" }],
        ]
      }
    },
    {
      type = "metric", x = 12, y = 0, width = 12, height = 6
      properties = {
        title = "Сервіс: p95 ModelLatency (мкс) і помилки 5XX", region = var.region, view = "timeSeries", period = 300
        metrics = [
          concat(["AWS/SageMaker", "ModelLatency"], local.ep, [{ stat = "p95", label = "ModelLatency p95, мкс" }]),
          concat(["AWS/SageMaker", "Invocation5XXErrors"], local.ep, [{ stat = "Sum", yAxis = "right", label = "5XX за 5 хв" }]),
        ]
        annotations = { horizontal = [{ value = var.latency_p95_ms * 1000, label = "поріг p95" }] }
      }
    },
    {
      type = "metric", x = 0, y = 6, width = 8, height = 6
      properties = {
        title   = "Сервіс: передбачення за ModelVersion (EMF)", region = var.region, view = "timeSeries", period = 300
        metrics = [[{ expression = "SEARCH('{${local.front_namespace},ModelVersion,service} MetricName=\"Predictions\"', 'Sum', 300)", id = "e1", label = "" }]]
      }
    },
    {
      type = "metric", x = 8, y = 6, width = 8, height = 6
      properties = {
        title   = "Дані: глибина DLQ (тема 3)", region = var.region, view = "timeSeries", period = 60
        metrics = [["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", local.dlq_name, { stat = "Maximum" }]]
      }
    },
    {
      type = "metric", x = 16, y = 6, width = 8, height = 6
      properties = {
        title   = "Дані: частка поїздок з платою CBD", region = var.region, view = "timeSeries", period = 86400
        metrics = [[local.monitor_namespace, "CbdFeeShare", { stat = "Maximum" }]]
      }
    },
    {
      type = "metric", x = 0, y = 12, width = 12, height = 6
      properties = {
        title = "Дрейф: PSI відстані, передбачень і цілі", region = var.region, view = "timeSeries", period = 86400
        metrics = [
          [local.monitor_namespace, "DriftPSI", "Feature", "pair_median_distance", { stat = "Maximum" }],
          [local.monitor_namespace, "DriftPSI", "Feature", "prediction", { stat = "Maximum" }],
          [local.monitor_namespace, "TargetPSI", { stat = "Maximum" }],
        ]
      }
    },
    {
      type = "metric", x = 12, y = 12, width = 12, height = 6
      properties = {
        title   = "Модель: MAE на зрізі CBD, хв", region = var.region, view = "timeSeries", period = 86400
        metrics = [[local.monitor_namespace, "MAE", "Slice", "CBD", { stat = "Maximum" }]]
      }
    },
    {
      type = "alarm", x = 0, y = 18, width = 24, height = 4
      properties = {
        title = "Стан алармів"
        alarms = [for name in local.dashboard_alarms :
        "arn:aws:cloudwatch:${var.region}:${local.account_id}:alarm:${name}"]
      }
    },
  ]
}

resource "aws_cloudwatch_dashboard" "eta" {
  dashboard_name = local.dashboard_name
  dashboard_body = jsonencode({ widgets = local.widgets })
}
