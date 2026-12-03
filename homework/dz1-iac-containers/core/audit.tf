# Management events of every region go to logs/cloudtrail/ with digest files for
# integrity checks. Data events are not collected here: homework 5 adds its own trail
# tlc-data-events in the module govern, and core stays unchanged.
#
# Only the first copy of management events in a region is free. A trail is account level:
# in the course account the platform owns it (manage_account_level = false), and core
# creates neither the trail nor the bucket policy. Never import a trail you did not create:
# `terraform destroy` of core would then delete it.

# TODO(B): aws_cloudtrail.management with count = local.account_level, named local.trail_name: multi-region, log file validation, prefix cloudtrail.

# A bucket has exactly one bucket policy: CloudTrail and Data Exports share it.
# TODO(B): aws_s3_bucket_policy.logs with count = local.account_level, from policies/logs-bucket-policy.json.tftpl: CloudTrail into cloudtrail/ (aws:SourceArn of local.trail_name and local.data_events_trail_name), Data Exports into cur/ (aws:SourceArn, aws:SourceAccount).
