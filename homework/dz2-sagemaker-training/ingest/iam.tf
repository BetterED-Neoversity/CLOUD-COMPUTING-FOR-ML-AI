# The execution role belongs to core (Topic 2) and already reads raw/ and writes
# validated/ and quarantine/. This stack attaches what the pipeline adds: reading
# the queue, reading versions of raw objects, checking what is already in validated/.
# It is an inline role policy, not a managed one: the account keeps a limit of customer
# managed policies, and one per student would use it up.
# It never grants writing into raw/: no recursion, no rewriting of raw data.

resource "aws_iam_role_policy" "validator_ingest" {
  name = "${var.name_prefix}-validator-ingest"
  role = local.validator_role_name
  policy = templatefile("${path.module}/policies/validator-ingest.json.tftpl", {
    queue_arn   = aws_sqs_queue.ingest.arn
    data_bucket = local.data_bucket
    account_id  = local.account_id
    region      = var.region
    log_group   = local.log_group
  })
}
