variable "prefix" {
  type = string
}

variable "account_id" {
  type = string
}

variable "raw_bucket_id" {
  description = "Bucket raw que publica eventos ObjectCreated en la cola"
  type        = string
}

variable "raw_bucket_arn" {
  type = string
}

variable "visibility_timeout_seconds" {
  description = "Tiempo oculto de un mensaje mientras se procesa (6 × timeout de la Lambda)"
  type        = number
  default     = 60
}

variable "max_receive_count" {
  description = "Intentos antes de mover el mensaje a la DLQ"
  type        = number
  default     = 3
}

variable "dlq_retention_seconds" {
  description = "Retención de la DLQ: tiempo para diagnosticar (no afecta la latencia)"
  type        = number
  default     = 1209600 # 14 días
}

variable "tags" {
  type    = map(string)
  default = {}
}
