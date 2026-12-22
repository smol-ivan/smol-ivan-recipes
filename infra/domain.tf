# The site's own domain, <subdomain>.<zone> (recipes.<zone> by default; D74, D104). The hosted zone
# lives in smol-ivan/smol-ivan-infra and is read from SSM (ssm.tf); both parameters are plain
# String values, so insecure_value keeps them readable in the plan. The cloudfront.net domain
# keeps working next to it.

locals {
  web_domain  = "${var.domain_subdomain}.${data.aws_ssm_parameter.dns_zone_name.insecure_value}"
  dns_zone_id = data.aws_ssm_parameter.dns_zone_id.insecure_value
}

# CloudFront requires the certificate in us-east-1. DNS validation: ACM renews it by itself as
# long as the validation record stays in the zone.
resource "aws_acm_certificate" "web" {
  provider = aws.us_east_1

  domain_name       = local.web_domain
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "web_cert_validation" {
  for_each = {
    for option in aws_acm_certificate.web.domain_validation_options : option.domain_name => {
      name   = option.resource_record_name
      type   = option.resource_record_type
      record = option.resource_record_value
    }
  }

  zone_id         = local.dns_zone_id
  name            = each.value.name
  type            = each.value.type
  records         = [each.value.record]
  ttl             = 60
  allow_overwrite = true
}

# Waits until ACM issues the certificate; the distribution takes its ARN from here, so it is only
# updated once the certificate is valid.
resource "aws_acm_certificate_validation" "web" {
  provider = aws.us_east_1

  certificate_arn         = aws_acm_certificate.web.arn
  validation_record_fqdns = [for record in aws_route53_record.web_cert_validation : record.fqdn]
}

# IPv4 and IPv6 alias records to the distribution (alias queries are free).
resource "aws_route53_record" "web_a" {
  zone_id = local.dns_zone_id
  name    = local.web_domain
  type    = "A"

  alias {
    name                   = aws_cloudfront_distribution.web.domain_name
    zone_id                = aws_cloudfront_distribution.web.hosted_zone_id
    evaluate_target_health = false
  }
}

resource "aws_route53_record" "web_aaaa" {
  zone_id = local.dns_zone_id
  name    = local.web_domain
  type    = "AAAA"

  alias {
    name                   = aws_cloudfront_distribution.web.domain_name
    zone_id                = aws_cloudfront_distribution.web.hosted_zone_id
    evaluate_target_health = false
  }
}
