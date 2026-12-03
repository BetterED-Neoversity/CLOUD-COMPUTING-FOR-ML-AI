terraform {
  # 1.15 is the first version whose S3 backend reads the credentials of `aws login`.
  required_version = ">= 1.15.0"

  required_providers {
    aws = {
      source = "hashicorp/aws"
      # One pin for the whole course: 6.23 reads `aws login` credentials,
      # 6.35 adds aws_sagemaker_mlflow_app that Topic 5 needs.
      version = ">= 6.35, < 7.0"
    }
  }

  # Bucket, key and region come from backend.hcl, which `make bootstrap` writes:
  #   terraform init -backend-config=backend.hcl
  backend "s3" {}
}
