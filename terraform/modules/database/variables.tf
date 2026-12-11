variable "prefix" {
  type = string
}

variable "deletion_protection" {
  description = "Protege las tablas de un destroy accidental (true en AWS)"
  type        = bool
  default     = false
}

variable "demo_predios" {
  description = "Predios de demostración que se cargan en el catálogo (vacío = ninguno)"
  type        = list(string)
  default     = []
}

variable "demo_gateway_token" {
  description = "Token de los gateways de demo; en DynamoDB solo se guarda su SHA-256"
  type        = string
  default     = ""
  sensitive   = true
}

variable "zonas_por_predio" {
  type    = number
  default = 10
}

variable "sensores_por_zona" {
  type    = number
  default = 2
}

variable "tags" {
  type    = map(string)
  default = {}
}
