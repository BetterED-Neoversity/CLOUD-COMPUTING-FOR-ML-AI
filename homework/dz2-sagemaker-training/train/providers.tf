provider "aws" {
  region = var.region

  # Tags every resource of this stack. SageMaker jobs are SDK calls, not Terraform resources:
  # they get the same tags from course_tags() in the launchers.
  default_tags {
    tags = {
      course    = "cloud-ml"
      component = "train"
      owner     = var.owner
    }
  }
}
