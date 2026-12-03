# Data events: who read the bucket models, who asked the knowledge base, which requests the
# guardrail checked. Management events are already in the trail of homework 1 (core,
# tlc-management), so this trail has no management selector: with advanced event selectors
# a trail logs only what the selectors name, and a second copy of management events
# would be paid ($2.00 per 100 000 events).
#
# The trail writes into the same prefix cloudtrail/ of the bucket logs: the lifecycle of 90 days
# of core applies, and the bucket policy of core already allows the ARN of <name_prefix>-data-events.
# Data events are recorded only from the moment the trail exists.
#
# Account level: CloudTrail allows five trails per Region, so in the course account this trail
# belongs to the platform (manage_account_level = false) and students query it.

resource "aws_cloudtrail" "data_events" {
  count = var.manage_account_level ? 1 : 0

  name                          = local.data_events_trail_name
  s3_bucket_name                = local.logs_bucket
  s3_key_prefix                 = "cloudtrail"
  is_multi_region_trail         = false
  include_global_service_events = false
  enable_log_file_validation    = true

  advanced_event_selector {
    name = "Objects of the bucket models"
    field_selector {
      field  = "eventCategory"
      equals = ["Data"]
    }
    field_selector {
      field  = "resources.type"
      equals = ["AWS::S3::Object"]
    }
    field_selector {
      field       = "resources.ARN"
      starts_with = ["arn:aws:s3:::${local.models_bucket}/"]
    }
  }

  advanced_event_selector {
    name = "Retrieve and RetrieveAndGenerate on the knowledge base"
    field_selector {
      field  = "eventCategory"
      equals = ["Data"]
    }
    field_selector {
      field  = "resources.type"
      equals = ["AWS::Bedrock::KnowledgeBase"]
    }
  }

  advanced_event_selector {
    name = "ApplyGuardrail and checks during model calls"
    field_selector {
      field  = "eventCategory"
      equals = ["Data"]
    }
    field_selector {
      field  = "resources.type"
      equals = ["AWS::Bedrock::Guardrail"]
    }
  }

  tags = {
    component = "govern"
  }
}
