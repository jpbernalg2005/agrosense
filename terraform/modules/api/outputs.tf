output "api_id" {
  value = aws_apigatewayv2_api.this.id
}

output "api_endpoint" {
  value = aws_apigatewayv2_api.this.api_endpoint
}

output "lotes_url" {
  description = "URL que usa el gateway para pedir su URL prefirmada"
  value       = "${aws_apigatewayv2_api.this.api_endpoint}/v1/lotes"
}
