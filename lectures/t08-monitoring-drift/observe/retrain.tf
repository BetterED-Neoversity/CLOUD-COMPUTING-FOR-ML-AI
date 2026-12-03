# The composite alarm transition into ALARM starts eta-train. Topic 7 uses a
# conditional S3 marker to keep repeated deliveries from training the same set again.

resource "aws_iam_role" "retrain" {
  name                 = "${local.p}-eta-retrain-events"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = templatefile("${path.module}/policies/service-trust.json.tftpl", {
    service    = "events.amazonaws.com"
    account_id = local.account_id
  })
}

resource "aws_iam_role_policy" "retrain" {
  name = "${local.p}-eta-retrain-start"
  role = aws_iam_role.retrain.name
  policy = templatefile("${path.module}/policies/start-pipeline.json.tftpl", {
    pipeline_arn = local.train_arn
  })
}

resource "aws_cloudwatch_event_rule" "retrain" {
  name        = "${local.p}-eta-retrain"
  state       = var.retrain_rule_enabled ? "ENABLED" : "DISABLED"
  description = "Retraining needed: start ${local.train_arn} on the transition into ALARM."
  event_pattern = jsonencode({
    source        = ["aws.cloudwatch"]
    "detail-type" = ["CloudWatch Alarm State Change"]
    resources     = ["arn:aws:cloudwatch:${var.region}:${local.account_id}:alarm:${local.alarm.retrain}"]
    detail = {
      state         = { value = ["ALARM"] }
      previousState = { value = [{ "anything-but" = "ALARM" }] }
    }
  })
}

resource "aws_cloudwatch_event_target" "retrain" {
  rule     = aws_cloudwatch_event_rule.retrain.name
  arn      = local.train_arn
  role_arn = aws_iam_role.retrain.arn

  retry_policy {
    maximum_event_age_in_seconds = 60
    maximum_retry_attempts       = 0
  }

  sagemaker_pipeline_target {
    pipeline_parameter_list {
      name = "NewMonthManifest"
      # the S3 key, not s3://…: build_trainset of Topic 7 matches validated/manifests/green/YYYY-MM.json
      value = "validated/manifests/green/${var.new_month}.json"
    }
    pipeline_parameter_list {
      name  = "TrainFrom"
      value = var.train_from
    }
    dynamic "pipeline_parameter_list" {
      for_each = var.retrain_run_tag == "" ? [] : [var.retrain_run_tag]
      content {
        name  = "RunTag"
        value = pipeline_parameter_list.value
      }
    }
  }
}
