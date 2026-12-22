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

output "api_url" {
  description = "Public URL of the API: set it as the API_URL repository variable (the smoke test uses it)."
  value       = aws_apigatewayv2_api.api.api_endpoint
}

output "ecr_repository_url" {
  description = "ECR repository of the API image."
  value       = aws_ecr_repository.api.repository_url
}

output "api_function_name" {
  description = "Name of the API Lambda function."
  value       = aws_lambda_function.api.function_name
}

output "web_url" {
  description = "Public URL of the site (own domain): set it as the WEB_URL repository variable."
  value       = "https://${local.web_domain}"
}

output "cloudfront_url" {
  description = "The distribution's cloudfront.net URL, which keeps serving the same site."
  value       = "https://${aws_cloudfront_distribution.web.domain_name}"
}

output "web_bucket_name" {
  description = "S3 bucket of the static site: set it as the WEB_BUCKET repository variable."
  value       = aws_s3_bucket.web.bucket
}

output "cognito_user_pool_id" {
  description = "Cognito user pool ID (for the admin-create-user command in the README)."
  value       = aws_cognito_user_pool.users.id
}

output "cognito_client_id" {
  description = "Public app client of the site: set it as the COGNITO_CLIENT_ID repository variable."
  value       = aws_cognito_user_pool_client.web.id
}

output "cognito_domain" {
  description = "Managed login domain: set it as the COGNITO_DOMAIN repository variable."
  value       = local.cognito_domain
}

output "cognito_issuer" {
  description = "Token issuer: set it as the COGNITO_ISSUER repository variable."
  value       = local.cognito_issuer
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID: set it as the CLOUDFRONT_DISTRIBUTION_ID repository variable."
  value       = aws_cloudfront_distribution.web.id
}
