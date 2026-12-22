provider "aws" {
  region = "us-west-2"

  default_tags {
    tags = {
      project     = "smol-ivan-recipes"
      environment = var.environment
      managed_by  = "terraform"
    }
  }
}

# Reads NEON_API_KEY from the environment (see .envrc.local). Never set api_key here.
provider "neon" {}

# CloudFront only accepts ACM certificates from us-east-1. This alias is used for the site's
# certificate and nothing else; every other resource stays in us-west-2.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      project     = "smol-ivan-recipes"
      environment = var.environment
      managed_by  = "terraform"
    }
  }
}
