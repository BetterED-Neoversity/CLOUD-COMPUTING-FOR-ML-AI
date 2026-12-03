provider "aws" {
  region = var.region

  # TODO(A): tag every resource of the stack with course / component / owner.
}

data "aws_caller_identity" "current" {}
