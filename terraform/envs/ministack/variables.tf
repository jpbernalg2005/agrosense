variable "region" {
  type    = string
  default = "us-east-1"
}

variable "endpoint" {
  description = "URL de MiniStack: http://localhost:4566 o, en modo Zero Trust, https://localhost:4566"
  type        = string
  default     = "http://localhost:4566"
}

variable "lambda_ca_bundle" {
  description = "Solo modo Zero Trust: ruta del certificado de MiniStack para que las Lambdas confíen en HTTPS"
  type        = string
  default     = ""
}

variable "demo_gateway_token" {
  description = "Token de los gateways de demo (export TF_VAR_demo_gateway_token=...)"
  type        = string
  default     = "token-demo"
  sensitive   = true
}
