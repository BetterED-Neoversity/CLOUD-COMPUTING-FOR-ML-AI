# Resources of Topic 1, adopted by Terraform without recreating them.
# Their configuration is generated once:
#   terraform plan -generate-config-out=generated.tf
# and then cleaned until `terraform plan` shows no changes for them.

import {
  to = aws_s3_bucket.data
  id = var.data_bucket
}

import {
  to = aws_s3_bucket_versioning.data
  id = var.data_bucket
}

import {
  to = aws_s3_bucket_public_access_block.data
  id = var.data_bucket
}

import {
  to = aws_s3_bucket_lifecycle_configuration.data
  id = var.data_bucket
}

import {
  to = aws_s3_bucket_server_side_encryption_configuration.data
  id = var.data_bucket
}

import {
  to = aws_iam_role.tlc_reader
  id = local.reader_role
}

import {
  to = aws_iam_role_policy.tlc_reader
  id = "${local.reader_role}:${local.reader_role}-access"
}

import {
  to = aws_iam_instance_profile.tlc_reader
  id = local.reader_role
}

import {
  to = aws_cloudwatch_log_group.profile
  id = local.profile_log_group
}
