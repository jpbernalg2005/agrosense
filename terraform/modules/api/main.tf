# Entrada pública única: API Gateway HTTP -> Lambda presign.
# Es el único endpoint expuesto a internet (además de S3 raw con URL firmada).

resource "aws_apigatewayv2_api" "this" {
  name          = "${var.prefix}-ingesta"
  protocol_type = "HTTP"
  description   = "AgroSense: los gateways piden aquí su URL prefirmada"
  tags          = var.tags
}

resource "aws_apigatewayv2_integration" "presign" {
  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_uri        = var.presign_invoke_arn
  integration_method     = "POST"
  payload_format_version = "2.0"
  timeout_milliseconds   = 5000
}

resource "aws_apigatewayv2_route" "lotes" {
  api_id    = aws_apigatewayv2_api.this.id
  route_key = "POST /v1/lotes"
  target    = "integrations/${aws_apigatewayv2_integration.presign.id}"
}

resource "aws_cloudwatch_log_group" "access" {
  name              = "/aws/apigateway/${var.prefix}-ingesta"
  retention_in_days = var.log_retention_days
  tags              = var.tags
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.this.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = var.throttling_rate_limit
    throttling_burst_limit = var.throttling_burst_limit
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.access.arn
    format = jsonencode({
      requestId = "$context.requestId"
      ip        = "$context.identity.sourceIp"
      ruta      = "$context.routeKey"
      estado    = "$context.status"
      latencia  = "$context.integrationLatency"
    })
  }

  tags = var.tags
}

# Solo esta API, solo esta ruta, puede invocar la Lambda presign.
resource "aws_lambda_permission" "apigw" {
  statement_id  = "PermitirAPIGatewayIngesta"
  action        = "lambda:InvokeFunction"
  function_name = var.presign_function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/*/*/v1/lotes"
}
