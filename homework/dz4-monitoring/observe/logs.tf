# The JSON log of the front (Topic 6) keeps request_id and the answer, never raw personal
# data. The data protection policy masks e-mail and IP addresses if they ever appear (for
# example in a request that was pasted into an error message); only a role with
# logs:Unmask reads them unmasked. The log group belongs to Topic 6: this stack only adds
# the policy, and its destroy removes it.

resource "aws_cloudwatch_log_data_protection_policy" "front" {
  log_group_name = local.front_log
  policy_document = jsonencode({
    Name        = "${local.p}-eta-front-pii"
    Description = "Mask e-mail and IP addresses in the log of the ETA front."
    Version     = "2021-06-01"
    Statement = [
      {
        Sid            = "audit"
        DataIdentifier = local.pii_identifiers
        Operation      = { Audit = { FindingsDestination = {} } }
      },
      {
        Sid            = "redact"
        DataIdentifier = local.pii_identifiers
        Operation      = { Deidentify = { MaskConfig = {} } }
      },
    ]
  })
}

locals {
  pii_identifiers = [
    "arn:aws:dataprotection::aws:data-identifier/EmailAddress",
    "arn:aws:dataprotection::aws:data-identifier/IpAddress",
  ]
}
