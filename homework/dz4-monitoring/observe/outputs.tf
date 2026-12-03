# What later topics and the homework read (README: «Що далі використовують наступні теми»).

output "topic_arn" {
  value = aws_sns_topic.alerts.arn
}

output "dashboard_name" {
  value = aws_cloudwatch_dashboard.eta.dashboard_name
}

output "alarms" {
  value = local.alarm
}

output "namespaces" {
  value = { monitor = local.monitor_namespace, front = local.front_namespace }
}

output "monitor_pipeline" {
  value = { name = local.monitor_pipeline, arn = local.monitor_pipeline_arn, schedule = aws_scheduler_schedule.monitor.name }
}

output "retrain_rule" {
  value = "${local.p}-eta-retrain"
}

# Every IAM policy of the stack as JSON, for the README.
output "policy_documents" {
  value = {
    "alerts-topic"           = aws_sns_topic_policy.alerts.policy
    "retrain-trust"          = aws_iam_role.retrain.assume_role_policy
    "retrain-start"          = aws_iam_role_policy.retrain.policy
    "monitor-schedule-trust" = aws_iam_role.monitor_schedule.assume_role_policy
    "monitor-schedule-start" = aws_iam_role_policy.monitor_schedule.policy
  }
}

# Everything the Python scripts need, so that `make env` reads one stack (monitor.env).
output "for_scripts" {
  value = {
    DATA_BUCKET           = local.data_bucket
    MODELS_BUCKET         = local.core.buckets.models
    JOB_ROLE_ARN          = local.core.roles.sagemaker_job
    PIPELINE_ROLE_ARN     = local.core.roles.sagemaker_job
    TRAIN_PIPELINE        = local.pipeline.pipeline.name
    CD_FUNCTION           = local.pipeline.cd.function_name
    ROLLBACK_PARAMETER    = local.pipeline.cd.rollback_parameter
    ENDPOINT              = local.endpoint
    VARIANT               = local.variant
    FRONT_LOG_GROUP       = local.front_log
    PREDICTION_LOG_PREFIX = local.log_prefix
    PREDICTION_LOG_TABLE  = local.serve.prediction_log.table
    REPLAY_PARAMETER      = local.serve.replay.parameter_name
    ATHENA_WORKGROUP      = local.ingest.athena.workgroup
    ATHENA_DATABASE       = local.ingest.athena.database
    ATHENA_TRIPS_TABLE    = local.ingest.athena.tables.validated_green
    MONITOR_NAMESPACE     = local.monitor_namespace
    MONITOR_PIPELINE      = local.monitor_pipeline
  }
}
