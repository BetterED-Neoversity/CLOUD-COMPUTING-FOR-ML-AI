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
      ecr_repository_url = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep"
    }
  }
}

# The state of ingest (Topic 3): the two outputs this stack reads.
override_data {
  target          = data.terraform_remote_state.ingest
  override_during = plan
  values = {
    outputs = {
      manifests = {
        monthly_prefix = "validated/manifests/green/"
        dataset_prefix = "curated/manifests/green/"
        eventbridge    = true
      }
      alerts = {
        topic_arn  = "arn:aws:sns:us-east-1:111122223333:tlc-ingest-alerts"
        alarm_name = "tlc-ingest-dlq-not-empty"
      }
    }
  }
}

override_data {
  target          = data.aws_cloudwatch_log_group.invocations
  override_during = plan
  values = {
    arn = "arn:aws:logs:us-east-1:111122223333:log-group:/platform/bedrock-invocations"
  }
}

# The mock gives random strings for computed attributes; ARNs used in policies get real shapes.
override_resource {
  target          = aws_bedrockagent_knowledge_base.rag
  override_during = plan
  values = {
    id  = "KBTEST1234"
    arn = "arn:aws:bedrock:us-east-1:111122223333:knowledge-base/KBTEST1234"
  }
}

override_resource {
  target          = aws_bedrockagent_data_source.docs
  override_during = plan
  values = {
    data_source_id = "DSTEST1234"
  }
}

override_resource {
  target          = aws_s3vectors_index.docs
  override_during = plan
  values = {
    index_arn = "arn:aws:s3vectors:us-east-1:111122223333:bucket/tlc-vectors-student/index/docs"
  }
}

override_resource {
  target          = aws_bedrock_inference_profile.llm
  override_during = plan
  values = {
    arn = "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/proftest1234"
  }
}

override_resource {
  target          = aws_sqs_queue.sync
  override_during = plan
  values = {
    arn = "arn:aws:sqs:us-east-1:111122223333:tlc-rag-sync"
    id  = "https://sqs.us-east-1.amazonaws.com/111122223333/tlc-rag-sync"
  }
}

override_resource {
  target          = aws_cloudwatch_event_rule.docs
  override_during = plan
  values = {
    arn = "arn:aws:events:us-east-1:111122223333:rule/tlc-rag-docs"
  }
}

override_resource {
  target          = aws_cloudwatch_log_group.api
  override_during = plan
  values = {
    arn = "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/tlc-rag-api"
  }
}

override_resource {
  target          = aws_cloudwatch_log_group.sync
  override_during = plan
  values = {
    arn = "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/tlc-rag-sync"
  }
}

override_resource {
  target          = aws_cloudwatch_log_group.invocations
  override_during = plan
  values = {
    arn = "arn:aws:logs:us-east-1:111122223333:log-group:/aws/bedrock/tlc-invocations"
  }
}

# Values an assertion depends on are set here, so that your own terraform.tfvars does not change the test.
variables {
  owner            = "student"
  state_bucket     = "tlc-tfstate-student-12345"
  lambda_image_uri = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  max_tokens       = 512
}

run "own_account_defaults" {
  command = plan

  assert {
    condition = (
      aws_s3vectors_vector_bucket.rag.vector_bucket_name == "tlc-vectors-student" &&
      aws_bedrockagent_knowledge_base.rag.name == "tlc-rag-kb" &&
      aws_lambda_function.api.function_name == "tlc-rag-api" &&
      aws_lambda_function.sync.function_name == "tlc-rag-sync" &&
      aws_sqs_queue.sync.name == "tlc-rag-sync" &&
      aws_sqs_queue.sync_dlq.name == "tlc-rag-sync-dlq" &&
      aws_cloudwatch_event_rule.docs.name == "tlc-rag-docs" &&
      aws_bedrock_inference_profile.llm.name == "tlc-rag-llm" &&
      aws_iam_role.kb.name == "tlc-bedrock-kb" &&
      aws_iam_role.api.name == "tlc-lambda-rag" &&
      aws_iam_role.sync.name == "tlc-lambda-rag-sync"
    )
    error_message = "with the default prefix the names are the plan's"
  }

  assert {
    condition = (
      aws_s3vectors_index.docs.dimension == 1024 &&
      aws_s3vectors_index.docs.data_type == "float32" &&
      aws_s3vectors_index.docs.distance_metric == "cosine" &&
      contains(aws_s3vectors_index.docs.metadata_configuration[0].non_filterable_metadata_keys, "AMAZON_BEDROCK_TEXT")
    )
    error_message = "the index matches Titan V2 (1024, float32) and keeps the chunk text non-filterable"
  }

  assert {
    condition = (
      aws_bedrockagent_knowledge_base.rag.storage_configuration[0].type == "S3_VECTORS" &&
      aws_bedrockagent_knowledge_base.rag.knowledge_base_configuration[0].vector_knowledge_base_configuration[0].embedding_model_arn == "arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0"
    )
    error_message = "the knowledge base stores vectors in S3 Vectors and embeds with Titan V2"
  }

  assert {
    condition = (
      aws_bedrockagent_data_source.docs.data_source_configuration[0].s3_configuration[0].bucket_arn == "arn:aws:s3:::tlc-data-student-12345" &&
      contains(aws_bedrockagent_data_source.docs.data_source_configuration[0].s3_configuration[0].inclusion_prefixes, "docs/") &&
      aws_bedrockagent_data_source.docs.vector_ingestion_configuration[0].chunking_configuration[0].chunking_strategy == "FIXED_SIZE"
    )
    error_message = "the data source reads only docs/ of the bucket data, fixed-size chunks"
  }

  assert {
    condition = (
      jsondecode(aws_cloudwatch_event_rule.docs.event_pattern).source == ["aws.s3"] &&
      contains(jsondecode(aws_cloudwatch_event_rule.docs.event_pattern)["detail-type"], "Object Created") &&
      contains(jsondecode(aws_cloudwatch_event_rule.docs.event_pattern)["detail-type"], "Object Deleted") &&
      jsondecode(aws_cloudwatch_event_rule.docs.event_pattern).detail.bucket.name == ["tlc-data-student-12345"] &&
      jsondecode(aws_cloudwatch_event_rule.docs.event_pattern).detail.object.key[0].prefix == "docs/"
    )
    error_message = "TODO 1: created and deleted documents under docs/ of the bucket data, nothing else"
  }

  assert {
    condition     = jsondecode(aws_sqs_queue_policy.sync.policy).Statement[0].Condition.ArnEquals["aws:SourceArn"] == "arn:aws:events:us-east-1:111122223333:rule/tlc-rag-docs"
    error_message = "only the docs rule may send into the sync queue"
  }

  assert {
    condition = (
      aws_lambda_event_source_mapping.sync.maximum_batching_window_in_seconds == 60 &&
      aws_lambda_event_source_mapping.sync.scaling_config[0].maximum_concurrency == 2 &&
      contains(aws_lambda_event_source_mapping.sync.function_response_types, "ReportBatchItemFailures")
    )
    error_message = "events are batched for a minute, two concurrent invocations at most, partial batch response"
  }

  assert {
    condition     = aws_sqs_queue.sync.visibility_timeout_seconds >= 6 * aws_lambda_function.sync.timeout
    error_message = "visibility timeout of at least 6 × the function timeout"
  }

  assert {
    condition = (
      aws_lambda_function.api.image_config[0].command == tolist(["tlc_prep.rag_api.handler"]) &&
      aws_lambda_function.sync.image_config[0].command == tolist(["tlc_prep.kb_sync.handler"])
    )
    error_message = "both functions run modules of the tlc-prep image"
  }

  assert {
    condition     = aws_lambda_function_url.api.authorization_type == "AWS_IAM"
    error_message = "the Function URL only accepts signed requests"
  }

  assert {
    condition = (
      aws_lambda_function.api.environment[0].variables.MODEL_ARN == "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/proftest1234" &&
      aws_lambda_function.api.environment[0].variables.MAX_TOKENS == "512" &&
      aws_lambda_function.api.environment[0].variables.KB_ID == "KBTEST1234"
    )
    error_message = "the function calls the profile, not a model ID, with max_tokens from configuration"
  }

  assert {
    condition = (
      aws_lambda_function.api.environment[0].variables.GUARDRAIL_PARAM == "/tlc/rag/guardrail" &&
      anytrue([for s in jsondecode(aws_iam_role_policy.api.policy).Statement :
      s.Action == "ssm:GetParameter" && s.Resource == "arn:aws:ssm:us-east-1:111122223333:parameter/tlc/rag/guardrail"])
    )
    error_message = "the API reads exactly one SSM parameter: the guardrail of Topic 10"
  }

  assert {
    condition = anytrue([for s in jsondecode(aws_iam_role_policy.api.policy).Statement :
      s.Action == "bedrock:ApplyGuardrail" &&
      contains(s.Resource, "arn:aws:bedrock:us-east-1:111122223333:guardrail/*") &&
      contains(s.Resource, "arn:aws:bedrock:us-west-2:111122223333:guardrail-profile/us.guardrail.v1:0") &&
    length(s.Resource) == 4])
    error_message = "the API may apply the guardrails of its account, also through the guardrail profile in its three Regions"
  }

  assert {
    condition     = aws_bedrock_inference_profile.llm.model_source[0].copy_from == "arn:aws:bedrock:us-east-1:111122223333:inference-profile/us.amazon.nova-2-lite-v1:0"
    error_message = "the default profile copies the US Geo Nova 2 Lite system profile"
  }

  assert {
    condition = (
      aws_lambda_function.api.environment[0].variables.PRICE_INPUT_PER_1K == "0.00033" &&
      aws_lambda_function.api.environment[0].variables.PRICE_OUTPUT_PER_1K == "0.00275"
    )
    error_message = "the default estimate uses the Nova 2 Lite US Geo Standard token rates"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.api.policy).Statement :
      s.Resource != "*" && !contains(flatten([s.Action]), "bedrock:*")
    ])
    error_message = "no wildcard resource and no bedrock:* in the API role"
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.api.policy).Statement :
      try(s.Condition.StringEquals["bedrock:InferenceProfileArn"], "") == "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/proftest1234" &&
      toset(flatten([s.Resource])) == toset([
        "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-2-lite-v1:0",
        "arn:aws:bedrock:us-east-2::foundation-model/amazon.nova-2-lite-v1:0",
        "arn:aws:bedrock:us-west-2::foundation-model/amazon.nova-2-lite-v1:0",
      ]) &&
      contains(flatten([s.Action]), "bedrock:InvokeModelWithResponseStream")
    ])
    error_message = "TODO 2: the model may be invoked only through the profile, including the streaming action"
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.kb.policy).Statement :
      s.Resource == "arn:aws:s3vectors:us-east-1:111122223333:bucket/tlc-vectors-student/index/docs" && contains(s.Action, "s3vectors:PutVectors")
    ])
    error_message = "the knowledge base role writes vectors only into its own index"
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.kb.policy).Statement :
      s.Action == "s3:GetObject" && s.Resource == "arn:aws:s3:::tlc-data-student-12345/docs/*"
    ])
    error_message = "the knowledge base role reads only docs/"
  }

  assert {
    condition = (
      length(aws_bedrock_model_invocation_logging_configuration.this) == 1 &&
      aws_bedrock_model_invocation_logging_configuration.this[0].logging_config[0].text_data_delivery_enabled &&
      !aws_bedrock_model_invocation_logging_configuration.this[0].logging_config[0].embedding_data_delivery_enabled &&
      aws_cloudwatch_log_group.invocations[0].name == "/aws/bedrock/tlc-invocations" &&
      aws_cloudwatch_log_group.invocations[0].retention_in_days == 7
    )
    error_message = "own account: invocation logging of text into a group with a 7-day retention"
  }

  assert {
    condition = (
      aws_cloudwatch_log_group.kb[0].name == "/aws/vendedlogs/bedrock/tlc-rag-kb" &&
      aws_cloudwatch_log_delivery_source.kb[0].log_type == "APPLICATION_LOGS" &&
      aws_cloudwatch_log_group.api.retention_in_days == 14
    )
    error_message = "ingestion logs of every file and the function logs have a retention"
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.throttles.namespace == "AWS/Bedrock" &&
      aws_cloudwatch_metric_alarm.throttles.metric_name == "InvocationThrottles" &&
      aws_cloudwatch_metric_alarm.daily_cost.namespace == "TLC/RAG" &&
      aws_cloudwatch_metric_alarm.daily_cost.period == 86400 &&
      aws_cloudwatch_metric_alarm.daily_cost.alarm_actions == toset(["arn:aws:sns:us-east-1:111122223333:tlc-ingest-alerts"])
    )
    error_message = "two alarms, both into the SNS topic of ingest"
  }

  assert {
    condition     = aws_iam_role.api.permissions_boundary == null
    error_message = "no boundary in your own account"
  }
}

run "course_account" {
  command = plan

  variables {
    name_prefix               = "tlc-student"
    permissions_boundary_arn  = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level      = false
    invocation_log_group_name = "/platform/bedrock-invocations"
  }

  assert {
    condition = (
      aws_s3vectors_vector_bucket.rag.vector_bucket_name == "tlc-student-vectors-student" &&
      aws_bedrockagent_knowledge_base.rag.name == "tlc-student-rag-kb" &&
      aws_lambda_function.api.function_name == "tlc-student-rag-api" &&
      aws_lambda_function.sync.function_name == "tlc-student-rag-sync" &&
      aws_cloudwatch_event_rule.docs.name == "tlc-student-rag-docs" &&
      aws_bedrock_inference_profile.llm.name == "tlc-student-rag-llm" &&
      aws_cloudwatch_metric_alarm.throttles.alarm_name == "tlc-student-rag-throttles" &&
      aws_cloudwatch_log_group.api.name == "/aws/lambda/tlc-student-rag-api"
    )
    error_message = "every account-unique name starts with the prefix"
  }

  assert {
    condition = alltrue([
      for r in [aws_iam_role.kb, aws_iam_role.api, aws_iam_role.sync] :
      r.permissions_boundary == "arn:aws:iam::111122223333:policy/course-boundary" && startswith(r.name, "tlc-student-")
    ])
    error_message = "every role has the boundary and the prefix"
  }

  assert {
    condition = (
      aws_lambda_function.api.environment[0].variables.GUARDRAIL_PARAM == "/tlc-student/rag/guardrail" &&
      anytrue([for s in jsondecode(aws_iam_role_policy.api.policy).Statement :
      s.Action == "ssm:GetParameter" && s.Resource == "arn:aws:ssm:us-east-1:111122223333:parameter/tlc-student/rag/guardrail"])
    )
    error_message = "the guardrail parameter carries the prefix of the course account"
  }

  assert {
    condition = anytrue([for s in jsondecode(aws_iam_role_policy.api.policy).Statement :
    s.Action == "bedrock:ApplyGuardrail" && contains(s.Resource, "arn:aws:bedrock:us-east-2:111122223333:guardrail-profile/us.guardrail.v1:0")])
    error_message = "the course account keeps ApplyGuardrail on the guardrail and the guardrail profile"
  }

  assert {
    condition = (
      length(aws_bedrock_model_invocation_logging_configuration.this) == 0 &&
      length(aws_iam_role.invocation_logging) == 0 &&
      length(aws_cloudwatch_log_group.invocations) == 0 &&
      length(aws_cloudwatch_log_delivery.kb) == 0 &&
      output.knowledge_base.log_group == null &&
      output.observability.invocation_log_group == "/platform/bedrock-invocations"
    )
    error_message = "course account: invocation logging belongs to the platform, the stack only reads its group"
  }
}

run "cross_region_profile" {
  command = plan

  variables {
    llm_model_id      = "us.anthropic.claude-haiku-5-5"
    llm_model_regions = ["us-east-1", "us-east-2", "us-west-2"]
  }

  assert {
    condition     = aws_bedrock_inference_profile.llm.model_source[0].copy_from == "arn:aws:bedrock:us-east-1:111122223333:inference-profile/us.anthropic.claude-haiku-5-5"
    error_message = "a us. profile is copied from the system inference profile"
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.api.policy).Statement :
      length(flatten([s.Resource])) == 3 && contains(flatten([s.Resource]), "arn:aws:bedrock:us-west-2::foundation-model/anthropic.claude-haiku-5-5")
    ])
    error_message = "the policy lists the foundation model in every Region of the profile"
  }
}

run "ingest_without_eventbridge_is_refused" {
  command = plan

  override_data {
    target = data.terraform_remote_state.ingest
    values = {
      outputs = {
        manifests = { eventbridge = false }
        alerts    = { topic_arn = "arn:aws:sns:us-east-1:111122223333:tlc-ingest-alerts" }
      }
    }
  }

  expect_failures = [aws_cloudwatch_event_rule.docs]
}

run "course_account_without_log_group_still_deploys" {
  command = plan

  variables {
    name_prefix          = "tlc-student"
    manage_account_level = false
  }

  assert {
    condition     = length(data.aws_cloudwatch_log_group.invocations) == 0 && output.observability.invocation_log_group == null
    error_message = "without the log group name the stack deploys; only the invocation log is missing"
  }
}

run "image_by_tag_is_refused" {
  command = plan

  variables {
    lambda_image_uri = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep:lambda-0.9.0"
  }

  expect_failures = [var.lambda_image_uri]
}

run "big_max_tokens_is_refused" {
  command = plan

  variables {
    max_tokens = 4096
  }

  expect_failures = [var.max_tokens]
}
