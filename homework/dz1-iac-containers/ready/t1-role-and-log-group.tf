# Cleaned configuration of the Topic 1 role and log group (mandatory level).
# Copy into core/ before `make generate`: then only the bucket is generated.

resource "aws_iam_role" "tlc_reader" {
  name                 = local.reader_role
  assume_role_policy   = file("${path.module}/policies/tlc-reader-trust.json")
  permissions_boundary = var.permissions_boundary_arn
  tags = {
    component = "access"
  }
}

resource "aws_iam_role_policy" "tlc_reader" {
  name = "${local.reader_role}-access"
  role = aws_iam_role.tlc_reader.name
  policy = templatefile("${path.module}/policies/tlc-reader-permissions.json.tftpl", {
    bucket     = var.data_bucket
    account_id = local.account_id
    log_group  = local.profile_log_group
  })
}

resource "aws_iam_instance_profile" "tlc_reader" {
  name = local.reader_role
  role = aws_iam_role.tlc_reader.name
}

resource "aws_cloudwatch_log_group" "profile" {
  name              = local.profile_log_group
  retention_in_days = var.log_retention_days
  tags = {
    component = "observability"
  }
}
