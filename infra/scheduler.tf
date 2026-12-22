# Daily maintenance (D99): EventBridge Scheduler invokes the API function with a JSON payload.
# Lambda Web Adapter forwards it as a POST to its pass-through path (/internal/events, set in
# the Dockerfile), which API Gateway does not route. Today the only task deletes the ingest
# attempts older than 30 days (D64).

locals {
  ingest_attempts_retention_days = 30
}

data "aws_iam_policy_document" "scheduler_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }

    # Only schedules of this account may use the role (confused deputy).
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${local.api_function_name}-scheduler"
  description        = "Lets EventBridge Scheduler invoke the recipes API Lambda"
  assume_role_policy = data.aws_iam_policy_document.scheduler_trust.json
}

data "aws_iam_policy_document" "scheduler_invoke" {
  statement {
    sid       = "InvokeApiFunction"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.api.arn]
  }
}

resource "aws_iam_role_policy" "scheduler_invoke" {
  name   = "invoke-api"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler_invoke.json
}

resource "aws_scheduler_schedule" "prune_ingest_attempts" {
  name        = "${local.api_function_name}-prune-ingest-attempts"
  description = "Deletes the ingest attempts older than ${local.ingest_attempts_retention_days} days"

  # Every day at 04:00 in Mexico City, when nobody is using the app.
  schedule_expression          = "cron(0 4 * * ? *)"
  schedule_expression_timezone = "America/Mexico_City"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.api.arn
    role_arn = aws_iam_role.scheduler.arn
    input = jsonencode({
      task = "prune-ingest-attempts"
      days = local.ingest_attempts_retention_days
    })

    # A failed invocation (for example while Neon wakes up) is retried, within an hour.
    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 3600
    }
  }
}
