# Stack serve of homework 3: the HTTP front of the endpoint, the prediction log, alarms and the
# replay loader. The endpoint itself is an SDK resource: deploy/deploy.py creates it from an
# Approved model package ARN before this stack, and Topic 7's CD-Lambda switches it later.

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

data "aws_caller_identity" "current" {}
