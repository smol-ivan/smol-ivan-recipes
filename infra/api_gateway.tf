# Every route is explicit: no $default route and no proxy catch-all. The public reads have no
# authorizer (the API itself checks an optional token there to show drafts); everything else
# needs a Cognito access token, checked here by the JWT authorizer and again by the API.
locals {
  # Route key => protected by the JWT authorizer.
  api_routes = {
    "GET /health"                          = false
    "GET /recipes"                         = false
    "GET /recipes/{slug}"                  = false
    "POST /recipes"                        = true
    "PATCH /recipes/{slug}"                = true
    "DELETE /recipes/{slug}"               = true
    "POST /recipes/nutrition-preview"      = true
    "GET /ingredients"                     = true
    "POST /ingredients"                    = true
    "PATCH /ingredients/{ingredient_id}"   = true
    "DELETE /ingredients/{ingredient_id}"  = true
    "POST /ingest"                         = true
    "GET /ingest/attempts"                 = true
    "GET /ingest/attempts/{attempt_id}"    = true
    "GET /nutrition-sources/usda/search"   = true
    "GET /nutrition-sources/usda/{fdc_id}" = true
    "POST /admin/publish"                  = true
    "GET /admin/publish/status"            = true
  }
}

resource "aws_apigatewayv2_api" "api" {
  name          = local.api_function_name
  protocol_type = "HTTP"
  description   = "API of smol-ivan-recipes: public reads, writes behind Cognito"
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = local.integration_timeout_ms
}

# Checks the signature, expiry, issuer and audience of the Cognito token. An access token has no
# aud claim: API Gateway then compares the audience with its client_id claim. It does not check
# token_use, so an ID token would pass here; the API rejects it (app/auth.py).
resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.api.id
  name             = "cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = local.cognito_issuer
    audience = [aws_cognito_user_pool_client.web.id]
  }
}

resource "aws_apigatewayv2_route" "api" {
  for_each = local.api_routes

  api_id             = aws_apigatewayv2_api.api.id
  route_key          = each.key
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = each.value ? "JWT" : "NONE"
  authorizer_id      = each.value ? aws_apigatewayv2_authorizer.cognito.id : null
}

resource "aws_cloudwatch_log_group" "api_access" {
  name              = "/aws/apigateway/${local.api_function_name}"
  retention_in_days = local.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true

  # Every request wakes up Neon, so cap the traffic (see the risks in docs/PLAN.md).
  default_route_settings {
    throttling_rate_limit  = var.api_throttling_rate_limit
    throttling_burst_limit = var.api_throttling_burst_limit
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api_access.arn
    format = jsonencode({
      requestId          = "$context.requestId"
      requestTime        = "$context.requestTime"
      httpMethod         = "$context.httpMethod"
      routeKey           = "$context.routeKey"
      path               = "$context.path"
      status             = "$context.status"
      responseLength     = "$context.responseLength"
      latencyMs          = "$context.responseLatency"
      integrationLatency = "$context.integrationLatency"
      integrationError   = "$context.integrationErrorMessage"
      sourceIp           = "$context.identity.sourceIp"
      userAgent          = "$context.identity.userAgent"
    })
  }
}

# One permission per route, so API Gateway can invoke the function for these routes only.
resource "aws_lambda_permission" "api_gateway" {
  for_each = local.api_routes

  statement_id  = "AllowApiGateway${replace(title(replace(each.key, "/[^a-zA-Z0-9]+/", " ")), " ", "")}"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/${replace(replace(each.key, " ", ""), "/\\{[^}]+\\}/", "*")}"
}
