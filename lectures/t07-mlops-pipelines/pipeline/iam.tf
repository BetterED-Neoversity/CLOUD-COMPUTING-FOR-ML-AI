# Four roles with the least privilege, each with the permissions boundary of the course
# platform. Jobs of the steps keep running as the core role <prefix>-sagemaker-job: this stack
# only adds an inline policy to it, core is not edited.

# ---------------------------------------------------------------- the pipeline itself

resource "aws_iam_role" "pipeline" {
  name                 = "${var.name_prefix}-eta-pipeline"
  description          = "Execution role of the pipeline ${local.pipeline_name}: starts the jobs of its steps."
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy   = templatefile("${path.module}/policies/service-trust.json.tftpl", { service = "sagemaker.amazonaws.com", account_id = local.account_id, source_account = true })
}

resource "aws_iam_role_policy" "pipeline" {
  name   = "${var.name_prefix}-eta-pipeline"
  role   = aws_iam_role.pipeline.name
  policy = templatefile("${path.module}/policies/pipeline-execution.json.tftpl", local.policy_vars)
}

# ---------------------------------------------------------------- EventBridge -> StartPipelineExecution

resource "aws_iam_role" "trigger" {
  name                 = "${var.name_prefix}-eta-trigger"
  description          = "EventBridge starts ${local.pipeline_name}, and nothing else."
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy   = templatefile("${path.module}/policies/service-trust.json.tftpl", { service = "events.amazonaws.com", account_id = local.account_id, source_account = false })
}

resource "aws_iam_role_policy" "trigger" {
  name = "${var.name_prefix}-eta-trigger"
  role = aws_iam_role.trigger.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "StartOnlyThisPipeline"
      Effect   = "Allow"
      Action   = ["sagemaker:StartPipelineExecution"]
      Resource = [local.pipeline_arn]
    }]
  })
}

# ---------------------------------------------------------------- the CD function

resource "aws_iam_role" "deploy" {
  name                 = local.function_name
  description          = "CD function: an Approved version of ${local.group_name} goes to the endpoint ${local.endpoint_name}."
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy   = templatefile("${path.module}/policies/service-trust.json.tftpl", { service = "lambda.amazonaws.com", account_id = local.account_id, source_account = false })
}

resource "aws_iam_role_policy" "deploy" {
  name   = local.function_name
  role   = aws_iam_role.deploy.name
  policy = templatefile("${path.module}/policies/cd-deploy.json.tftpl", merge(local.policy_vars, { topic_arn = aws_sns_topic.alerts.arn }))
}

# ---------------------------------------------------------------- what the jobs of the steps add

# Inline, as in Topics 4-6: no customer managed policy per student (the account has one quota for the cohort).
resource "aws_iam_role_policy" "job_pipeline" {
  name   = "${var.name_prefix}-sagemaker-job-pipeline"
  role   = local.job_role_name
  policy = templatefile("${path.module}/policies/job-pipeline.json.tftpl", local.policy_vars)
}
