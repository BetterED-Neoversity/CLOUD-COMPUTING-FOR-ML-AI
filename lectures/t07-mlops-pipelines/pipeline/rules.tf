# Three rules on the default event bus. The bucket notification of bucket data is NOT
# here: the single aws_s3_bucket_notification lives in the ingest stack of Topic 3 with
# eventbridge = true, and a second one would overwrite it.

# ---------------------------------------------------------------- new monthly manifest -> pipeline

resource "aws_cloudwatch_event_rule" "new_month" {
  name        = "${var.name_prefix}-eta-new-month"
  description = "A new monthly manifest in ${local.manifests_prefix} starts ${local.pipeline_name}."
  state       = var.trigger_enabled ? "ENABLED" : "DISABLED"
  # S3 sends every object of the bucket to EventBridge; only the rule filters.
  event_pattern = jsonencode({
    source      = ["aws.s3"]
    detail-type = ["Object Created"]
    detail = {
      bucket = { name = [local.data_bucket] }
      object = { key = [{ prefix = local.manifests_prefix }] }
    }
  })
}

resource "aws_cloudwatch_event_target" "new_month" {
  rule      = aws_cloudwatch_event_rule.new_month.name
  target_id = "eta-train"
  arn       = local.pipeline_arn
  role_arn  = aws_iam_role.trigger.arn

  sagemaker_pipeline_target {
    # A dynamic value: EventBridge takes it from the event by a JSON path.
    pipeline_parameter_list {
      name  = "NewMonthManifest"
      value = "$.detail.object.key"
    }
  }

  retry_policy {
    maximum_event_age_in_seconds = 3600
    maximum_retry_attempts       = 3
  }
}

# ---------------------------------------------------------------- Approved -> CD function

resource "aws_cloudwatch_event_rule" "approved" {
  name        = "${var.name_prefix}-eta-approved"
  description = "A version of ${local.group_name} became Approved: the CD function deploys it."
  event_pattern = jsonencode({
    source      = ["aws.sagemaker"]
    detail-type = ["SageMaker Model Package State Change"]
    detail = {
      ModelPackageGroupName = [local.group_name]
      ModelApprovalStatus   = ["Approved"]
    }
  })
}

resource "aws_cloudwatch_event_target" "approved" {
  rule      = aws_cloudwatch_event_rule.approved.name
  target_id = "eta-deploy"
  arn       = aws_lambda_function.deploy.arn
}

resource "aws_lambda_permission" "approved" {
  statement_id  = "AllowApprovedRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.deploy.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.approved.arn
}

# ---------------------------------------------------------------- execution Failed -> SNS

resource "aws_cloudwatch_event_rule" "failed" {
  name        = "${var.name_prefix}-eta-pipeline-failed"
  description = "An execution of ${local.pipeline_name} failed: a letter with the execution and the reason to look at."
  event_pattern = jsonencode({
    source      = ["aws.sagemaker"]
    detail-type = ["SageMaker Model Building Pipeline Execution Status Change"]
    detail = {
      pipelineArn                    = [local.pipeline_arn]
      currentPipelineExecutionStatus = ["Failed"]
    }
  })
}

resource "aws_cloudwatch_event_target" "failed" {
  rule      = aws_cloudwatch_event_rule.failed.name
  target_id = "pipeline-alerts"
  arn       = aws_sns_topic.alerts.arn

  input_transformer {
    input_paths = {
      execution = "$.detail.pipelineExecutionArn"
      name      = "$.detail.pipelineExecutionDisplayName"
      time      = "$.time"
    }
    input_template = "\"Pipeline ${local.pipeline_name}: execution <name> failed at <time>. Steps and reasons: aws sagemaker list-pipeline-execution-steps --pipeline-execution-arn <execution>\""
  }
}
