locals {
  account_id = data.aws_caller_identity.current.account_id
  core       = data.terraform_remote_state.core.outputs
  ingest     = data.terraform_remote_state.ingest.outputs
  serve      = data.terraform_remote_state.serve.outputs
  pipeline   = data.terraform_remote_state.pipeline.outputs

  data_bucket = local.core.buckets.data
  # role/tlc-sagemaker-job -> tlc-sagemaker-job
  job_role_name = element(split("/", local.core.roles.sagemaker_job), length(split("/", local.core.roles.sagemaker_job)) - 1)

  endpoint      = local.serve.endpoint.name
  variant       = local.serve.endpoint.variant_name
  front_log     = local.serve.front.log_group
  log_prefix    = trim(local.serve.prediction_log.s3_prefix, "/")
  dlq_name      = local.ingest.queue.dlq_name
  dlq_alarm     = local.ingest.alerts.alarm_name
  train_arn     = local.pipeline.pipeline.arn
  endpoint_dims = { EndpointName = local.endpoint, VariantName = local.variant }

  p                 = var.name_prefix
  topic_name        = "${local.p}-observe-alerts"
  dashboard_name    = "${local.p}-eta"
  monitor_namespace = "${local.p}/eta-monitor"
  front_namespace   = "${local.p}/eta-front"
  monitor_pipeline  = "${local.p}-eta-monitor"
  # pipeline ARNs carry the name in lower case
  monitor_pipeline_arn = "arn:aws:sagemaker:${var.region}:${local.account_id}:pipeline/${lower(local.monitor_pipeline)}"

  alarm = {
    latency   = "${local.p}-eta-latency-p95"
    errors    = "${local.p}-eta-5xx"
    anomaly   = "${local.p}-eta-invocations-anomaly"
    distance  = "${local.p}-eta-drift-distance"
    predicted = "${local.p}-eta-drift-prediction"
    mae_cbd   = "${local.p}-eta-mae-cbd"
    cbd_fee   = "${local.p}-eta-cbd-fee-share"
    retrain   = "${local.p}-eta-retrain-needed"
    degraded  = "${local.p}-eta-service-degraded"
  }

  # calibration.csv -> one row per signal: "DriftPSI:pair_median_distance", "MAE:CBD", "CbdFeeShare:"
  calibration = {
    for r in csvdecode(file("${path.module}/${var.calibration_csv}")) :
    "${r.signal}:${r.feature}${r.slice}" => r if r.threshold != ""
  }

  # the excluded days of the anomaly band (scripts/exclusions.py); none until the file exists
  detector_file = "${path.module}/${var.anomaly_detector_file}"
  excluded      = fileexists(local.detector_file) ? jsondecode(file(local.detector_file)).Configuration.ExcludedTimeRanges : []
}
