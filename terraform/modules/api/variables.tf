variable "prefix" {
  type = string
}

variable "presign_function_name" {
  type = string
}

variable "presign_invoke_arn" {
  type = string
}

variable "throttling_rate_limit" {
  description = "Solicitudes por segundo sostenidas (25 gateways envían cada 5 min en pico)"
  type        = number
  default     = 20
}

variable "throttling_burst_limit" {
  description = "Ráfaga permitida (reconexión simultánea de gateways)"
  type        = number
  default     = 50
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "tags" {
  type    = map(string)
  default = {}
}
