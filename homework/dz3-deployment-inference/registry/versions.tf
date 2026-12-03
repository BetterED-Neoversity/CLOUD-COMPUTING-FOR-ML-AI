terraform {
  required_version = ">= 1.15.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.35, < 7.0"
    }
  }

  # Bucket and region come from backend.hcl, which `make init` writes from core's backend.hcl;
  # the key is registry/terraform.tfstate.
  backend "s3" {}
}
