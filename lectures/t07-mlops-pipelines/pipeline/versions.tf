terraform {
  # The same pins as the core stack of Topic 2.
  required_version = ">= 1.15.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.35, < 7.0"
    }
  }

  # Bucket and region come from backend.hcl, which `make init` writes from the backend
  # of core; the key is pipeline/terraform.tfstate.
  backend "s3" {}
}
