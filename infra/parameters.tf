# Secrets live in SSM Parameter Store as SecureString (standard tier, free, encrypted with the
# AWS-managed key alias/aws/ssm). No secret value is written in Terraform code.

# Direct connection string (it includes sslmode=require). Read through an ephemeral resource and
# handed to a write-only argument, so it never reaches the Terraform state.
ephemeral "neon_connection_uri" "app" {
  project_id  = neon_project.recipes.id
  branch_id   = neon_project.recipes.branch.id
  endpoint_id = neon_project.recipes.primary_compute.id
  database    = neon_database.recipes.name
  role        = neon_role.app.name
}

resource "aws_ssm_parameter" "database_url" {
  name        = "/smol-ivan-recipes/${var.environment}/database-url"
  description = "Neon connection string (DATABASE_URL) of the recipes API"
  type        = "SecureString"
  tier        = "Standard"

  value_wo = ephemeral.neon_connection_uri.app.uri
  # value_wo is never stored, so Terraform cannot see changes: bump this to push a new value
  # (for example after rotating the role's password).
  value_wo_version = 1
}

# Fine-grained GitHub PAT that launches the site deploy (POST /admin/publish, D98): only this
# repository, Actions: read and write. Created with a placeholder like the USDA key; put the real
# token with the AWS CLI (see README). On a 401 from GitHub the API reads it again, so rotating it
# needs no restart.
resource "aws_ssm_parameter" "github_dispatch_token" {
  name        = "/smol-ivan-recipes/${var.environment}/github-dispatch-token"
  description = "Fine-grained GitHub PAT for workflow_dispatch of ci.yml (set by hand)"
  type        = "SecureString"
  tier        = "Standard"
  value       = "placeholder-set-with-the-cli"

  lifecycle {
    ignore_changes = [value]
  }
}

# Created with a placeholder; put the real key with the AWS CLI (see README). Terraform ignores
# the value afterwards. The API treats it as a real key until it is replaced.
resource "aws_ssm_parameter" "usda_api_key" {
  name        = "/smol-ivan-recipes/${var.environment}/usda-api-key"
  description = "USDA FoodData Central API key (set by hand)"
  type        = "SecureString"
  tier        = "Standard"
  value       = "placeholder-set-with-the-cli"

  lifecycle {
    ignore_changes = [value]
  }
}
