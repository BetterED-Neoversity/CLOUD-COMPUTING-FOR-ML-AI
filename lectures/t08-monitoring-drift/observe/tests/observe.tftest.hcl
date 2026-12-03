# Offline test of the stack: a mock provider, `command = plan`, nothing is created and no
# AWS account is needed. The states of core, ingest, serve and pipeline are replaced by the
# outputs these stacks publish.
#   terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
      arn        = "arn:aws:iam::111122223333:user/student"
    }
  }
}

override_data {
  target          = data.terraform_remote_state.core
  override_during = plan
  values = {
    outputs = {
      buckets = { data = "tlc-data-student-12345", models = "tlc-models-student-12345", logs = "tlc-logs-student-12345" }
      roles   = { sagemaker_job = "arn:aws:iam::111122223333:role/tlc-sagemaker-job" }
    }
  }
}

override_data {
  target          = data.terraform_remote_state.ingest
  override_during = plan
  values = {
    outputs = {
      queue  = { dlq_name = "tlc-ingest-dlq" }
      athena = { workgroup = "tlc-lake", database = "tlc_lake", tables = { validated_green = "validated_green" } }
      alerts = { alarm_name = "tlc-ingest-dlq-not-empty", topic_arn = "arn:aws:sns:us-east-1:111122223333:tlc-ingest-alerts" }
    }
  }
}

override_data {
  target          = data.terraform_remote_state.serve
  override_during = plan
  values = {
    outputs = {
      endpoint       = { name = "tlc-eta", variant_name = "AllTraffic" }
      front          = { function_name = "tlc-eta-front", log_group = "/aws/lambda/tlc-eta-front" }
      prediction_log = { s3_prefix = "predictions/log/", table = "prediction_log" }
      replay         = { parameter_name = "/tlc/eta/replay-start" }
    }
  }
}

override_data {
  target          = data.terraform_remote_state.pipeline
  override_during = plan
  values = {
    outputs = {
      pipeline = { name = "tlc-eta-train", arn = "arn:aws:sagemaker:us-east-1:111122223333:pipeline/tlc-eta-train" }
      cd       = { function_name = "tlc-eta-cd", rollback_parameter = "/tlc/eta/previous-model-package-arn" }
    }
  }
}

# ARNs the mock would make random get real shapes where a policy or a rule uses them.
override_resource {
  target          = aws_sns_topic.alerts
  override_during = plan
  values          = { arn = "arn:aws:sns:us-east-1:111122223333:tlc-observe-alerts" }
}

override_resource {
  target          = aws_iam_policy.monitor_job
  override_during = plan
  values          = { arn = "arn:aws:iam::111122223333:policy/tlc-eta-monitor-job" }
}

# Values an assertion depends on are set here, so that your own terraform.tfvars does not change the test.
variables {
  composite_alarms_enabled = true
  monitor_schedule_enabled = true
  monitor_schedule_end     = "2099-01-01T00:00:00Z"
  retrain_rule_enabled     = true
  owner                    = "student"
  state_bucket             = "tlc-tfstate-student-12345"
  alert_email              = "student@example.com"
  calibration_csv          = "tests/calibration.test.csv"
  anomaly_detector_file    = "tests/anomaly-detector.test.json"
  latency_p95_ms           = 500
}

run "own_account_defaults" {
  command = plan

  assert {
    condition     = aws_sns_topic.alerts.name == "tlc-observe-alerts" && aws_cloudwatch_dashboard.eta.dashboard_name == "tlc-eta"
    error_message = "with the default prefix the names are the plan's"
  }

  assert {
    condition = (
      jsondecode(aws_sns_topic_policy.alerts.policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "111122223333" &&
      length(jsondecode(aws_sns_topic_policy.alerts.policy).Statement[0].Principal.Service) == 2
    )
    error_message = "only CloudWatch and EventBridge of this account publish into the topic"
  }

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 1
    error_message = "with alert_email the topic gets an e-mail subscription"
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.latency.extended_statistic == "p95" && aws_cloudwatch_metric_alarm.latency.threshold == 500000
    error_message = "p95, not Average, and the threshold in microseconds (500 ms = 500 000 µs)"
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.invocations_anomaly.threshold_metric_id == "ad1" &&
      aws_cloudwatch_metric_alarm.invocations_anomaly.comparison_operator == "LessThanLowerOrGreaterThanUpperThreshold" &&
      aws_cloudwatch_metric_alarm.invocations_anomaly.treat_missing_data == "breaching"
    )
    error_message = "the band alarm compares with ad1 on both sides and treats silence as a failure"
  }

  assert {
    condition = alltrue([
      for q in aws_cloudwatch_metric_alarm.invocations_anomaly.metric_query :
      q.id != "m1" || (q.metric[0].metric_name == "Invocations" && keys(q.metric[0].dimensions) == tolist(["EndpointName", "VariantName"]))
    ])
    error_message = "the band stands on Invocations with EndpointName and VariantName only: no ModelVersion"
  }

  assert {
    condition = alltrue([
      for q in aws_cloudwatch_metric_alarm.invocations_anomaly.metric_query : q.id != "m1" || q.metric[0].period == 3600
    ]) && aws_cloudwatch_metric_alarm.invocations_anomaly.datapoints_to_alarm == 2
    error_message = "calls per hour: the replay sends one request per 5-minute window, so 5 minutes hold 0 or 1"
  }

  assert {
    condition = (
      length(jsondecode(terraform_data.anomaly_detector.input.detector).Configuration.ExcludedTimeRanges) == 3 &&
      jsondecode(terraform_data.anomaly_detector.input.detector).SingleMetricAnomalyDetector.Stat == "Sum"
    )
    error_message = "the detector gets the excluded days of anomaly-detector.json and the statistic of the alarm"
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.monitor) == 4
    error_message = "four monitoring alarms when calibration.csv gives four thresholds"
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.monitor["distance"].period == 86400 &&
      aws_cloudwatch_metric_alarm.monitor["distance"].evaluation_periods == 3 &&
      aws_cloudwatch_metric_alarm.monitor["distance"].datapoints_to_alarm == 2 &&
      aws_cloudwatch_metric_alarm.monitor["distance"].threshold == 0.048 &&
      aws_cloudwatch_metric_alarm.monitor["distance"].namespace == "tlc/eta-monitor"
    )
    error_message = "daily period, 2 of 3 and the threshold of calibration.csv"
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.monitor["mae_cbd"].treat_missing_data == "ignore" &&
      length(aws_cloudwatch_metric_alarm.monitor["mae_cbd"].alarm_actions) == 0 &&
      aws_cloudwatch_metric_alarm.monitor["mae_cbd"].dimensions.Slice == "CBD"
    )
    error_message = "a missed run keeps the state; the retraining signals act through the composite alarm"
  }

  assert {
    condition     = aws_cloudwatch_composite_alarm.retrain[0].alarm_rule == "ALARM(\"tlc-eta-mae-cbd\") OR ALARM(\"tlc-eta-cbd-fee-share\")"
    error_message = "retraining needed = quality on CBD OR the regime of the data"
  }

  assert {
    condition     = strcontains(aws_cloudwatch_composite_alarm.degraded[0].alarm_rule, "tlc-eta-latency-p95") && strcontains(aws_cloudwatch_composite_alarm.degraded[0].alarm_rule, "tlc-eta-invocations-anomaly")
    error_message = "service degraded combines latency, errors and the anomaly band"
  }

  assert {
    condition = (
      jsondecode(aws_cloudwatch_event_rule.retrain.event_pattern).source == ["aws.cloudwatch"] &&
      jsondecode(aws_cloudwatch_event_rule.retrain.event_pattern)["detail-type"] == ["CloudWatch Alarm State Change"] &&
      contains(jsondecode(aws_cloudwatch_event_rule.retrain.event_pattern).detail.state.value, jsondecode(file("${path.module}/../events/alarm-state-change.json")).detail.state.value) &&
      !contains(jsondecode(aws_cloudwatch_event_rule.retrain.event_pattern).detail.state.value, jsondecode(file("${path.module}/../events/alarm-state-change-ok.json")).detail.state.value) &&
      jsondecode(aws_cloudwatch_event_rule.retrain.event_pattern).detail.previousState.value == [{ "anything-but" = "ALARM" }] &&
      jsondecode(aws_cloudwatch_event_rule.retrain.event_pattern).resources == ["arn:aws:cloudwatch:us-east-1:111122223333:alarm:tlc-eta-retrain-needed"]
    )
    error_message = "the rule reacts only to the transition of the composite alarm into ALARM"
  }

  assert {
    condition = (
      aws_cloudwatch_event_target.retrain.arn == "arn:aws:sagemaker:us-east-1:111122223333:pipeline/tlc-eta-train" &&
      contains([for p in aws_cloudwatch_event_target.retrain.sagemaker_pipeline_target[0].pipeline_parameter_list : "${p.name}=${p.value}"], "TrainFrom=2025-01-05") &&
      contains([for p in aws_cloudwatch_event_target.retrain.sagemaker_pipeline_target[0].pipeline_parameter_list : "${p.name}=${p.value}"], "NewMonthManifest=validated/manifests/green/2025-02.json")
    )
    error_message = "the alarm starts eta-train of Topic 7 with the key of the February manifest (no s3://) and TrainFrom = 2025-01-05"
  }

  assert {
    condition     = jsondecode(aws_iam_role_policy.retrain.policy).Statement[0].Resource == "arn:aws:sagemaker:us-east-1:111122223333:pipeline/tlc-eta-train"
    error_message = "the rule's role starts one pipeline, not any"
  }

  assert {
    condition     = aws_scheduler_schedule.monitor.target[0].arn == "arn:aws:sagemaker:us-east-1:111122223333:pipeline/tlc-eta-monitor" && aws_scheduler_schedule.monitor.state == "ENABLED" && one(aws_scheduler_schedule.monitor.target[0].sagemaker_pipeline_parameters[0].pipeline_parameter).value == "latest"
    error_message = "the schedule starts the monitoring pipeline once a day"
  }

  assert {
    condition = (
      jsondecode(aws_iam_policy.monitor_job.policy).Statement[0].Condition.StringEquals["cloudwatch:namespace"] == "tlc/eta-monitor" &&
      aws_iam_role_policy_attachment.monitor_job.role == "tlc-sagemaker-job"
    )
    error_message = "the job publishes only into its namespace; the policy is attached to the core role, core is not edited"
  }

  assert {
    condition = (
      [for s in jsondecode(aws_iam_policy.monitor_job.policy).Statement : s.Condition.StringEquals["aws:RequestTag/course"] if s.Sid == "PipelineCreatesJobsOnlyWithTheCourseTag"][0] == "cloud-ml" &&
      output.for_scripts.PIPELINE_ROLE_ARN == "arn:aws:iam::111122223333:role/tlc-sagemaker-job"
    )
    error_message = "the pipeline runs with the core job role and creates processing jobs only with the course tag (pipelines name them pipelines-…)"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_policy.monitor_job.policy).Statement : !contains(flatten([s.Action]), "s3:DeleteObject")
    ])
    error_message = "the jobs never delete data"
  }

  assert {
    condition     = aws_cloudwatch_log_data_protection_policy.front.log_group_name == "/aws/lambda/tlc-eta-front"
    error_message = "the data protection policy goes on the front's log group"
  }

  assert {
    condition     = aws_iam_role.retrain.permissions_boundary == null && aws_iam_role.monitor_schedule.permissions_boundary == null
    error_message = "no boundary in your own account"
  }

  assert {
    condition     = output.for_scripts.MONITOR_NAMESPACE == "tlc/eta-monitor" && output.for_scripts.PREDICTION_LOG_PREFIX == "predictions/log"
    error_message = "the scripts get the namespace and the log prefix from one place"
  }

  assert {
    condition     = length(jsondecode(aws_cloudwatch_dashboard.eta.dashboard_body).widgets) == 8
    error_message = "eight panels: service, data, drift, model, alarm states"
  }
}

run "course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
    alert_email              = ""
    monitor_schedule_end     = "2099-01-01T00:00:00Z"
    composite_alarms_enabled = false
    monitor_schedule_enabled = false
    retrain_rule_enabled     = false
  }

  assert {
    condition     = aws_scheduler_schedule.monitor.end_date == "2099-01-01T00:00:00Z"
    error_message = "the daily paid run has an end"
  }

  assert {
    condition     = aws_scheduler_schedule.monitor.state == "DISABLED" && aws_cloudwatch_event_rule.retrain.state == "DISABLED"
    error_message = "the homework manual mode disables both automatic executions"
  }

  assert {
    condition = (
      aws_sns_topic.alerts.name == "tlc-student-observe-alerts" &&
      aws_cloudwatch_dashboard.eta.dashboard_name == "tlc-student-eta" &&
      length(aws_cloudwatch_composite_alarm.retrain) == 0 &&
      length(aws_cloudwatch_composite_alarm.degraded) == 0 &&
      aws_cloudwatch_metric_alarm.invocations_anomaly.alarm_name == "tlc-student-eta-invocations-anomaly" &&
      aws_cloudwatch_event_rule.retrain.name == "tlc-student-eta-retrain" &&
      aws_scheduler_schedule.monitor.name == "tlc-student-eta-monitor-daily" &&
      aws_iam_role.retrain.name == "tlc-student-eta-retrain-events" &&
      aws_iam_policy.monitor_job.name == "tlc-student-eta-monitor-job"
    )
    error_message = "every account-unique name starts with the prefix"
  }

  assert {
    condition = (
      aws_iam_role.retrain.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary" &&
      aws_iam_role.monitor_schedule.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary"
    )
    error_message = "every role of the stack carries the boundary"
  }

  assert {
    condition     = jsondecode(aws_iam_policy.monitor_job.policy).Statement[0].Condition.StringEquals["cloudwatch:namespace"] == "tlc-student/eta-monitor"
    error_message = "each student publishes into their own namespace"
  }

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 0
    error_message = "no e-mail, no subscription"
  }
}

run "without_thresholds_no_monitoring_alarm" {
  command = plan

  variables {
    calibration_csv = "tests/calibration.only-fee.csv"
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.monitor) == 1 && contains(keys(aws_cloudwatch_metric_alarm.monitor), "cbd_fee") && aws_cloudwatch_composite_alarm.retrain[0].alarm_rule == "ALARM(\"tlc-eta-cbd-fee-share\")"
    error_message = "a signal without a threshold gets no alarm, and the composite alarm uses what exists"
  }
}

run "eight_days_is_refused" {
  command = plan

  variables {
    calibration_csv = "tests/calibration.eight-days.csv"
  }

  expect_failures = [aws_cloudwatch_metric_alarm.monitor]
}


run "instructor_rehearsal" {
  command = plan

  variables {
    monitor_day              = "2024-12-24"
    monitor_schedule_enabled = true
    retrain_rule_enabled     = true
    retrain_run_tag          = "instructor-t8-rehearsal"
  }

  assert {
    condition = (
      aws_scheduler_schedule.monitor.state == "ENABLED" &&
      aws_cloudwatch_event_rule.retrain.state == "ENABLED" &&
      aws_scheduler_schedule.monitor.target[0].retry_policy[0].maximum_retry_attempts == 0 &&
      aws_cloudwatch_event_target.retrain.retry_policy[0].maximum_retry_attempts == 0
    )
    error_message = "both rehearsal triggers can be enabled with retries disabled"
  }

  assert {
    condition     = one(aws_scheduler_schedule.monitor.target[0].sagemaker_pipeline_parameters[0].pipeline_parameter).value == "2024-12-24"
    error_message = "the instructor schedule can replay one verified historical day"
  }

  assert {
    condition = {
      for parameter in aws_cloudwatch_event_target.retrain.sagemaker_pipeline_target[0].pipeline_parameter_list :
      parameter.name => parameter.value
      } == {
      NewMonthManifest = "validated/manifests/green/2025-02.json"
      TrainFrom        = "2025-01-05"
      RunTag           = "instructor-t8-rehearsal"
    }
    error_message = "all deliveries must carry the same fixed run tag and historical window"
  }
}

run "enabled_schedule_requires_end" {
  command = plan

  variables {
    monitor_schedule_enabled = true
    monitor_schedule_end     = null
  }

  expect_failures = [aws_scheduler_schedule.monitor]
}
