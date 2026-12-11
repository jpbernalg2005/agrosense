# Capa 2: desacople. S3 raw -> SQS (evento) y cola de mensajes fallidos (DLQ).

resource "aws_sqs_queue" "dlq" {
  name                      = "${var.prefix}-ingest-dlq"
  message_retention_seconds = var.dlq_retention_seconds
  sqs_managed_sse_enabled   = true
  tags                      = merge(var.tags, { Capa = "C2-desacople" })
}

resource "aws_sqs_queue" "ingest" {
  name                       = "${var.prefix}-ingest"
  visibility_timeout_seconds = var.visibility_timeout_seconds
  receive_wait_time_seconds  = 20     # long polling: menos llamadas vacías
  message_retention_seconds  = 345600 # 4 días
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
  tags = merge(var.tags, { Capa = "C2-desacople" })
}

# Política de recurso: solo el bucket raw de esta cuenta puede publicar.
resource "aws_sqs_queue_policy" "ingest" {
  queue_url = aws_sqs_queue.ingest.id
  policy = templatefile("${path.module}/policies/ingest-queue-policy.json.tftpl", {
    queue_arn      = aws_sqs_queue.ingest.arn
    raw_bucket_arn = var.raw_bucket_arn
    account_id     = var.account_id
  })
}

resource "aws_s3_bucket_notification" "raw_a_sqs" {
  bucket = var.raw_bucket_id

  queue {
    queue_arn     = aws_sqs_queue.ingest.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "raw/"
    filter_suffix = ".csv"
  }

  depends_on = [aws_sqs_queue_policy.ingest]
}
