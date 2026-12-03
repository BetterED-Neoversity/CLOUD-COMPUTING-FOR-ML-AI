provider "aws" {
  region = var.region

  # Tags every resource of this stack. The endpoint, its configs and models are SDK resources
  # (deploy/deploy.py): they get the same tags from course_tags("serve") in each create call.
  default_tags {
    tags = {
      course    = "cloud-ml"
      component = "serve"
      owner     = var.owner
    }
  }
}
