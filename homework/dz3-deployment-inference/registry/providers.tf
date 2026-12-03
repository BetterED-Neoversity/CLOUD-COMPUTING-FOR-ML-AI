provider "aws" {
  region = var.region

  # Tags every resource of this stack: the MLflow App, the group (its versions take these tags),
  # the roles. Tuning and evaluation jobs are SDK calls and get course_tags() in the steps.
  default_tags {
    tags = {
      course    = "cloud-ml"
      component = "registry"
      owner     = var.owner
    }
  }
}
