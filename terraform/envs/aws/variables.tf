variable "region" {
  type    = string
  default = "us-east-1"
}

variable "aws_profile" {
  description = "Perfil de ~/.aws/config (null = variables de entorno)"
  type        = string
  default     = null
}

variable "demo_gateway_token" {
  description = "Token del gateway de demo: pasarlo con TF_VAR_demo_gateway_token, nunca en el repo"
  type        = string
  sensitive   = true
}

variable "alarm_email" {
  description = "Correo para alarmas y presupuesto (confirmar la suscripción que llega por email)"
  type        = string
  default     = ""
}

variable "processor_reserved_concurrency" {
  description = "10 en cuentas con cuota normal; -1 en cuentas nuevas con cuota de 10 (el ESM igual limita a 10)"
  type        = number
  default     = -1
}

variable "permitir_destroy" {
  description = "true solo para desmontar: quita la protección de las tablas y permite borrar buckets con datos"
  type        = bool
  default     = false
}
