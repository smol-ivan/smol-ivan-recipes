# One CloudFront distribution serves the static site from S3 and the API under /api, so the
# browser talks to a single origin (no CORS). It answers on the own domain (domain.tf) and still
# on its cloudfront.net domain, which keeps working during the transition (D74).

locals {
  web_origin_id = "web-s3"
  api_origin_id = "api-gateway"

  # Content-Security-Policy, checked in a browser against the build. 'unsafe-inline' is needed
  # because Astro inlines small scripts (the island loader, the view transitions bootstrap) and
  # pages use style attributes and onclick; Astro's view transitions router also inserts an empty
  # data: module script to order inline scripts after a navigation. Images are still hotlinked
  # from other sites (https:) and the ingestion form previews screenshots as blob: URLs. The admin
  # pages call Cognito's token and revoke endpoints (connect-src); going to the sign-in page is a
  # navigation, which connect-src and form-action do not cover. The directives live in csp.json,
  # which the login CSP test also reads. A hash-based policy is pending (docs/PLAN.md).
  content_security_policy = join("; ", [
    for directive in jsondecode(file("${path.module}/csp.json")).directives :
    replace(directive, "{{COGNITO_DOMAIN}}", local.cognito_domain)
  ])
}

resource "aws_cloudfront_origin_access_control" "web" {
  name                              = aws_s3_bucket.web.bucket
  description                       = "CloudFront access to the static site bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# --- Functions (viewer request) ---
resource "aws_cloudfront_function" "rewrite_index" {
  name    = "smol-ivan-recipes-${var.environment}-rewrite-index"
  comment = "Map directory-like URIs to their index.html"
  runtime = "cloudfront-js-2.0"
  code    = file("${path.module}/cloudfront-functions/rewrite-index.js")
  publish = true
}

resource "aws_cloudfront_function" "strip_api_prefix" {
  name    = "smol-ivan-recipes-${var.environment}-strip-api-prefix"
  comment = "Drop the /api prefix before the request reaches API Gateway"
  runtime = "cloudfront-js-2.0"
  code    = file("${path.module}/cloudfront-functions/strip-api-prefix.js")
  publish = true
}

# --- Policies ---
# Honors the origin's Cache-Control (CI sets it per file); compresses with gzip and brotli.
data "aws_cloudfront_cache_policy" "caching_optimized" {
  name = "Managed-CachingOptimized"
}

data "aws_cloudfront_cache_policy" "caching_disabled" {
  name = "Managed-CachingDisabled"
}

# Every header, cookie and query string except Host: API Gateway routes by its own host name.
data "aws_cloudfront_origin_request_policy" "all_viewer_except_host" {
  name = "Managed-AllViewerExceptHostHeader"
}

resource "aws_cloudfront_response_headers_policy" "security" {
  name    = "smol-ivan-recipes-${var.environment}-security-headers"
  comment = "HSTS, nosniff, frame denial, referrer policy and CSP"

  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = true
      preload                    = false
      override                   = true
    }

    content_type_options {
      override = true
    }

    frame_options {
      frame_option = "DENY"
      override     = true
    }

    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }

    content_security_policy {
      content_security_policy = local.content_security_policy
      override                = true
    }
  }
}

# --- Distribution ---
resource "aws_cloudfront_distribution" "web" {
  enabled         = true
  comment         = "smol-ivan-recipes ${var.environment}: static site and /api"
  price_class     = "PriceClass_100"
  http_version    = "http2and3"
  is_ipv6_enabled = true
  aliases         = [local.web_domain]

  origin {
    origin_id                = local.web_origin_id
    domain_name              = aws_s3_bucket.web.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.web.id
  }

  origin {
    origin_id   = local.api_origin_id
    domain_name = trimprefix(aws_apigatewayv2_api.api.api_endpoint, "https://")

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      # The API Gateway integration gives up at 29 s (lambda.tf); wait a bit longer than that.
      origin_read_timeout = 30
    }
  }

  # The static site. The rewrite function maps / and /recetas/slug to their index.html.
  default_cache_behavior {
    target_origin_id           = local.web_origin_id
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.caching_optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.rewrite_index.arn
    }
  }

  # The API, never cached. Every method: API Gateway decides which routes exist and which need a
  # token (CloudFront has no narrower set that includes POST). With caching disabled, the
  # AllViewerExceptHostHeader policy forwards the Authorization header.
  ordered_cache_behavior {
    path_pattern               = "/api/*"
    target_origin_id           = local.api_origin_id
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.caching_disabled.id
    origin_request_policy_id   = data.aws_cloudfront_origin_request_policy.all_viewer_except_host.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.strip_api_prefix.arn
    }
  }

  # Error pages apply to the whole distribution, /api included. CloudFront may list the bucket
  # (web_bucket.tf), so a missing object is a 404 instead of a 403: only 404 is mapped, and the
  # 401/403 of the API (authentication, chunk 5) pass through untouched. An API 404 still comes
  # back with this HTML body (the status code is kept).
  custom_error_response {
    error_code            = 404
    response_code         = 404
    response_page_path    = "/404.html"
    error_caching_min_ttl = 10
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  # The own domain's certificate (domain.tf), taken from the validation so the distribution waits
  # until ACM has issued it. SNI only (no dedicated IPs, which cost extra) and TLS 1.2 or later
  # with modern ciphers. CloudFront still serves its own certificate on the cloudfront.net domain.
  viewer_certificate {
    acm_certificate_arn      = aws_acm_certificate_validation.web.certificate_arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.2_2021"
  }
}
