# Capa 1 (ingesta: S3 raw) y capa 5 (historial: S3 curated).
# Ambos buckets: privados, cifrados (SSE-S3) y con política "solo TLS".

locals {
  buckets = {
    raw     = "${var.prefix}-raw-${var.account_id}"
    curated = "${var.prefix}-curated-${var.account_id}"
  }
}

resource "aws_s3_bucket" "this" {
  for_each      = local.buckets
  bucket        = each.value
  force_destroy = var.force_destroy
  tags          = merge(var.tags, { Capa = each.key == "raw" ? "C1-ingesta" : "C5-historial" })
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each                = aws_s3_bucket.this
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# raw: el CSV original se borra a los 400 días.
# Sin transición a Glacier: los lotes pesan ~3,2 KB y S3 no transiciona
# objetos < 128 KB por defecto (además Glacier IR factura un mínimo de 128 KB).
resource "aws_s3_bucket_lifecycle_configuration" "raw" {
  bucket = aws_s3_bucket.this["raw"].id

  rule {
    id     = "expirar-lotes-crudos"
    status = "Enabled"
    filter {
      prefix = "raw/"
    }
    expiration {
      days = var.raw_expiration_days
    }
  }

  rule {
    id     = "abortar-subidas-incompletas"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

# curated: el historial es permanente; solo se limpian los resultados de Athena.
resource "aws_s3_bucket_lifecycle_configuration" "curated" {
  bucket = aws_s3_bucket.this["curated"].id

  rule {
    id     = "borrar-resultados-athena"
    status = "Enabled"
    filter {
      prefix = "athena-results/"
    }
    expiration {
      days = var.athena_results_days
    }
  }
}

resource "aws_s3_bucket_policy" "raw" {
  bucket = aws_s3_bucket.this["raw"].id
  policy = templatefile("${path.module}/policies/raw-bucket-policy.json.tftpl", {
    bucket_arn = aws_s3_bucket.this["raw"].arn
  })
  depends_on = [aws_s3_bucket_public_access_block.this]
}

resource "aws_s3_bucket_policy" "curated" {
  bucket = aws_s3_bucket.this["curated"].id
  policy = templatefile("${path.module}/policies/curated-bucket-policy.json.tftpl", {
    bucket_arn = aws_s3_bucket.this["curated"].arn
  })
  depends_on = [aws_s3_bucket_public_access_block.this]
}
