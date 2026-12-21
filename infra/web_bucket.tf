# Static site built by Astro (apps/web). The bucket is private: only the CloudFront distribution
# reads it, through Origin Access Control (see cloudfront.tf). CI uploads the build with
# `aws s3 sync`, so there is no versioning: any version of the site can be rebuilt from git.
resource "aws_s3_bucket" "web" {
  # Bucket names are global: the account ID keeps this one unique.
  bucket = "smol-ivan-recipes-${var.environment}-web-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_public_access_block" "web" {
  bucket = aws_s3_bucket.web.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# No ACLs at all: the bucket policy is the only way in.
resource "aws_s3_bucket_ownership_controls" "web" {
  bucket = aws_s3_bucket.web.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# Only this distribution may read, and only over TLS. ListBucket turns a missing object into a 404
# instead of a 403, so CloudFront maps only 404 to the error page (cloudfront.tf). A listing
# itself cannot be requested: the rewrite function turns every URI ending in / into .../index.html
# and the cache policy forwards no query string to S3.
data "aws_iam_policy_document" "web_bucket" {
  statement {
    sid       = "CloudFrontReadObjects"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.web.arn}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.web.arn]
    }
  }

  statement {
    sid       = "CloudFrontListForTrue404"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.web.arn]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.web.arn]
    }
  }

  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.web.arn, "${aws_s3_bucket.web.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "web" {
  bucket = aws_s3_bucket.web.id
  policy = data.aws_iam_policy_document.web_bucket.json

  # S3 rejects concurrent configuration changes on one bucket: apply after the access block.
  depends_on = [aws_s3_bucket_public_access_block.web]
}

# SSE-S3: free and transparent to CloudFront. SSE-KMS would need the key policy to allow
# CloudFront and adds a request cost, for public content.
resource "aws_s3_bucket_server_side_encryption_configuration" "web" {
  bucket = aws_s3_bucket.web.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
