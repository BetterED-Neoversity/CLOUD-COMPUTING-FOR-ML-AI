# The front: image target lambda of tlc-prep (Topic 2), the module tlc_prep.front instead of
# the image's default command. It answers on a Function URL that only signed callers reach.

resource "aws_cloudwatch_log_group" "front" {
  name              = local.front_log_group
  retention_in_days = var.log_retention_days
  tags = {
    component = "observability"
  }
}

resource "aws_lambda_function" "front" {
  function_name = local.front_name
  role          = aws_iam_role.front.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  architectures = ["x86_64"]
  memory_size   = var.front_memory_mb
  timeout       = var.front_timeout_s

  image_config {
    command = ["tlc_prep.front.handler"]
  }

  # Every record is JSON: the prediction lines are fields of the record, REPORT is platform.report.
  logging_config {
    log_format            = "JSON"
    log_group             = aws_cloudwatch_log_group.front.name
    application_log_level = "INFO"
    system_log_level      = "INFO"
  }

  environment {
    variables = {
      ENDPOINT_NAME = local.endpoint_name
      DATA_BUCKET   = local.data_bucket
      LOG_PREFIX    = local.log_prefix
      MAX_INSTANCES = tostring(var.max_instances)
      # the namespace of the EMF metrics of homework 4 (Topic 8): <prefix>/eta-front, not one shared name
      EMF_NAMESPACE = "${var.name_prefix}/eta-front"
    }
  }

  depends_on = [aws_iam_role_policy.front]
}

# TODO(B): aws_lambda_function_url.front with authorization_type = "AWS_IAM" (never NONE), invoke_mode BUFFERED

# TODO(B): two resources with for_each = toset(var.client_principal_arns), named as the test expects: aws_lambda_permission.url_invoke_url (action lambda:InvokeFunctionUrl, function_url_auth_type = "AWS_IAM") and aws_lambda_permission.url_invoke_function (action lambda:InvokeFunction, invoked_via_function_url = true); principal = each.value, statement_id unique per role
