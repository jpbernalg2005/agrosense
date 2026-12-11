variable "prefix" {
  type = string
}

variable "curated_bucket_id" {
  type = string
}

variable "projection_start_date" {
  description = "Primera fecha que Athena considera al proyectar particiones"
  type        = string
  default     = "2026-01-01"
}

variable "bytes_scanned_cutoff" {
  description = "Tope de bytes por consulta (protege el costo de Athena)"
  type        = number
  default     = 104857600 # 100 MB
}

variable "force_destroy" {
  type    = bool
  default = false
}

variable "tags" {
  type    = map(string)
  default = {}
}
