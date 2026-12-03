locals {
  account_id = data.aws_caller_identity.current.account_id
  # tlc-data-<owner>-<number> -> <owner>-<number>: the other buckets share the suffix
  suffix = trimprefix(var.data_bucket, "tlc-data-")

  # bucket names carry the owner and keep tlc- in both modes
  models_bucket = "tlc-models-${local.suffix}"
  logs_bucket   = "tlc-logs-${local.suffix}"

  # every other account-unique name is built from the prefix
  p          = var.name_prefix
  trail_name = "${local.p}-management"
  # Created by the module govern in homework 5 (own account only). Its ARN is allowed in
  # the bucket policy of logs now, so that core does not change later.
  data_events_trail_name = "${local.p}-data-events"

  reader_role       = "${local.p}-reader"
  profile_log_group = "/${local.p}/profile"
  ecr_repository    = "${local.p}-prep"
  validator_name    = "${local.p}-validator"
  test_function     = "${local.p}-passrole-test"

  # count of the account-level resources: 1 in your own account, 0 in the course account
  account_level = var.manage_account_level ? 1 : 0
}
