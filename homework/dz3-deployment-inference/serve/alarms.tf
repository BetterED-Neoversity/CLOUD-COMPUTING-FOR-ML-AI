# Two alarms of the plan on the endpoint: server errors and the slow tail. They are the
# condition of a rollback (deployment guardrails) and send a letter through the alerts topic
# of Topic 3. ModelLatency is in microseconds.

# TODO(B): aws_cloudwatch_metric_alarm.errors_5xx — AWS/SageMaker Invocation5XXErrors, Sum over 300 s, dimensions EndpointName and VariantName, above var.errors_5xx_per_5min, missing data notBreaching, actions to local.alerts_topic

# TODO(B): aws_cloudwatch_metric_alarm.latency_p95 — ModelLatency, extended_statistic p95 over 300 s, 2 of 3 periods above var.latency_p95_ms * 1000 (microseconds), missing data notBreaching, actions to local.alerts_topic
