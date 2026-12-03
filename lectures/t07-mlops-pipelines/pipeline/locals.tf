locals {
  account_id = data.aws_caller_identity.current.account_id
  core       = data.terraform_remote_state.core.outputs
  ingest     = data.terraform_remote_state.ingest.outputs
  serve      = data.terraform_remote_state.serve.outputs.endpoint

  data_bucket      = local.ingest.data_bucket
  models_bucket    = local.core.buckets.models
  manifests_prefix = local.ingest.manifests.monthly_prefix
  # role/tlc-sagemaker-job -> tlc-sagemaker-job: jobs of the steps run as the core role
  job_role_arn  = local.core.roles.sagemaker_job
  job_role_name = element(split("/", local.job_role_arn), length(split("/", local.job_role_arn)) - 1)

  pipeline_name = "${var.name_prefix}-eta-train"
  pipeline_arn  = "arn:aws:sagemaker:${var.region}:${local.account_id}:pipeline/${local.pipeline_name}"
  group_name    = "${var.name_prefix}-eta"
  group_arn     = "arn:aws:sagemaker:${var.region}:${local.account_id}:model-package-group/${local.group_name}"
  package_arns  = "arn:aws:sagemaker:${var.region}:${local.account_id}:model-package/${local.group_name}/*"
  # The repository of the step images in core (<account>.dkr.ecr.<region>.amazonaws.com/<repo>@sha256:...);
  # the serving image of Topic 5 lives there too, and CreateModelPackage checks it with the caller's rights.
  image_repository_arn = "arn:aws:ecr:${var.region}:${local.account_id}:repository/${regex("^[^/]+/([^@:]+)", var.processing_image_uri)[0]}"

  endpoint_name = var.endpoint_name != "" ? var.endpoint_name : try(local.serve.name, "${var.name_prefix}-eta")
  variant_name  = var.variant_name != "" ? var.variant_name : try(local.serve.variant_name, "AllTraffic")
  # The model of the endpoint reads its artifact with this role (Topic 6, otherwise the core job role).
  model_role_arn = try(local.serve.execution_role_arn, local.job_role_arn)

  function_name = "${var.name_prefix}-eta-deploy"
  log_group     = "/aws/lambda/${local.function_name}"
  topic_name    = "${var.name_prefix}-pipeline-alerts"
  param_prefix  = "/${var.name_prefix}/eta"

  github_issuer = "token.actions.githubusercontent.com"
  ci_enabled    = var.github_repository != ""

  policy_vars = {
    account_id     = local.account_id
    region         = var.region
    prefix         = var.name_prefix
    data_bucket    = local.data_bucket
    models_bucket  = local.models_bucket
    pipeline_arn   = local.pipeline_arn
    group_arn      = local.group_arn
    package_arns   = local.package_arns
    image_repo_arn = local.image_repository_arn
    job_role_arn   = local.job_role_arn
    model_role_arn = local.model_role_arn
    endpoint_name  = local.endpoint_name
    log_group      = local.log_group
    param_prefix   = local.param_prefix
  }
}
