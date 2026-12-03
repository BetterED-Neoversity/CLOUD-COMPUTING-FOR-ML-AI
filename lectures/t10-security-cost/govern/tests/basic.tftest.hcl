# Offline test of the basic level: regexes, the grounding guardrail and the data-events trail.
#   terraform init -backend=false && terraform test -filter=tests/basic.tftest.hcl

mock_provider "aws" {
  source = "./tests"
}

override_data {
  target = data.terraform_remote_state.core
  values = {
    outputs = {
      buckets          = { data = "tlc-data-student-12345", models = "tlc-models-student-12345", logs = "tlc-logs-student-12345" }
      policy_documents = {}
    }
  }
}

override_data {
  target = data.terraform_remote_state.ingest
  values = {
    outputs = {
      athena           = { workgroup = "tlc-lake", database = "tlc_lake" }
      policy_documents = {}
    }
  }
}

override_data {
  target = data.terraform_remote_state.rag
  values = {
    outputs = {
      knowledge_base = { id = "KBSTUDENT1", arn = "arn:aws:bedrock:us-east-1:111122223333:knowledge-base/KBSTUDENT1" }
      llm            = { profile_arn = "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/abc123" }
      api            = { function_url = "https://abc123.lambda-url.us-east-1.on.aws/", function_name = "tlc-rag-api" }
      observability  = { invocation_log_group = "/tlc/bedrock/invocations" }
    }
  }
}

variables {
  owner                      = "student"
  state_bucket               = "tlc-tfstate-student-12345"
  enable_grounding_guardrail = true
}

run "basic_own_account" {
  command = plan

  assert {
    condition     = toset([for r in aws_bedrock_guardrail.rag.sensitive_information_policy_config[0].regexes_config : r.name]) == toset(["ua_phone", "ua_iban", "ua_rnokpp"])
    error_message = "regexes for +380, IBAN UA and РНОКПП"
  }

  assert {
    condition = alltrue([
      for regex in aws_bedrock_guardrail.rag.sensitive_information_policy_config[0].regexes_config :
      regex.input_enabled && regex.output_enabled &&
      regex.input_action == "ANONYMIZE" && regex.output_action == "ANONYMIZE"
      if contains(["ua_phone", "ua_iban"], regex.name)
    ])
    error_message = "A07 requires explicit input and output masking for both synthetic formats."
  }

  assert {
    condition     = toset([for f in aws_bedrock_guardrail.grounding[0].contextual_grounding_policy_config[0].filters_config : f.type]) == toset(["GROUNDING", "RELEVANCE"])
    error_message = "the grounding guardrail checks grounding and relevance"
  }

  assert {
    condition     = alltrue([for f in aws_bedrock_guardrail.grounding[0].contextual_grounding_policy_config[0].filters_config : f.threshold == 0.7])
    error_message = "the threshold of the plan is 0.7"
  }

  assert {
    condition     = length(aws_bedrock_guardrail.rag.contextual_grounding_policy_config) == 0
    error_message = "no grounding in the default service guardrail while the threshold and cost are uncalibrated"
  }

  assert {
    condition     = aws_cloudtrail.data_events[0].name == "tlc-data-events" && aws_cloudtrail.data_events[0].s3_key_prefix == "cloudtrail"
    error_message = "the trail is the one that the bucket policy of core allows, in the prefix cloudtrail/"
  }

  assert {
    condition     = aws_cloudtrail.data_events[0].enable_log_file_validation && !aws_cloudtrail.data_events[0].is_multi_region_trail
    error_message = "log file validation, one Region"
  }

  assert {
    condition = alltrue(flatten([
      for s in aws_cloudtrail.data_events[0].advanced_event_selector : [
        for f in s.field_selector : f.equals == tolist(["Data"]) if f.field == "eventCategory"
      ]
    ]))
    error_message = "every selector is for data events: no second copy of management events"
  }

  assert {
    condition     = length(aws_cloudtrail.data_events[0].advanced_event_selector) == 3
    error_message = "three selectors: objects of models, the knowledge base, the guardrail"
  }

  assert {
    condition = contains(flatten([
      for s in aws_cloudtrail.data_events[0].advanced_event_selector : [
        for f in s.field_selector : f.starts_with if f.field == "resources.ARN"
      ]
    ]), "arn:aws:s3:::tlc-models-student-12345/")
    error_message = "S3 data events only for the bucket models"
  }
}

run "basic_course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
    trail_logs_location      = "s3://platform-trails-111122223333/org/AWSLogs/111122223333/CloudTrail"
  }

  assert {
    condition     = length(aws_cloudtrail.data_events) == 0 && output.data_events_trail == null
    error_message = "course account: the data-events trail belongs to the platform"
  }

  assert {
    condition     = aws_bedrock_guardrail.grounding[0].name == "tlc-student-rag-grounding"
    error_message = "the grounding guardrail carries the prefix"
  }
}

run "own_account_with_another_prefix" {
  command = plan

  variables {
    name_prefix = "tlc-x"
  }

  # core allows <name_prefix>-data-events in the bucket policy of logs
  assert {
    condition     = aws_cloudtrail.data_events[0].name == "tlc-x-data-events"
    error_message = "the trail carries the name prefix"
  }
}

run "default_has_one_guardrail" {
  command = plan

  variables {
    enable_grounding_guardrail = false
  }

  assert {
    condition     = length(aws_bedrock_guardrail.grounding) == 0 && length(aws_bedrock_guardrail_version.grounding) == 0 && output.grounding_guardrail == null
    error_message = "the default creates only the service guardrail and its version"
  }
}
