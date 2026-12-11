# Observabilidad: alarmas que avisan antes de que el campo note el problema.

resource "aws_sns_topic" "alarmas" {
  name = "${var.prefix}-alarmas"
  tags = var.tags
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alarm_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alarmas.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

# 1. Algún lote agotó sus 3 intentos.
resource "aws_cloudwatch_metric_alarm" "dlq" {
  alarm_name          = "${var.prefix}-dlq-con-mensajes"
  alarm_description   = "Hay lotes en la DLQ: revisar logs y hacer redrive al corregir"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = var.dlq_name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarmas.arn]
  tags                = var.tags
}

# 2. Latencia: un lote lleva más de 5 min esperando (alerta de helada atrasada).
resource "aws_cloudwatch_metric_alarm" "cola_atrasada" {
  alarm_name          = "${var.prefix}-lotes-atrasados"
  alarm_description   = "El lote más antiguo de la cola supera ${var.max_message_age_s} s"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  dimensions          = { QueueName = var.ingest_queue_name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 2
  threshold           = var.max_message_age_s
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarmas.arn]
  tags                = var.tags
}

# 3. Errores de la Lambda processor.
resource "aws_cloudwatch_metric_alarm" "errores_processor" {
  alarm_name          = "${var.prefix}-processor-errores"
  alarm_description   = "La Lambda processor registró errores en 5 minutos"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = var.processor_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarmas.arn]
  tags                = var.tags
}

# 4. Presupuesto mensual (solo AWS real).
resource "aws_budgets_budget" "mensual" {
  count        = var.enable_budget ? 1 : 0
  name         = "${var.prefix}-mensual"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = var.alarm_email == "" ? [] : [80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = notification.value == 80 ? "FORECASTED" : "ACTUAL"
      subscriber_email_addresses = [var.alarm_email]
    }
  }
}
