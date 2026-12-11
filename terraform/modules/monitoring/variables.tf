variable "prefix" {
  type = string
}

variable "dlq_name" {
  type = string
}

variable "ingest_queue_name" {
  type = string
}

variable "processor_name" {
  type = string
}

variable "max_message_age_s" {
  description = "Si un lote espera más que esto en la cola, la alerta de helada llega tarde"
  type        = number
  default     = 300
}

variable "alarm_email" {
  description = "Correo que recibe las alarmas (vacío = sin suscripción)"
  type        = string
  default     = ""
}

variable "enable_budget" {
  description = "Crea un AWS Budget mensual (solo en AWS real)"
  type        = bool
  default     = false
}

variable "monthly_budget_usd" {
  description = "Tope mensual: el pico de heladas estimado es US$7,14 para 25 predios"
  type        = number
  default     = 10
}

variable "tags" {
  type    = map(string)
  default = {}
}
