data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  api_function_name = "smol-ivan-recipes-${var.environment}-api"

  # Built by hand, not read from the function: the CI role policy needs it before the function
  # exists (see the first deployment in the README).
  api_function_arn = "arn:aws:lambda:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:function:${local.api_function_name}"

  log_retention_days = 14

  # API Gateway cuts an integration at 30 s (a hard limit). The Lambda gives up first, at 28 s,
  # and the integration at 29 s, so the client gets a clean error instead of an abrupt 504.
  # The budget covers a Neon wake-up (connect timeout 15 s) plus the query.
  lambda_timeout_s       = 28
  integration_timeout_ms = 29000
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.api_function_name}"
  retention_in_days = local.log_retention_days
}

# --- Execution role: least privilege ---
data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api" {
  name               = "${local.api_function_name}-execution"
  description        = "Execution role of the recipes API Lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

data "aws_iam_policy_document" "api_execution" {
  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }

  statement {
    sid     = "ReadSecrets"
    actions = ["ssm:GetParameter", "ssm:GetParameters"]
    resources = [
      aws_ssm_parameter.database_url.arn,
      aws_ssm_parameter.usda_api_key.arn,
      aws_ssm_parameter.github_dispatch_token.arn,
    ]
  }

  statement {
    sid       = "DecryptSecretsThroughSsm"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_alias.ssm.target_key_arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${data.aws_region.current.region}.amazonaws.com"]
    }
  }

  # Claude only. An inference profile ("us." or "global.") routes the call to a model in some
  # region, so the foundation model ARN has a wildcard region.
  statement {
    sid     = "InvokeClaude"
    actions = ["bedrock:InvokeModel"]
    resources = [
      "arn:aws:bedrock:*::foundation-model/anthropic.*",
      "arn:aws:bedrock:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:inference-profile/us.anthropic.*",
      "arn:aws:bedrock:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:inference-profile/global.anthropic.*",
    ]
  }
}

resource "aws_iam_role_policy" "api_execution" {
  name   = "api-execution"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api_execution.json
}

# --- Function ---
# The function cannot exist without an image, and CI deploys new ones afterwards. So Terraform
# only uses api_image_tag to create it and then ignores image_uri.
resource "aws_lambda_function" "api" {
  function_name = local.api_function_name
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.api.repository_url}:${var.api_image_tag}"
  architectures = ["arm64"]
  memory_size   = 512
  timeout       = local.lambda_timeout_s

  # No secret here: the app gets the names of its SSM parameters and reads them at cold start.
  # The Lambda Web Adapter settings (port, readiness check) live in the image.
  environment {
    variables = {
      APP_ENV = "production"
      # Anonymous requests only see published recipes; a valid token sees drafts too (D79).
      PUBLISHED_ONLY = "true"
      # The API refuses to start in production without it, and checks every token itself too.
      AUTH_ENABLED               = "true"
      COGNITO_USER_POOL_ID       = aws_cognito_user_pool.users.id
      COGNITO_CLIENT_ID          = aws_cognito_user_pool_client.web.id
      DATABASE_URL_SSM_PARAMETER = aws_ssm_parameter.database_url.name
      USDA_API_KEY_SSM_PARAMETER = aws_ssm_parameter.usda_api_key.name
      # "Publicar cambios" launches the site deploy through GitHub (D96, D98).
      PUBLISH_ENABLED                     = "true"
      GITHUB_DISPATCH_TOKEN_SSM_PARAMETER = aws_ssm_parameter.github_dispatch_token.name
      BEDROCK_REGION                      = data.aws_region.current.region
      # Under the 30 s that API Gateway allows an integration (see the timeouts above).
      INGEST_TIMEOUT_S = "25"
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.api.name
  }

  lifecycle {
    ignore_changes = [image_uri]

    precondition {
      condition     = var.api_image_tag != ""
      error_message = "Set api_image_tag to a tag already pushed to the ECR repository (see the README, first deployment)."
    }
  }

  depends_on = [aws_iam_role_policy.api_execution]
}
