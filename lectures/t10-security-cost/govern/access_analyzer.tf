# IAM Access Analyzer, external access: free. It reports which resources of the account
# (buckets, roles, keys, secrets, …) can be reached from outside the account.
# The unused access analyzer is paid ($0.20 per role or user per month): not created here.
#
# An analyzer is an account-level resource: in the course account the platform has it
# (manage_account_level = false), and the student lists its findings.

resource "aws_accessanalyzer_analyzer" "external" {
  count = var.manage_account_level ? 1 : 0

  analyzer_name = local.analyzer_name
  type          = "ACCOUNT"

  tags = {
    component = "govern"
  }
}
