# Offline test of the stack, every level: a mock provider, `command = plan`, nothing is
# created and no AWS account is needed.
#   terraform init -backend=false && terraform test -filter=tests/govern.tftest.hcl
#
# The outputs of core, ingest and rag are fixed values: the stacks of Topics 2, 3 and 9
# may not exist on this machine.

mock_provider "aws" {
  source = "./tests"
}

override_data {
  target = data.terraform_remote_state.core
  values = {
    outputs = {
      buckets = {
        data   = "tlc-data-student-12345"
        models = "tlc-models-student-12345"
        logs   = "tlc-logs-student-12345"
      }
      policy_documents = {
        "sagemaker-job-permissions" = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
      }
    }
  }
}

override_data {
  target = data.terraform_remote_state.ingest
  values = {
    outputs = {
      athena = {
        workgroup = "tlc-lake"
        database  = "tlc_lake"
      }
      policy_documents = {
        "validator-ingest" = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
      }
    }
  }
}

override_data {
  target = data.terraform_remote_state.rag
  values = {
    outputs = {
      knowledge_base = {
        id  = "KBSTUDENT1"
        arn = "arn:aws:bedrock:us-east-1:111122223333:knowledge-base/KBSTUDENT1"
      }
      llm           = { profile_arn = "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/abc123" }
      api           = { function_url = "https://abc123.lambda-url.us-east-1.on.aws/", function_name = "tlc-rag-api" }
      observability = { invocation_log_group = "/tlc/bedrock/invocations" }
    }
  }
}

variables {
  owner        = "student"
  state_bucket = "tlc-tfstate-student-12345"
}

run "own_account" {
  command = plan

  assert {
    condition     = aws_bedrock_guardrail.rag.name == "tlc-rag-guardrail"
    error_message = "with the default prefix the names are those of the lesson"
  }

  assert {
    condition = alltrue([
      aws_bedrock_guardrail.rag.content_policy_config[0].tier_config[0].tier_name == "STANDARD",
      aws_bedrock_guardrail.rag.topic_policy_config[0].tier_config[0].tier_name == "STANDARD",
      aws_bedrock_guardrail.rag.cross_region_config[0].guardrail_profile_identifier == "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0",
    ])
    error_message = "Standard tier for content filters and denied topics, with the cross-Region profile it needs"
  }

  assert {
    condition = alltrue([
      for f in aws_bedrock_guardrail.rag.content_policy_config[0].filters_config :
      f.output_strength == "NONE" if f.type == "PROMPT_ATTACK"
    ]) && length([for f in aws_bedrock_guardrail.rag.content_policy_config[0].filters_config : f if f.type == "PROMPT_ATTACK"]) == 1
    error_message = "one Prompt Attack filter, on the input only"
  }

  assert {
    condition     = length(aws_bedrock_guardrail.rag.content_policy_config[0].filters_config) == 6
    error_message = "five content filters and Prompt Attack"
  }

  assert {
    condition     = length(aws_bedrock_guardrail.rag.topic_policy_config[0].topics_config) >= 1 && aws_bedrock_guardrail.rag.topic_policy_config[0].topics_config[0].type == "DENY"
    error_message = "at least one denied topic"
  }

  assert {
    condition     = length(aws_bedrock_guardrail.rag.topic_policy_config[0].topics_config[0].definition) <= 1000
    error_message = "a topic definition of the Standard tier has at most 1 000 characters"
  }

  assert {
    condition     = output.rag.function_url == "https://abc123.lambda-url.us-east-1.on.aws/"
    error_message = "the red-team calls the Function URL of the rag stack (contract §6)"
  }

  assert {
    condition     = aws_ssm_parameter.guardrail.name == "/tlc/rag/guardrail"
    error_message = "the RAG service finds the guardrail under /<prefix>/rag/guardrail"
  }

  assert {
    condition     = aws_glue_catalog_database.audit.name == "tlc_audit"
    error_message = "Athena database names have underscores, not hyphens"
  }

  assert {
    condition     = aws_glue_catalog_table.cloudtrail.storage_descriptor[0].location == "s3://tlc-logs-student-12345/cloudtrail/AWSLogs/111122223333/CloudTrail/us-east-1"
    error_message = "the table reads the prefix cloudtrail/ of the bucket logs of core"
  }

  assert {
    condition = alltrue([
      aws_glue_catalog_table.cloudtrail.parameters["projection.enabled"] == "true",
      aws_glue_catalog_table.cloudtrail.parameters["projection.timestamp.range"] == "2025/01/01,NOW",
      endswith(aws_glue_catalog_table.cloudtrail.parameters["storage.location.template"], "/CloudTrail/us-east-1/$${timestamp}"),
    ])
    error_message = "partition projection by day from the start of the course"
  }

  assert {
    condition     = length(aws_accessanalyzer_analyzer.external) == 1 && aws_accessanalyzer_analyzer.external[0].type == "ACCOUNT"
    error_message = "own account: an external access analyzer (free), not unused access (paid)"
  }
}

run "course_account" {
  command = plan

  variables {
    name_prefix              = "tlc-student"
    permissions_boundary_arn = "arn:aws:iam::111122223333:policy/course-boundary"
    manage_account_level     = false
    trail_logs_location      = "s3://platform-trails-111122223333/org/AWSLogs/111122223333/CloudTrail"
  }

  assert {
    condition     = aws_bedrock_guardrail.rag.name == "tlc-student-rag-guardrail" && aws_ssm_parameter.guardrail.name == "/tlc-student/rag/guardrail"
    error_message = "every account-unique name starts with the prefix"
  }

  assert {
    condition     = output.rag.function_url == "https://abc123.lambda-url.us-east-1.on.aws/" && aws_ssm_parameter.guardrail.type == "String"
    error_message = "course account: the same service URL, and the hook parameter the service reads"
  }

  assert {
    condition     = aws_glue_catalog_database.audit.name == "tlc_student_audit"
    error_message = "the prefix becomes an Athena name with underscores"
  }

  assert {
    condition     = length(aws_accessanalyzer_analyzer.external) == 0
    error_message = "course account: the analyzer belongs to the platform"
  }

  assert {
    condition     = aws_glue_catalog_table.cloudtrail.storage_descriptor[0].location == "s3://platform-trails-111122223333/org/AWSLogs/111122223333/CloudTrail/us-east-1"
    error_message = "course account: the table reads the platform's trails"
  }
}
