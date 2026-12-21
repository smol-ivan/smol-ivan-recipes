# Values published by smol-ivan/smol-ivan-infra under /shared/.
data "aws_ssm_parameter" "github_oidc_provider_arn" {
  name = "/shared/github/oidc_provider_arn"
}
