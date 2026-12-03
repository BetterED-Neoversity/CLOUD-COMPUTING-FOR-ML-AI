# CI without long-lived keys: GitHub Actions exchanges its OIDC token for a session of
# this role. The provider is one per account (its ARN holds the issuer URL): in the
# course account the platform creates it, and this stack only reads it.

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.manage_account_level ? 1 : 0
  url            = "https://${local.github_issuer}"
  client_id_list = ["sts.amazonaws.com"]
}

# Read only when CI is configured: until step 4 a missing platform provider does not stop the plan.
data "aws_iam_openid_connect_provider" "github" {
  count = !var.manage_account_level && local.ci_enabled ? 1 : 0
  url   = "https://${local.github_issuer}"
}

locals {
  # The sub claim of GitHub: repo:<owner>/<repo>:ref:... for older repositories,
  # repo:<owner>@<ownerId>/<repo>@<repoId>:ref:... for repositories with immutable ids.
  github_owner        = split("/", var.github_repository)[0]
  github_name         = local.ci_enabled ? split("/", var.github_repository)[1] : ""
  github_subject      = var.github_repo_id == "" ? var.github_repository : "${local.github_owner}@${var.github_owner_id}/${local.github_name}@${var.github_repo_id}"
  github_provider_arn = var.manage_account_level ? aws_iam_openid_connect_provider.github[0].arn : try(data.aws_iam_openid_connect_provider.github[0].arn, null)
}

resource "aws_iam_role" "ci" {
  count                = local.ci_enabled ? 1 : 0
  name                 = "${var.name_prefix}-eta-ci"
  description          = "CI of ${var.github_repository}: updates ${local.pipeline_name} from the branch ${var.github_branch} only."
  permissions_boundary = var.permissions_boundary_arn
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "OnlyThisRepositoryAndBranch"
      Effect    = "Allow"
      Principal = { Federated = local.github_provider_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${local.github_issuer}:aud" = "sts.amazonaws.com"
          # TODO: the sub of the token: only your repository and its branch (lesson: «OIDC замість ключів»)
          "${local.github_issuer}:sub" = "TODO-no-token-has-this-sub"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "ci" {
  count  = local.ci_enabled ? 1 : 0
  name   = "${var.name_prefix}-eta-ci"
  role   = aws_iam_role.ci[0].name
  policy = templatefile("${path.module}/policies/ci.json.tftpl", merge(local.policy_vars, { pipeline_role_arn = aws_iam_role.pipeline.arn }))
}
