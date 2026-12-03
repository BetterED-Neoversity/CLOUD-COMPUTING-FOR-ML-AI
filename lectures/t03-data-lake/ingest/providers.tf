provider "aws" {
  region = var.region

  default_tags {
    tags = {
      course    = "cloud-ml"
      component = "ingest"
      owner     = var.owner
    }
  }
}

data "aws_caller_identity" "current" {}

# Core of Topic 2: bucket names, the execution role of the validator, the ECR repository.
# Its names are never repeated here: they come from its state.
data "terraform_remote_state" "core" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.core_state_key
    region = var.region
  }
}
