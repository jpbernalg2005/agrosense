output "alarm_topic_arn" {
  value = aws_sns_topic.alarmas.arn
}

output "alarm_names" {
  value = [
    aws_cloudwatch_metric_alarm.dlq.alarm_name,
    aws_cloudwatch_metric_alarm.cola_atrasada.alarm_name,
    aws_cloudwatch_metric_alarm.errores_processor.alarm_name,
  ]
}
