variable "environment" {
  description = "Deployment environment. Only prod exists today; it names resources and the tags."
  type        = string
  default     = "prod"
}

variable "neon_org_id" {
  description = "Neon organization ID (org-...), from the organization's Settings page in the Neon Console."
  type        = string

  validation {
    condition     = startswith(var.neon_org_id, "org-")
    error_message = "neon_org_id must look like org-cool-sea-12345678."
  }
}

variable "github_repository" {
  description = "GitHub repository (owner/name) allowed to assume the CI role."
  type        = string
  default     = "smol-ivan/smol-ivan-recipes"
}

variable "github_oidc_subject_prefix" {
  description = <<-EOT
    Prefix of the OIDC `sub` claim GitHub sends for this repository. This repository uses
    immutable subjects (repo:<owner>@<owner_id>/<repo>@<repo_id>), which survive renames and
    transfers. Check it with:
    gh api repos/OWNER/REPO/actions/oidc/customization/sub
  EOT
  type        = string
  default     = "repo:smol-ivan@84060383/smol-ivan-recipes@1380856971"
}

variable "api_image_tag" {
  description = <<-EOT
    Tag of an image already in the ECR repository, used only to create the Lambda function (CI
    deploys later images; Terraform ignores image_uri afterwards). See the README, first
    deployment.
  EOT
  type        = string
  default     = ""
}

variable "ecr_images_to_keep" {
  description = "How many images the ECR lifecycle policy keeps."
  type        = number
  default     = 10
}

variable "cognito_domain_prefix" {
  description = <<-EOT
    Prefix of the Cognito sign-in domain (<prefix>.auth.<region>.amazoncognito.com). Unique per
    region across all AWS accounts; it may not contain aws, amazon or cognito.
  EOT
  type        = string
  default     = "smol-ivan-recipes"
}

variable "cognito_refresh_token_days" {
  description = "Days a refresh token of the web client lasts; then the owner signs in again."
  type        = number
  default     = 5
}

variable "api_throttling_rate_limit" {
  description = "Steady requests per second allowed on the API stage."
  type        = number
  default     = 10
}

variable "api_throttling_burst_limit" {
  description = "Burst of requests allowed on the API stage."
  type        = number
  default     = 20
}

variable "domain_subdomain" {
  description = "Subdomain of the shared hosted zone where the site lives: <subdomain>.<zone>."
  type        = string
  default     = "recetas"

  validation {
    condition     = can(regex("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", var.domain_subdomain))
    error_message = "domain_subdomain must be a single DNS label: lowercase letters, digits and hyphens."
  }
}
