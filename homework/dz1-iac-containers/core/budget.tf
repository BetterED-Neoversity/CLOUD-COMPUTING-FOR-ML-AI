# Budget as code. The API marks CostTypes (include_credit) as deprecated, so credits
# are excluded with metrics + filter_expression: only records of type Usage count,
# and a new account with starter credits does not show $0.
# At 100% of actual cost the budget action attaches a deny policy to the course roles.
# The budget is account level: in the course account the platform's budget covers the
# whole account (manage_account_level = false), and core creates none of this file.

# TODO(B): every resource here with count = local.account_level (the SNS topic and its policy only when var.alert_email is also empty): aws_budgets_budget.course (monthly COST, var.budget_limit_usd, only RECORD_TYPE Usage, notifications at 50/80/100% to var.alert_email or, when it is empty, to aws_sns_topic.budget with aws_sns_topic_policy.budget); aws_iam_policy.budget_deny from policies/budget-deny.json; aws_iam_role.budget_action with aws_iam_role_policy.budget_action for budgets.amazonaws.com; aws_budgets_budget_action.deny_at_100 that attaches <prefix>-budget-deny to <prefix>-operator, <prefix>-lambda-validator and <prefix>-sagemaker-job. When var.budget_tag_scope is set, the budget filter is an `and` of RECORD_TYPE = Usage and that tag (test budget_scoped_by_tag).
