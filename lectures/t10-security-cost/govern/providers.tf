provider "aws" {
  region = var.region

  default_tags {
    tags = {
      course    = "cloud-ml"
      component = "govern"
      owner     = var.owner
    }
  }
}

data "aws_caller_identity" "current" {}

# Earlier stacks are read from their state, never from name patterns.
# core (Topic 2): buckets models and logs, the policies of the execution roles.
data "terraform_remote_state" "core" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.core_state_key
    region = var.region
  }
}

# ingest (Topic 3): the Athena workgroup with a scan limit, the policies of the validator.
data "terraform_remote_state" "ingest" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.ingest_state_key
    region = var.region
  }
}

# rag (Topic 9): the knowledge base that the guardrail protects.
data "terraform_remote_state" "rag" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.rag_state_key
    region = var.region
  }
}
