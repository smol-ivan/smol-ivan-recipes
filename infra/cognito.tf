# Sign-in for the admin pages (/admin) and the API writes. A single user (the owner), created by
# hand with the AWS CLI (README, Authentication): there is no public sign-up.

locals {
  cognito_domain = "${aws_cognito_user_pool_domain.web.domain}.auth.${data.aws_region.current.region}.amazoncognito.com"
  cognito_issuer = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${aws_cognito_user_pool.users.id}"

  # Where the site runs: the own domain, the cloudfront.net domain (until it is removed; see
  # docs/PLAN.md, Pendientes) and the Astro dev server.
  web_origins = [
    "https://${local.web_domain}",
    "https://${aws_cloudfront_distribution.web.domain_name}",
    "http://localhost:4321",
  ]
}

resource "aws_cognito_user_pool" "users" {
  name = "smol-ivan-recipes-${var.environment}"

  # Managed login (the hosted sign-in pages, version 2) needs Essentials or Plus; Lite only has
  # the classic hosted UI. Essentials has a free tier of 10,000 monthly active users per account,
  # Plus has none.
  user_pool_tier      = "ESSENTIALS"
  deletion_protection = "ACTIVE"

  # Only an administrator creates users: no sign-up page.
  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  username_attributes = ["email"]
  username_configuration {
    case_sensitive = false
  }

  # Password first, then always a code from an authenticator app (TOTP). No SMS and no email
  # codes; no passwordless first factors.
  sign_in_policy {
    allowed_first_auth_factors = ["PASSWORD"]
  }

  mfa_configuration = "ON"
  software_token_mfa_configuration {
    enabled = true
  }

  password_policy {
    minimum_length                   = 14
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    password_history_size            = 5
    temporary_password_validity_days = 3
  }

  # Forgotten password: a code to the verified email (the TOTP code is still asked afterwards).
  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  auto_verified_attributes = ["email"]
  user_attribute_update_settings {
    attributes_require_verification_before_update = ["email"]
  }

  # Cognito's own sender: enough for one user (temporary password and recovery codes).
  email_configuration {
    email_sending_account = "COGNITO_DEFAULT"
  }
}

# Cognito domain with a prefix (amazoncognito.com); an own sign-in domain is pending (docs/PLAN.md).
resource "aws_cognito_user_pool_domain" "web" {
  domain                = var.cognito_domain_prefix
  user_pool_id          = aws_cognito_user_pool.users.id
  managed_login_version = 2
}

# Public client of the static site (a SPA): no secret, Authorization Code with PKCE (the client
# always sends a code challenge).
resource "aws_cognito_user_pool_client" "web" {
  name         = "web"
  user_pool_id = aws_cognito_user_pool.users.id

  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]

  callback_urls = [for origin in local.web_origins : "${origin}/admin/callback"]
  logout_urls   = [for origin in local.web_origins : "${origin}/"]

  # SRP never sends the password; no USER_PASSWORD_AUTH. No ALLOW_REFRESH_TOKEN_AUTH either:
  # Cognito refuses it with refresh token rotation (that flow is the InitiateAuth API). The site
  # refreshes through the token endpoint (/oauth2/token, grant_type=refresh_token), which works
  # with rotation and returns a new refresh token each time.
  explicit_auth_flows = ["ALLOW_USER_SRP_AUTH"]

  access_token_validity  = 1
  id_token_validity      = 1
  refresh_token_validity = var.cognito_refresh_token_days
  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  # Each refresh returns a new refresh token and revokes the old one (after a short grace period
  # for retries). Rotation does not extend the refresh token's lifetime.
  refresh_token_rotation {
    feature                    = "ENABLED"
    retry_grace_period_seconds = 10
  }

  enable_token_revocation       = true
  prevent_user_existence_errors = "ENABLED"
}

# Managed login version 2 needs a branding style per client; Cognito's default look is enough.
resource "aws_cognito_managed_login_branding" "web" {
  user_pool_id                = aws_cognito_user_pool.users.id
  client_id                   = aws_cognito_user_pool_client.web.id
  use_cognito_provided_values = true
}
