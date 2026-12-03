# CD: the ready function of the course on the image target lambda of tlc-prep,
# the module tlc_prep.cd_deploy instead of the image's default command.

resource "aws_cloudwatch_log_group" "deploy" {
  name              = local.log_group
  retention_in_days = var.log_retention_days
  tags = {
    component = "observability"
  }
}

resource "aws_lambda_function" "deploy" {
  function_name = local.function_name
  role          = aws_iam_role.deploy.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  architectures = ["x86_64"]
  memory_size   = 256
  # A serverless endpoint updates for minutes; a failed smoke test waits a second time.
  timeout = var.cd_timeout_s

  image_config {
    command = ["tlc_prep.cd_deploy.handler"]
  }

  logging_config {
    log_format            = "JSON"
    log_group             = aws_cloudwatch_log_group.deploy.name
    application_log_level = "INFO"
    system_log_level      = "INFO"
  }

  environment {
    variables = {
      ENDPOINT_NAME       = local.endpoint_name
      VARIANT_NAME        = local.variant_name
      MODEL_PACKAGE_GROUP = local.group_name
      MODEL_ROLE_ARN      = local.model_role_arn
      PARAM_PREVIOUS      = aws_ssm_parameter.previous.name
      PARAM_CURRENT       = aws_ssm_parameter.current.name
      SMOKE_PAYLOAD       = var.smoke_payload
      SMOKE_CONTENT_TYPE  = "application/json"
      TLC_NAME_PREFIX     = var.name_prefix
      TLC_OWNER           = var.owner
      WAIT_DELAY_S        = "15"
      WAIT_ATTEMPTS       = tostring(floor((var.cd_timeout_s - 60) / 2 / 15))
    }
  }

  depends_on = [aws_iam_role_policy.deploy]
}

# An event is delivered at least once and the function is idempotent, so a retry adds
# nothing but a second deploy attempt: no retries, a failed invocation goes to the topic.
resource "aws_lambda_function_event_invoke_config" "deploy" {
  function_name          = aws_lambda_function.deploy.function_name
  maximum_retry_attempts = 0

  destination_config {
    on_failure {
      destination = aws_sns_topic.alerts.arn
    }
  }
}

# The ARNs the function writes. Terraform creates them once and then ignores the value,
# so a later apply does not overwrite what the function wrote.
resource "aws_ssm_parameter" "previous" {
  name        = "${local.param_prefix}/previous-model-package-arn"
  description = "Model package to roll back to: written by ${local.function_name} before every switch."
  type        = "String"
  value       = "none"

  lifecycle {
    ignore_changes = [value]
  }
}

resource "aws_ssm_parameter" "current" {
  name        = "${local.param_prefix}/current-model-package-arn"
  description = "Model package the endpoint ${local.endpoint_name} serves after the last smoke test that passed."
  type        = "String"
  value       = "none"

  lifecycle {
    ignore_changes = [value]
  }
}
