provider "aws" {
  region = var.region

  default_tags {
    tags = {
      course    = "cloud-ml"
      component = "observability"
      owner     = var.owner
    }
  }
}

data "aws_caller_identity" "current" {}

# Earlier stacks are read from their state; their names are never repeated here.
data "terraform_remote_state" "core" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "core/terraform.tfstate", region = var.region }
}

data "terraform_remote_state" "ingest" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "ingest/terraform.tfstate", region = var.region }
}

data "terraform_remote_state" "serve" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "serve/terraform.tfstate", region = var.region }
}

data "terraform_remote_state" "pipeline" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "pipeline/terraform.tfstate", region = var.region }
}
