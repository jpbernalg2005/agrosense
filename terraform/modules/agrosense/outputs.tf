output "account_id" {
  value = local.account_id
}

output "lotes_url" {
  description = "POST aquí con x-predio-id y x-device-token para obtener la URL prefirmada"
  value       = module.api.lotes_url
}

output "api_id" {
  value = module.api.api_id
}

output "raw_bucket" {
  value = module.storage.raw_bucket_id
}

output "curated_bucket" {
  value = module.storage.curated_bucket_id
}

output "ingest_queue_url" {
  value = module.queue.ingest_queue_url
}

output "dlq_url" {
  value = module.queue.dlq_url
}

output "tablas" {
  value = module.database.table_names
}

output "lambdas" {
  value = {
    processor = module.compute.processor_name
    presign   = module.compute.presign_name
  }
}

output "glue_database" {
  value = module.analytics.database
}

output "athena_workgroups" {
  value = module.analytics.workgroups
}

output "alarmas" {
  value = module.monitoring.alarm_names
}

output "roles_usuario" {
  value = module.access.role_arns
}
