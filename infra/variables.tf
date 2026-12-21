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
