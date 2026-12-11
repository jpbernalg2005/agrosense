output "table_names" {
  description = "Mapa catalogo/lecturas/alertas -> nombre de tabla"
  value       = { for k, t in aws_dynamodb_table.this : k => t.name }
}

output "table_arns" {
  value = { for k, t in aws_dynamodb_table.this : k => t.arn }
}
