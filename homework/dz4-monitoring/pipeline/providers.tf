provider "aws" {
  region = var.region

  default_tags {
    tags = {
      course    = "cloud-ml"
      component = "pipeline"
      owner     = var.owner
    }
  }
}

data "aws_caller_identity" "current" {}

# Earlier stacks are read from their state; their names are never repeated here.
data "terraform_remote_state" "core" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.core_state_key
    region = var.region
  }
}

data "terraform_remote_state" "ingest" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.ingest_state_key
    region = var.region
  }
}

# The serve stack of Topic 6 (homework 3). Its output endpoint = { name, variant_name,
# execution_role_arn } is assumed;
# the defaults stand in while that output does not exist.
data "terraform_remote_state" "serve" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = var.serve_state_key
    region = var.region
  }
  defaults = {
    endpoint = null
  }
}
