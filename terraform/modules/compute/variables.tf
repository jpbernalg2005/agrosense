variable "prefix" {
  type = string
}

variable "region" {
  type = string
}

variable "account_id" {
  type = string
}

variable "lambda_src_dir" {
  description = "Carpeta con lambda/processor y lambda/presign"
  type        = string
}

variable "raw_bucket_id" {
  type = string
}

variable "raw_bucket_arn" {
  type = string
}

variable "curated_bucket_id" {
  type = string
}

variable "curated_bucket_arn" {
  type = string
}

variable "table_names" {
  description = "Mapa catalogo/lecturas/alertas -> nombre"
  type        = map(string)
}

variable "table_arns" {
  type = map(string)
}

variable "ingest_queue_arn" {
  type = string
}

variable "ingest_queue_visibility_timeout" {
  description = "Se usa para comprobar la regla visibilidad >= 6 × timeout"
  type        = number
}

# ---- processor (capa 3) ----
variable "processor_memory_mb" {
  type    = number
  default = 256
}

variable "processor_timeout_s" {
  description = "Máximo medido: 1,7 s por invocación de 10 lotes. 10 s deja margen y acorta los reintentos"
  type        = number
  default     = 10
}

variable "processor_reserved_concurrency" {
  description = "Concurrencia reservada (-1 = sin reserva; en cuentas nuevas con cuota 10 usar -1)"
  type        = number
  default     = 10
}

variable "batch_size" {
  type    = number
  default = 10
}

variable "batching_window_s" {
  type    = number
  default = 5
}

variable "max_concurrency" {
  description = "Máximo de Lambdas simultáneas que lanza el event source mapping (mín. 2)"
  type        = number
  default     = 10
}

variable "lecturas_ttl_days" {
  type    = number
  default = 30
}

# ---- presign (entrada) ----
variable "presign_url_ttl_s" {
  description = "Vigencia de la URL prefirmada"
  type        = number
  default     = 300
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "extra_env" {
  description = "Variables extra (en MiniStack: AWS_ENDPOINT_URL)"
  type        = map(string)
  default     = {}
}

variable "tags" {
  type    = map(string)
  default = {}
}
