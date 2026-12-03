# Management events of every region go to logs/cloudtrail/ with digest files for
# integrity checks. Data events are not collected here: homework 5 adds its own trail
# tlc-data-events in the module govern, and core stays unchanged.
#
# Only the first copy of management events in a region is free. A trail is account level:
# in the course account the platform owns it (manage_account_level = false), and core
# creates neither the trail nor the bucket policy. Never import a trail you did not create:
# `terraform destroy` of core would then delete it.

resource "aws_cloudtrail" "management" {
  count                         = local.account_level
  name                          = local.trail_name
  s3_bucket_name                = module.logs.id
  s3_key_prefix                 = "cloudtrail"
  is_multi_region_trail         = true
  include_global_service_events = true
  enable_log_file_validation    = true
  tags = {
    component = "observability"
  }

  # the bucket policy must exist before CloudTrail checks that it may write
  depends_on = [aws_s3_bucket_policy.logs]
}

# A bucket has exactly one bucket policy: CloudTrail and Data Exports share it.
resource "aws_s3_bucket_policy" "logs" {
  count  = local.account_level
  bucket = module.logs.id
  policy = templatefile("${path.module}/policies/logs-bucket-policy.json.tftpl", {
    bucket     = module.logs.id
    account_id = local.account_id
    trail_arns = jsonencode([for t in [local.trail_name, local.data_events_trail_name] : "arn:aws:cloudtrail:${var.region}:${local.account_id}:trail/${t}"])
  })
}
