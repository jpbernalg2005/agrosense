variable "prefix" {
  type = string
}

variable "region" {
  type = string
}

variable "account_id" {
  type = string
}

variable "trusted_principal_arn" {
  description = "Quién puede asumir los roles de usuario (por defecto, la propia cuenta: app o IdP)"
  type        = string
  default     = ""
}

variable "curated_bucket_arn" {
  type = string
}

variable "raw_bucket_arn" {
  type = string
}

variable "table_arns" {
  type = map(string)
}

variable "glue_database" {
  type = string
}

variable "workgroup_arns" {
  type = map(string)
}

variable "tags" {
  type    = map(string)
  default = {}
}
