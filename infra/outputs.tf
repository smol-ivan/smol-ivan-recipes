# No secrets here: only identifiers.
output "github_actions_role_arn" {
  description = "Role for GitHub Actions: set it as the AWS_ROLE_ARN repository variable."
  value       = aws_iam_role.github_actions.arn
}

output "database_url_parameter_name" {
  description = "SSM parameter with the Neon connection string."
  value       = aws_ssm_parameter.database_url.name
}

output "usda_api_key_parameter_name" {
  description = "SSM parameter for the USDA key (set the value with the AWS CLI)."
  value       = aws_ssm_parameter.usda_api_key.name
}

output "neon_project_id" {
  description = "Neon project ID."
  value       = neon_project.recipes.id
}

output "neon_database_name" {
  description = "Neon database name."
  value       = neon_database.recipes.name
}
