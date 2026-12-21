# Role assumed by GitHub Actions through OIDC (the provider lives in smol-ivan-infra).
# It only trusts this repository on the main branch. It can read the database URL (migrations),
# deploy the API (push images to ECR, update the code of the API function) and deploy the web
# (sync the site bucket, invalidate the distribution). Later chunks add the permissions they need.
data "aws_iam_policy_document" "github_actions_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [data.aws_ssm_parameter.github_oidc_provider_arn.value]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${var.github_oidc_subject_prefix}:ref:refs/heads/main"]
    }
  }
}

resource "aws_iam_role" "github_actions" {
  name               = "smol-ivan-recipes-${var.environment}-github-actions"
  description        = "GitHub Actions (${var.github_repository}, main) for smol-ivan-recipes"
  assume_role_policy = data.aws_iam_policy_document.github_actions_trust.json
}

# The AWS-managed key that encrypts SecureString parameters.
data "aws_kms_alias" "ssm" {
  name = "alias/aws/ssm"
}

data "aws_iam_policy_document" "read_database_url" {
  statement {
    sid       = "ReadDatabaseUrl"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.database_url.arn]
  }

  statement {
    sid       = "DecryptThroughSsm"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_alias.ssm.target_key_arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.us-west-2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "read_database_url" {
  name   = "read-database-url"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.read_database_url.json
}

# Deploy the API: push to the one ECR repository and update the code of the one function.
# The function ARN is built by name (local.api_function_arn) so this policy can be applied before
# the function exists.
data "aws_iam_policy_document" "deploy_api" {
  # Not resource-scoped: GetAuthorizationToken has no resource-level permissions.
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid = "PushApiImage"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage",
      "ecr:BatchGetImage",
      "ecr:DescribeImages",
    ]
    resources = [aws_ecr_repository.api.arn]
  }

  statement {
    sid = "UpdateApiFunction"
    actions = [
      "lambda:UpdateFunctionCode",
      "lambda:GetFunction",
      "lambda:GetFunctionConfiguration",
    ]
    resources = [local.api_function_arn]
  }
}

resource "aws_iam_role_policy" "deploy_api" {
  name   = "deploy-api"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.deploy_api.json
}

# Deploy the web: sync the build to the site bucket and invalidate the distribution.
data "aws_iam_policy_document" "deploy_web" {
  statement {
    sid       = "ListSiteBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.web.arn]
  }

  statement {
    sid       = "SyncSiteObjects"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.web.arn}/*"]
  }

  statement {
    sid       = "InvalidateSite"
    actions   = ["cloudfront:CreateInvalidation"]
    resources = [aws_cloudfront_distribution.web.arn]
  }
}

resource "aws_iam_role_policy" "deploy_web" {
  name   = "deploy-web"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.deploy_web.json
}
