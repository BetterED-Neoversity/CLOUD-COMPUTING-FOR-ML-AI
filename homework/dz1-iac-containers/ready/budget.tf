# Budget as code. The API marks CostTypes (include_credit) as deprecated, so credits
# are excluded with metrics + filter_expression: only records of type Usage count,
# and a new account with starter credits does not show $0.
# At 100% of actual cost the budget action attaches a deny policy to the course roles.
# The budget is account level: in the course account the platform's budget covers the
# whole account (manage_account_level = false), and core creates none of this file.

resource "aws_sns_topic" "budget" {
  count = var.manage_account_level && var.alert_email == "" ? 1 : 0
  name  = "${local.p}-budget-alerts"
  tags = {
    component = "cost"
  }
}

resource "aws_sns_topic_policy" "budget" {
  count = length(aws_sns_topic.budget)
  arn   = aws_sns_topic.budget[0].arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "BudgetsPublish"
      Effect    = "Allow"
      Principal = { Service = "budgets.amazonaws.com" }
      Action    = "SNS:Publish"
      Resource  = aws_sns_topic.budget[0].arn
      Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
    }]
  })
}

locals {
  budget_email = var.alert_email == "" ? [] : [var.alert_email]
  budget_sns   = [for t in aws_sns_topic.budget : t.arn]
  course_roles = [aws_iam_role.operator.name, aws_iam_role.lambda_validator.name, aws_iam_role.sagemaker_job.name]
}

resource "aws_budgets_budget" "course" {
  count        = local.account_level
  name         = "${local.p}-course-monthly"
  budget_type  = "COST"
  limit_amount = format("%.2f", var.budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  metrics      = ["UnblendedCost"]

  filter_expression {
    dynamic "dimensions" {
      for_each = var.budget_tag_scope == null ? [1] : []
      content {
        key    = "RECORD_TYPE"
        values = ["Usage"]
      }
    }
    dynamic "and" {
      for_each = var.budget_tag_scope == null ? [] : ["usage", "tag"]
      content {
        dynamic "dimensions" {
          for_each = and.value == "usage" ? [1] : []
          content {
            key    = "RECORD_TYPE"
            values = ["Usage"]
          }
        }
        dynamic "tags" {
          for_each = and.value == "tag" ? [var.budget_tag_scope] : []
          content {
            key    = tags.value.key
            values = [tags.value.value]
          }
        }
      }
    }
  }

  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = local.budget_email
      subscriber_sns_topic_arns  = local.budget_sns
    }
  }

  tags = {
    component = "cost"
  }
}

resource "aws_iam_policy" "budget_deny" {
  count       = local.account_level
  name        = "${local.p}-budget-deny"
  description = "Attached by the budget action at 100%: no new paid resources"
  policy      = file("${path.module}/policies/budget-deny.json")
  tags = {
    component = "cost"
  }
}

resource "aws_iam_role" "budget_action" {
  count                = local.account_level
  name                 = "${local.p}-budget-action"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "budgets.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
    }]
  })
  tags = {
    component = "cost"
  }
}

resource "aws_iam_role_policy" "budget_action" {
  count = local.account_level
  name  = "${local.p}-budget-action-attach-deny"
  role  = aws_iam_role.budget_action[0].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AttachTheDenyPolicyToCourseRolesOnly"
      Effect    = "Allow"
      Action    = ["iam:AttachRolePolicy", "iam:DetachRolePolicy"]
      Resource  = [for r in local.course_roles : "arn:aws:iam::${local.account_id}:role/${r}"]
      Condition = { ArnEquals = { "iam:PolicyARN" = aws_iam_policy.budget_deny[0].arn } }
    }]
  })
}

resource "aws_budgets_budget_action" "deny_at_100" {
  count              = local.account_level
  budget_name        = aws_budgets_budget.course[0].name
  action_type        = "APPLY_IAM_POLICY"
  approval_model     = "AUTOMATIC"
  notification_type  = "ACTUAL"
  execution_role_arn = aws_iam_role.budget_action[0].arn

  action_threshold {
    action_threshold_type  = "PERCENTAGE"
    action_threshold_value = 100
  }

  definition {
    iam_action_definition {
      policy_arn = aws_iam_policy.budget_deny[0].arn
      roles      = local.course_roles
    }
  }

  subscriber {
    address           = var.alert_email == "" ? aws_sns_topic.budget[0].arn : var.alert_email
    subscription_type = var.alert_email == "" ? "SNS" : "EMAIL"
  }

  tags = {
    component = "cost"
  }

  depends_on = [aws_iam_role_policy.budget_action]
}
