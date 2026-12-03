locals {
  account_id = data.aws_caller_identity.current.account_id
  core       = data.terraform_remote_state.core.outputs
  ingest     = data.terraform_remote_state.ingest.outputs
  p          = var.name_prefix

  # bucket names come from the earlier stacks, never from a pattern
  data_bucket  = local.ingest.data_bucket
  job_role_arn = local.core.roles.sagemaker_job
  job_role     = element(split("/", local.job_role_arn), length(split("/", local.job_role_arn)) - 1)
  database     = local.ingest.athena.database
  alerts_topic = local.ingest.alerts.topic_arn

  endpoint_name = var.endpoint_name != "" ? var.endpoint_name : "${local.p}-eta"
  # SageMaker keeps endpoint names in lower case inside ARNs
  endpoint_arn = "arn:aws:sagemaker:${var.region}:${local.account_id}:endpoint/${lower(local.endpoint_name)}"

  front_name       = "${local.p}-eta-front"
  front_log_group  = "/aws/lambda/${local.front_name}"
  replay_name      = "${local.p}-eta-replay"
  replay_log_group = "/aws/lambda/${local.replay_name}"
  scheduler_role   = "${local.p}-eta-scheduler"

  log_prefix     = "predictions/green/"
  replay_prefix  = "features/replay/green/"
  replay_param   = "/${local.p}/eta/replay-start"
  log_table      = "prediction_log"
  realtime_names = "${local.p}-eta-rt"

  alarm = {
    errors  = "${local.p}-serve-5xx"
    latency = "${local.p}-serve-latency-p95"
  }

  policy_vars = {
    region        = var.region
    account_id    = local.account_id
    data_bucket   = local.data_bucket
    log_prefix    = local.log_prefix
    replay_prefix = local.replay_prefix
    endpoint_arn  = local.endpoint_arn
    front_arn     = "arn:aws:lambda:${var.region}:${local.account_id}:function:${local.front_name}"
    replay_arn    = "arn:aws:lambda:${var.region}:${local.account_id}:function:${local.replay_name}"
    front_logs    = "arn:aws:logs:${var.region}:${local.account_id}:log-group:${local.front_log_group}"
    replay_logs   = "arn:aws:logs:${var.region}:${local.account_id}:log-group:${local.replay_log_group}"
    param_arn     = "arn:aws:ssm:${var.region}:${local.account_id}:parameter${local.replay_param}"
    realtime      = local.realtime_names
    endpoint_logs = "arn:aws:logs:${var.region}:${local.account_id}:log-group:/aws/sagemaker/Endpoints/${local.p}-*"
  }
}
