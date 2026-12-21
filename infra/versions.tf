terraform {
  # 1.11 for write-only arguments (value_wo), 1.10 for ephemeral resources.
  required_version = ">= 1.11"

  # Configured at init time: terraform init -backend-config=backend.hcl
  backend "s3" {}

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    # Official provider, in beta: Terraform only installs a beta release when the version is
    # exact. Review the changelog and run a plan before changing it.
    neon = {
      source  = "neondatabase/neon"
      version = "0.19.0-beta.4"
    }
  }
}
