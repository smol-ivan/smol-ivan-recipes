# Role assumed by GitHub Actions through OIDC (the provider lives in smol-ivan-infra).
# It only trusts this repository on the main branch and, for now, can only read the database
# URL. Later chunks add the permissions they need.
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
