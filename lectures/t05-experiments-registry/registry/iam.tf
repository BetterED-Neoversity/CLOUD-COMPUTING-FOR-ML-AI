# Four sets of permissions, each with one job:
#   mlflow_app  the service role of your own MLflow App: only its artifact prefix in the models
#               bucket (not created in the course account, where the platform's App is shared)
#   job         inline on the core job role: the MLflow App, features, mlflow/, tuning/ and registry/
#   trainer     a person or CI that registers versions and must never approve them
#   approver    a person who changes the status of versions of name("eta"), and nothing else

data "aws_iam_policy_document" "mlflow_app_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "mlflow_app" {
  count                = local.own_app ? 1 : 0
  name                 = local.name["mlflow-app"]
  description          = "Service role of the MLflow App: artifacts under mlflow/ of the models bucket"
  assume_role_policy   = data.aws_iam_policy_document.mlflow_app_trust.json
  permissions_boundary = var.permissions_boundary_arn
}

resource "aws_iam_role_policy" "mlflow_app" {
  count  = local.own_app ? 1 : 0
  name   = local.name["mlflow-app-artifacts"]
  role   = aws_iam_role.mlflow_app[0].id
  policy = templatefile("${path.module}/policies/mlflow-app.json.tftpl", { models_bucket = local.models_bucket })
}

# Inline, not a managed policy: 250 students in one account would spend 250 of the account's
# customer managed policies.
resource "aws_iam_role_policy" "job" {
  name   = local.name["sagemaker-job-registry"]
  role   = local.job_role_name
  policy = templatefile("${path.module}/policies/job-registry.json.tftpl", local.policy_vars)
}

data "aws_iam_policy_document" "people_trust" {
  statement {
    actions = ["sts:AssumeRole", "sts:SetSourceIdentity"]
    principals {
      type        = "AWS"
      identifiers = local.principals
    }
  }
}

resource "aws_iam_role" "trainer" {
  name                 = local.name["trainer"]
  description          = "Registers model versions in ${local.name["eta"]}; cannot approve them"
  assume_role_policy   = data.aws_iam_policy_document.people_trust.json
  permissions_boundary = var.permissions_boundary_arn
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "trainer" {
  name   = local.name["trainer-registry"]
  role   = aws_iam_role.trainer.id
  policy = templatefile("${path.module}/policies/trainer.json.tftpl", local.policy_vars)
}

resource "aws_iam_role" "approver" {
  name                 = local.name["approver"]
  description          = "Approves or rejects model versions of ${local.name["eta"]}"
  assume_role_policy   = data.aws_iam_policy_document.people_trust.json
  permissions_boundary = var.permissions_boundary_arn
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "approver" {
  name   = local.name["approver-registry"]
  role   = aws_iam_role.approver.id
  policy = templatefile("${path.module}/policies/approver.json.tftpl", local.policy_vars)
}
