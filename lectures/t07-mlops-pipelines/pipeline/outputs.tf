# What the lab and later topics read from this stack (README: «Що далі використовують наступні теми»).

output "pipeline" {
  value = {
    name = local.pipeline_name
    arn  = local.pipeline_arn
  }
}

output "roles" {
  value = {
    pipeline = aws_iam_role.pipeline.arn
    trigger  = aws_iam_role.trigger.arn
    deploy   = aws_iam_role.deploy.arn
    ci       = local.ci_enabled ? aws_iam_role.ci[0].arn : null
  }
}

output "rules" {
  value = {
    new_month = aws_cloudwatch_event_rule.new_month.name
    approved  = aws_cloudwatch_event_rule.approved.name
    failed    = aws_cloudwatch_event_rule.failed.name
    trigger   = aws_cloudwatch_event_rule.new_month.state
  }
}

output "alerts" {
  value = {
    topic_arn = aws_sns_topic.alerts.arn
  }
}

# Topic 8 reads pipeline = { name, arn } and cd = { function_name, rollback_parameter }: keep these names.
output "cd" {
  value = {
    function_name      = aws_lambda_function.deploy.function_name
    rollback_parameter = aws_ssm_parameter.previous.name
    function_arn       = aws_lambda_function.deploy.arn
    log_group          = aws_cloudwatch_log_group.deploy.name
  }
}

output "parameters" {
  value = {
    previous_model_package_arn = aws_ssm_parameter.previous.name
    current_model_package_arn  = aws_ssm_parameter.current.name
  }
}

output "endpoint" {
  value = {
    name         = local.endpoint_name
    variant_name = local.variant_name
  }
}

output "oidc_provider_arn" {
  value = try(local.github_provider_arn, null)
}

# `make config` writes this into out/config.json for python -m eta_train.
output "pipeline_config" {
  value = {
    region               = var.region
    owner                = var.owner
    name_prefix          = var.name_prefix
    pipeline_name        = local.pipeline_name
    pipeline_role_arn    = aws_iam_role.pipeline.arn
    job_role_arn         = local.job_role_arn
    data_bucket          = local.data_bucket
    models_bucket        = local.models_bucket
    processing_image_uri = var.processing_image_uri
    model_package_group  = local.group_name
    endpoint_name        = local.endpoint_name
  }
}

# Every IAM policy of the stack as JSON, for the tests and for reading.
output "policy_documents" {
  value = {
    "pipeline-trust"       = aws_iam_role.pipeline.assume_role_policy
    "pipeline-permissions" = aws_iam_role_policy.pipeline.policy
    "trigger-trust"        = aws_iam_role.trigger.assume_role_policy
    "trigger-permissions"  = aws_iam_role_policy.trigger.policy
    "deploy-trust"         = aws_iam_role.deploy.assume_role_policy
    "deploy-permissions"   = aws_iam_role_policy.deploy.policy
    "job-pipeline"         = aws_iam_role_policy.job_pipeline.policy
    "ci-trust"             = local.ci_enabled ? aws_iam_role.ci[0].assume_role_policy : null
    "ci-permissions"       = local.ci_enabled ? aws_iam_role_policy.ci[0].policy : null
  }
}
