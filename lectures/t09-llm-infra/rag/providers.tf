provider "aws" {
  region = var.region

  # Every resource of the stack that supports tags gets them, including the application
  # inference profile: its tags are what makes the LLM a line of its own wherever costs are grouped by tag.
  default_tags {
    tags = {
      course    = "cloud-ml"
      component = "rag"
      owner     = var.owner
    }
  }
}

data "aws_caller_identity" "current" {}

# Core of Topic 2: the bucket data with the zone docs/, the bucket names, the ECR repository.
data "terraform_remote_state" "core" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.core_state_key
    region = var.region
  }
}

# Ingest of Topic 3: the single notification of bucket data (eventbridge = true) and
# the SNS topic of alerts that the alarms of this stack reuse.
data "terraform_remote_state" "ingest" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.ingest_state_key
    region = var.region
  }
}
