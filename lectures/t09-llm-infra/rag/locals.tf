locals {
  account_id = data.aws_caller_identity.current.account_id
  core       = data.terraform_remote_state.core.outputs
  ingest     = data.terraform_remote_state.ingest.outputs

  data_bucket     = local.core.buckets.data
  data_bucket_arn = "arn:aws:s3:::${local.data_bucket}"

  # Account-unique names, all from the prefix. The vector bucket
  # also carries the owner, as the S3 buckets of core do.
  vector_bucket = "${var.name_prefix}-vectors-${var.owner}"
  vector_index  = "docs"
  kb_name       = "${var.name_prefix}-rag-kb"
  api_function  = "${var.name_prefix}-rag-api"
  sync_function = "${var.name_prefix}-rag-sync"
  sync_queue    = "${var.name_prefix}-rag-sync"
  sync_dlq      = "${var.name_prefix}-rag-sync-dlq"
  docs_rule     = "${var.name_prefix}-rag-docs"
  profile_name  = "${var.name_prefix}-rag-llm"
  kb_log_group  = "/aws/vendedlogs/bedrock/${var.name_prefix}-rag-kb"
  metric_ns     = "TLC/RAG"
  # Written by the stack govern of Topic 10, read by the API at cold start.
  guardrail_param = "/${var.name_prefix}/rag/guardrail"
  throttles_alarm = "${var.name_prefix}-rag-throttles"
  cost_alarm      = "${var.name_prefix}-rag-daily-cost"

  # Bedrock invocation logging is account level: this stack creates it only in your own
  # account; in the course account the platform does, and the teacher gives the log group name.
  # In the course account it is null until that name is set.
  invocation_log_group = (var.manage_account_level
    ? coalesce(var.invocation_log_group_name, "/aws/bedrock/${var.name_prefix}-invocations")
    : (var.invocation_log_group_name != "" ? var.invocation_log_group_name : null)
  )

  # What the application inference profile copies. A system profile ID starts with a
  # geography (us., eu., global. ...); a foundation model ID does not.
  llm_is_system_profile = can(regex("^(us|eu|apac|ca|jp|au|global)\\.", var.llm_model_id))
  llm_base_model_id     = local.llm_is_system_profile ? join(".", slice(split(".", var.llm_model_id), 1, length(split(".", var.llm_model_id)))) : var.llm_model_id
  llm_source_arn = (local.llm_is_system_profile
    ? "arn:aws:bedrock:${var.region}:${local.account_id}:inference-profile/${var.llm_model_id}"
    : "arn:aws:bedrock:${var.region}::foundation-model/${var.llm_model_id}"
  )
  # The foundation model in every Region the profile may route to.
  llm_model_arns = [for r in var.llm_model_regions : "arn:aws:bedrock:${r}::foundation-model/${local.llm_base_model_id}"]

  embedding_model_arn = "arn:aws:bedrock:${var.region}::foundation-model/${var.embedding_model_id}"
}
