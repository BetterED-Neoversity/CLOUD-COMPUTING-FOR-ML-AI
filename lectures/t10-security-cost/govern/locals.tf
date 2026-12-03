locals {
  account_id = data.aws_caller_identity.current.account_id

  models_bucket  = data.terraform_remote_state.core.outputs.buckets.models
  logs_bucket    = data.terraform_remote_state.core.outputs.buckets.logs
  workgroup      = data.terraform_remote_state.ingest.outputs.athena.workgroup
  knowledge_base = data.terraform_remote_state.rag.outputs.knowledge_base

  guardrail_name           = "${var.name_prefix}-rag-guardrail"
  grounding_guardrail_name = "${var.name_prefix}-rag-grounding"
  data_events_trail_name   = "${var.name_prefix}-data-events"
  analyzer_name            = "${var.name_prefix}-external-access"
  guardrail_parameter      = "/${var.name_prefix}/rag/guardrail"
  # Athena database names take letters, digits and underscores only.
  audit_database = "${replace(var.name_prefix, "-", "_")}_audit"

  # Both trails (management events of core, data events below) write here.
  trail_logs_location = coalesce(var.trail_logs_location, "s3://${local.logs_bucket}/cloudtrail/AWSLogs/${local.account_id}/CloudTrail")
}
