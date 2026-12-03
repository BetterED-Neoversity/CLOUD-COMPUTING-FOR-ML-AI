# Offline test of the stack: a mock provider, `command = plan`, nothing is created
# and no AWS account is needed.
#   terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
      arn        = "arn:aws:iam::111122223333:user/student"
    }
  }
}

# The state of core (Topic 2) as `terraform output` shows it.
override_data {
  target          = data.terraform_remote_state.core
  override_during = plan
  values = {
    outputs = {
      buckets = {
        data   = "tlc-data-student-12345"
        models = "tlc-models-student-12345"
        logs   = "tlc-logs-student-12345"
      }
      roles = {
        lambda_validator = "arn:aws:iam::111122223333:role/tlc-lambda-validator"
      }
      ecr_repository_url = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep"
    }
  }
}

# The mock gives random strings for computed attributes; ARNs used in policies get real shapes.
override_resource {
  target          = aws_sqs_queue.ingest
  override_during = plan
  values = {
    arn = "arn:aws:sqs:us-east-1:111122223333:tlc-ingest"
    id  = "https://sqs.us-east-1.amazonaws.com/111122223333/tlc-ingest"
  }
}

override_resource {
  target          = aws_sqs_queue.dlq
  override_during = plan
  values = {
    arn = "arn:aws:sqs:us-east-1:111122223333:tlc-ingest-dlq"
    id  = "https://sqs.us-east-1.amazonaws.com/111122223333/tlc-ingest-dlq"
  }
}

# Values an assertion depends on are set here, so that your own terraform.tfvars does not change the test.
variables {
  name_prefix              = "tlc"
  permissions_boundary_arn = null
  manage_account_level     = true
  create_log_group         = false
  owner                    = "student"
  state_bucket             = "tlc-tfstate-student-12345"
  lambda_image_uri         = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  alert_email              = "student@example.com"
}

run "own_account_defaults" {
  command = plan

  assert {
    condition = (
      aws_lambda_function.validator.function_name == "tlc-validator" &&
      aws_sqs_queue.ingest.name == "tlc-ingest" &&
      aws_sqs_queue.dlq.name == "tlc-ingest-dlq" &&
      aws_sns_topic.alerts.name == "tlc-ingest-alerts" &&
      aws_athena_workgroup.lake.name == "tlc-lake" &&
      aws_glue_catalog_database.lake.name == "tlc_lake" &&
      aws_iam_role_policy.validator_ingest.name == "tlc-validator-ingest"
    )
    error_message = "with the default prefix the names are the plan's"
  }

  assert {
    condition     = aws_lambda_function.validator.logging_config[0].log_group == "/aws/lambda/tlc-validator" && length(aws_cloudwatch_log_group.validator) == 0
    error_message = "the function logs into the group core already created, with its retention"
  }

  assert {
    condition     = aws_lambda_function.validator.role == "arn:aws:iam::111122223333:role/tlc-lambda-validator" && aws_iam_role_policy.validator_ingest.role == "tlc-lambda-validator"
    error_message = "the role comes from core; this stack only adds an inline policy to it"
  }

  assert {
    condition     = aws_lambda_function.validator.image_config[0].command == tolist(["tlc_prep.validator.handler"])
    error_message = "the image runs the validator module, not the default handler of Topic 2"
  }

  assert {
    condition     = aws_lambda_function.validator.logging_config[0].log_format == "JSON" && aws_lambda_function.validator.memory_size == 1024 && aws_lambda_function.validator.timeout == 10
    error_message = "JSON logs, 1 024 MB, 10 s"
  }

  assert {
    condition     = aws_sqs_queue.ingest.visibility_timeout_seconds >= 6 * aws_lambda_function.validator.timeout
    error_message = "visibility timeout of at least 6 × the function timeout"
  }

  assert {
    condition     = jsondecode(aws_sqs_queue.ingest.redrive_policy).maxReceiveCount == 5
    error_message = "five receives, then the DLQ"
  }

  assert {
    condition     = aws_lambda_event_source_mapping.ingest.scaling_config[0].maximum_concurrency == 2 && contains(aws_lambda_event_source_mapping.ingest.function_response_types, "ReportBatchItemFailures")
    error_message = "MaximumConcurrency 2 and partial batch response"
  }

  assert {
    condition     = aws_s3_bucket_notification.data.eventbridge && aws_s3_bucket_notification.data.bucket == "tlc-data-student-12345"
    error_message = "the single notification of bucket data also sends every event to EventBridge"
  }

  assert {
    condition     = aws_s3_bucket_notification.data.queue[0].filter_prefix == "raw/" && aws_s3_bucket_notification.data.queue[0].filter_suffix == ".parquet"
    error_message = "only raw/*.parquet goes to the queue: what the validator writes never comes back"
  }

  assert {
    condition = (
      jsondecode(aws_sqs_queue_policy.ingest.policy).Statement[0].Condition.ArnEquals["aws:SourceArn"] == "arn:aws:s3:::tlc-data-student-12345" &&
      jsondecode(aws_sqs_queue_policy.ingest.policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "111122223333"
    )
    error_message = "only S3 of this bucket in this account may send into the queue"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.validator_ingest.policy).Statement :
      !contains(flatten([s.Action]), "s3:PutObject")
    ])
    error_message = "the inline policy adds no write permission: writes stay as core grants them"
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.dlq_not_empty.treat_missing_data == "notBreaching" && aws_cloudwatch_metric_alarm.dlq_not_empty.threshold == 0 && aws_cloudwatch_metric_alarm.dlq_not_empty.dimensions.QueueName == "tlc-ingest-dlq"
    error_message = "the alarm watches the DLQ and treats missing data as fine"
  }

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 1 && aws_sns_topic_subscription.email[0].protocol == "email"
    error_message = "with alert_email the topic gets an e-mail subscription"
  }

  assert {
    condition = (
      aws_athena_workgroup.lake.configuration[0].enforce_workgroup_configuration &&
      aws_athena_workgroup.lake.configuration[0].bytes_scanned_cutoff_per_query == 1073741824 &&
      aws_athena_workgroup.lake.configuration[0].managed_query_results_configuration[0].enabled
    )
    error_message = "the workgroup forces a scan limit and managed query results"
  }

  assert {
    condition     = aws_glue_catalog_table.validated_green.parameters["storage.location.template"] == "s3://tlc-data-student-12345/validated/green/year=$${year}/month=$${month}/"
    error_message = "partition projection points at the layout the validator writes"
  }

  assert {
    condition     = contains([for c in aws_glue_catalog_table.validated_green.storage_descriptor[0].columns : c.name], "cbd_congestion_fee") && !contains([for c in aws_glue_catalog_table.green_csv.storage_descriptor[0].columns : c.name], "cbd_congestion_fee")
    error_message = "validated_green also reads schema v2 (January 2025), the CSV copy stays v1"
  }

  assert {
    condition     = output.manifests.monthly_prefix == "validated/manifests/green/" && output.manifests.dataset_prefix == "curated/manifests/green/"
    error_message = "the prefixes later topics rely on"
  }
}

run "course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
    create_log_group         = true
    alert_email              = ""
  }

  assert {
    condition = (
      aws_lambda_function.validator.function_name == "tlc-student-validator" &&
      aws_sqs_queue.ingest.name == "tlc-student-ingest" &&
      aws_sqs_queue.dlq.name == "tlc-student-ingest-dlq" &&
      aws_sns_topic.alerts.name == "tlc-student-ingest-alerts" &&
      aws_cloudwatch_metric_alarm.dlq_not_empty.alarm_name == "tlc-student-ingest-dlq-not-empty" &&
      aws_athena_workgroup.lake.name == "tlc-student-lake" &&
      aws_glue_catalog_database.lake.name == "tlc_student_lake" &&
      aws_iam_role_policy.validator_ingest.name == "tlc-student-validator-ingest"
    )
    error_message = "every account-unique name starts with the prefix"
  }

  assert {
    condition     = aws_cloudwatch_log_group.validator[0].name == "/aws/lambda/tlc-student-validator" && aws_cloudwatch_log_group.validator[0].retention_in_days == 14
    error_message = "a prefixed function gets its own log group with a retention"
  }

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 0
    error_message = "no e-mail, no subscription"
  }
}

run "visibility_shorter_than_six_timeouts_is_refused" {
  command = plan

  variables {
    function_timeout_s   = 30
    visibility_timeout_s = 60
  }

  expect_failures = [var.visibility_timeout_s]
}

run "image_by_tag_is_refused" {
  command = plan

  variables {
    lambda_image_uri = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep:lambda-0.2.0"
  }

  expect_failures = [var.lambda_image_uri]
}
