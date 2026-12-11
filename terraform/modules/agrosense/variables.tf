variable "prefix" {
  type    = string
  default = "agrosense"
}

variable "entorno" {
  description = "ministack o aws"
  type        = string
  validation {
    condition     = contains(["ministack", "aws"], var.entorno)
    error_message = "entorno debe ser ministack o aws."
  }
}

variable "region" {
  type = string
}

variable "lambda_src_dir" {
  type = string
}

variable "extra_env" {
  type    = map(string)
  default = {}
}

variable "force_destroy" {
  type    = bool
  default = false
}

variable "deletion_protection" {
  type    = bool
  default = false
}

variable "processor_timeout_s" {
  type    = number
  default = 10
}

variable "queue_visibility_timeout_s" {
  type    = number
  default = 60
}

variable "processor_reserved_concurrency" {
  type    = number
  default = 10
}

variable "demo_predios" {
  type    = list(string)
  default = []
}

variable "demo_gateway_token" {
  type      = string
  default   = ""
  sensitive = true
}

variable "alarm_email" {
  type    = string
  default = ""
}

variable "enable_budget" {
  type    = bool
  default = false
}

variable "monthly_budget_usd" {
  type    = number
  default = 10
}
