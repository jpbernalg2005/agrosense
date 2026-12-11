output "ingest_queue_arn" {
  value = aws_sqs_queue.ingest.arn
}

output "ingest_queue_url" {
  value = aws_sqs_queue.ingest.id
}

output "ingest_queue_name" {
  value = aws_sqs_queue.ingest.name
}

output "visibility_timeout_seconds" {
  value = aws_sqs_queue.ingest.visibility_timeout_seconds
}

output "dlq_arn" {
  value = aws_sqs_queue.dlq.arn
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.id
}

output "dlq_name" {
  value = aws_sqs_queue.dlq.name
}
