locals {
  account_id = data.aws_caller_identity.current.account_id
  core       = data.terraform_remote_state.core.outputs

  data_bucket     = local.core.buckets.data
  data_bucket_arn = "arn:aws:s3:::${local.data_bucket}"
  # role/tlc-lambda-validator -> tlc-lambda-validator
  validator_role_arn  = local.core.roles.lambda_validator
  validator_role_name = element(split("/", local.validator_role_arn), length(split("/", local.validator_role_arn)) - 1)

  dataset       = "green"
  function_name = "${var.name_prefix}-validator"
  log_group     = "/aws/lambda/${local.function_name}"
  queue_name    = "${var.name_prefix}-ingest"
  dlq_name      = "${var.name_prefix}-ingest-dlq"
  topic_name    = "${var.name_prefix}-ingest-alerts"
  alarm_name    = "${var.name_prefix}-ingest-dlq-not-empty"
  workgroup     = "${var.name_prefix}-lake"
  # Glue and Athena names take underscores: tlc -> tlc_lake, tlc-student -> tlc_student_lake
  database = "${replace(var.name_prefix, "-", "_")}_lake"

  manifests_prefix         = "validated/manifests/${local.dataset}/"
  dataset_manifests_prefix = "curated/manifests/${local.dataset}/"
}
