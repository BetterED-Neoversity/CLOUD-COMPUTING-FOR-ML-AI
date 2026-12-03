# Bedrock model invocation logging is one setting per account and Region.
#   manage_account_level = true  (your own account): this stack turns it on, text only,
#                                into a log group with a short retention.
#   manage_account_level = false (course account): the platform owns it; the stack only
#                                reads the platform's group and never imports it, because
#                                its `destroy` would turn logging off for everyone.

resource "aws_cloudwatch_log_group" "invocations" {
  count             = var.manage_account_level ? 1 : 0
  name              = local.invocation_log_group
  retention_in_days = var.invocation_log_retention_days
  kms_key_id        = var.invocation_logs_kms_key_arn
  tags = {
    component = "observability"
  }
}

# Course account: the platform's group, read only to check that it exists. Without its
# name the stack still deploys; only the log part of step 5 waits for that name.
data "aws_cloudwatch_log_group" "invocations" {
  count = !var.manage_account_level && var.invocation_log_group_name != "" ? 1 : 0
  name  = var.invocation_log_group_name
}

resource "aws_iam_role" "invocation_logging" {
  count                = var.manage_account_level ? 1 : 0
  name                 = "${var.name_prefix}-bedrock-logging"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "bedrock.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
        ArnLike      = { "aws:SourceArn" = "arn:aws:bedrock:${var.region}:${local.account_id}:*" }
      }
    }]
  })
}

resource "aws_iam_role_policy" "invocation_logging" {
  count = var.manage_account_level ? 1 : 0
  name  = "${var.name_prefix}-bedrock-logging-write"
  role  = aws_iam_role.invocation_logging[0].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "WriteInvocationLogs"
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.invocations[0].arn}:log-stream:*"
    }]
  })
}

resource "aws_bedrock_model_invocation_logging_configuration" "this" {
  count = var.manage_account_level ? 1 : 0

  logging_config {
    # Prompts and answers only: no embeddings, images or video.
    text_data_delivery_enabled      = true
    embedding_data_delivery_enabled = false
    image_data_delivery_enabled     = false
    video_data_delivery_enabled     = false

    cloudwatch_config {
      log_group_name = aws_cloudwatch_log_group.invocations[0].name
      role_arn       = aws_iam_role.invocation_logging[0].arn
    }
  }

  depends_on = [aws_iam_role_policy.invocation_logging]
}
