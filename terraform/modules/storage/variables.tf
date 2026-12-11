variable "prefix" {
  description = "Prefijo de todos los recursos (ej. agrosense)"
  type        = string
}

variable "account_id" {
  description = "ID de la cuenta: hace únicos los nombres de bucket"
  type        = string
}

variable "raw_expiration_days" {
  description = "Días que se conserva el CSV original en raw/ (reproceso y auditoría)"
  type        = number
  default     = 400
}

variable "athena_results_days" {
  description = "Días que se conservan los resultados de consultas Athena"
  type        = number
  default     = 7
}

variable "force_destroy" {
  description = "Permite destruir buckets con objetos (true solo en MiniStack)"
  type        = bool
  default     = false
}

variable "tags" {
  type    = map(string)
  default = {}
}
