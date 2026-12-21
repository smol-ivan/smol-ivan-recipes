# Container images of the API. Tags are immutable: a tag (the commit SHA) always means the same
# image, so what CI deployed can be traced and never silently replaced.
resource "aws_ecr_repository" "api" {
  name                 = "smol-ivan-recipes/${var.environment}/api"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

# Keep the latest images (the one in use is always among them) and let the rest expire.
resource "aws_ecr_lifecycle_policy" "api" {
  repository = aws_ecr_repository.api.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last ${var.ecr_images_to_keep} images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = var.ecr_images_to_keep
      }
      action = { type = "expire" }
    }]
  })
}
