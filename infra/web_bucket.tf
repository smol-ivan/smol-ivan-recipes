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
