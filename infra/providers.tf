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
