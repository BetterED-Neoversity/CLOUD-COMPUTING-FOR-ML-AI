# Three roles of the plan: the front may call only its endpoint, the replay loader only the
# front through its URL, the scheduler only the replay, the switch of ReplayStart and the
# deletion of the real-time comparison endpoint. Every role gets the permissions boundary.

resource "aws_iam_role" "front" {
  name                 = local.front_name
  assume_role_policy   = templatefile("${path.module}/policies/lambda-trust.json.tftpl", local.policy_vars)
  permissions_boundary = var.permissions_boundary_arn
}

resource "aws_iam_role_policy" "front" {
  name   = "${local.front_name}-access"
  role   = aws_iam_role.front.id
  policy = templatefile("${path.module}/policies/front.json.tftpl", local.policy_vars)
}

resource "aws_iam_role" "replay" {
  name                 = local.replay_name
  assume_role_policy   = templatefile("${path.module}/policies/lambda-trust.json.tftpl", local.policy_vars)
  permissions_boundary = var.permissions_boundary_arn
}

resource "aws_iam_role_policy" "replay" {
  name   = "${local.replay_name}-access"
  role   = aws_iam_role.replay.id
  policy = templatefile("${path.module}/policies/replay.json.tftpl", local.policy_vars)
}

resource "aws_iam_role" "scheduler" {
  name                 = local.scheduler_role
  assume_role_policy   = templatefile("${path.module}/policies/scheduler-trust.json.tftpl", local.policy_vars)
  permissions_boundary = var.permissions_boundary_arn
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "${local.scheduler_role}-access"
  role   = aws_iam_role.scheduler.id
  policy = templatefile("${path.module}/policies/scheduler.json.tftpl", local.policy_vars)
}

# Deployment guardrails read the rollback alarm with the execution role of the endpoint,
# the job role of Topic 2; without it the blue/green update fails and rolls back without the alarm.
# SageMaker calls DescribeAlarms without alarm names, so IAM checks alarm:*, not the alarm ARN
resource "aws_iam_role_policy" "job_alarms" {
  name   = "${local.job_role}-serve-alarms"
  role   = local.job_role
  policy = templatefile("${path.module}/policies/job-alarms.json.tftpl", local.policy_vars)
}

# The containers of every endpoint of this prefix write to
# /aws/sagemaker/Endpoints/<name> with the same job role; the role of Topic 2 writes only job logs,
# and without this statement the endpoint group stays empty, with no error anywhere
resource "aws_iam_role_policy" "job_endpoint_logs" {
  name   = "${local.job_role}-serve-logs"
  role   = local.job_role
  policy = templatefile("${path.module}/policies/job-endpoint-logs.json.tftpl", local.policy_vars)
}
