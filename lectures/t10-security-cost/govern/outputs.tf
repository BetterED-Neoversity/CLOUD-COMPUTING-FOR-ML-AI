# What homework 5 scripts and the final project read (README: «Що далі використовують наступні теми»).

output "guardrail" {
  value = {
    id        = aws_bedrock_guardrail.rag.guardrail_id
    arn       = aws_bedrock_guardrail.rag.guardrail_arn
    version   = aws_bedrock_guardrail_version.rag.version
    parameter = aws_ssm_parameter.guardrail.name
  }
}

output "grounding_guardrail" {
  value = var.enable_grounding_guardrail ? {
    id      = aws_bedrock_guardrail.grounding[0].guardrail_id
    arn     = aws_bedrock_guardrail.grounding[0].guardrail_arn
    version = aws_bedrock_guardrail_version.grounding[0].version
  } : null
}

output "audit" {
  value = {
    workgroup     = local.workgroup
    database      = aws_glue_catalog_database.audit.name
    table         = aws_glue_catalog_table.cloudtrail.name
    location      = local.trail_table_location
    models_bucket = local.models_bucket
  }
}

output "data_events_trail" {
  value = var.manage_account_level ? aws_cloudtrail.data_events[0].arn : null
}

output "access_analyzer_arn" {
  value = var.manage_account_level ? aws_accessanalyzer_analyzer.external[0].arn : null
}

output "rag" {
  value = {
    knowledge_base_id     = local.knowledge_base.id
    inference_profile_arn = data.terraform_remote_state.rag.outputs.llm.profile_arn
    invocation_log_group  = data.terraform_remote_state.rag.outputs.observability.invocation_log_group
    function_url          = data.terraform_remote_state.rag.outputs.api.function_url
  }
}

# Policies of the execution roles of core, ingest and rag (the RAG Lambda of the security
# question), for `make validate-policies`.
output "policy_documents" {
  value = merge(
    data.terraform_remote_state.core.outputs.policy_documents,
    data.terraform_remote_state.ingest.outputs.policy_documents,
    try(data.terraform_remote_state.rag.outputs.policy_documents, {}),
  )
}
