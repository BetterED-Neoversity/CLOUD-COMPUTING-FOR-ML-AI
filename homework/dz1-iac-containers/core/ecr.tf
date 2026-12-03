# One repository, two image targets of tlc-prep: tags lambda-<version> and
# processing-<version> cannot be overwritten; dev-* tags can, for experiments.

resource "aws_ecr_repository" "tlc_prep" {
  name                 = local.ecr_repository
  image_tag_mutability = "IMMUTABLE_WITH_EXCLUSION"
  force_delete         = var.force_destroy

  image_tag_mutability_exclusion_filter {
    filter      = "dev-*"
    filter_type = "WILDCARD"
  }

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    component = "compute"
  }
}

resource "aws_ecr_lifecycle_policy" "tlc_prep" {
  repository = aws_ecr_repository.tlc_prep.name
  policy = jsonencode({
    rules = [
      for i, target in ["lambda", "processing"] : {
        rulePriority = i + 1
        description  = "keep the last 5 ${target} images"
        selection = {
          tagStatus     = "tagged"
          tagPrefixList = ["${target}-"]
          countType     = "imageCountMoreThan"
          countNumber   = 5
        }
        action = { type = "expire" }
      }
    ]
  })
}
