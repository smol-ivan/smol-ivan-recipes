# Values published by smol-ivan/smol-ivan-infra under /shared/.
data "aws_ssm_parameter" "github_oidc_provider_arn" {
  name = "/shared/github/oidc_provider_arn"
}

# The Route 53 hosted zone of the own domain (D74). zone_name has no trailing dot.
data "aws_ssm_parameter" "dns_zone_id" {
  name = "/shared/dns/zone_id"
}

data "aws_ssm_parameter" "dns_zone_name" {
  name = "/shared/dns/zone_name"
}
