# AgroSense: compone los módulos de las 5 capas. Los entornos (envs/ministack y
# envs/aws) solo cambian el provider y unas pocas variables: el código es el mismo.

data "aws_caller_identity" "actual" {}

locals {
  account_id = data.aws_caller_identity.actual.account_id
  tags = {
    Proyecto = "AgroSense"
    Curso    = "TICS400"
    Entorno  = var.entorno
    IaC      = "terraform"
  }
}

module "storage" {
  source        = "../storage"
  prefix        = var.prefix
  account_id    = local.account_id
  force_destroy = var.force_destroy
  tags          = local.tags
}

module "queue" {
  source                     = "../queue"
  prefix                     = var.prefix
  account_id                 = local.account_id
  raw_bucket_id              = module.storage.raw_bucket_id
  raw_bucket_arn             = module.storage.raw_bucket_arn
  visibility_timeout_seconds = var.queue_visibility_timeout_s
  tags                       = local.tags
}

module "database" {
  source              = "../database"
  prefix              = var.prefix
  deletion_protection = var.deletion_protection
  demo_predios        = var.demo_predios
  demo_gateway_token  = var.demo_gateway_token
  tags                = local.tags
}

module "compute" {
  source                          = "../compute"
  prefix                          = var.prefix
  region                          = var.region
  account_id                      = local.account_id
  lambda_src_dir                  = var.lambda_src_dir
  raw_bucket_id                   = module.storage.raw_bucket_id
  raw_bucket_arn                  = module.storage.raw_bucket_arn
  curated_bucket_id               = module.storage.curated_bucket_id
  curated_bucket_arn              = module.storage.curated_bucket_arn
  table_names                     = module.database.table_names
  table_arns                      = module.database.table_arns
  ingest_queue_arn                = module.queue.ingest_queue_arn
  ingest_queue_visibility_timeout = module.queue.visibility_timeout_seconds
  processor_timeout_s             = var.processor_timeout_s
  processor_reserved_concurrency  = var.processor_reserved_concurrency
  extra_env                       = var.extra_env
  tags                            = local.tags
}

module "api" {
  source                = "../api"
  prefix                = var.prefix
  presign_function_name = module.compute.presign_name
  presign_invoke_arn    = module.compute.presign_invoke_arn
  tags                  = local.tags
}

module "analytics" {
  source            = "../analytics"
  prefix            = var.prefix
  curated_bucket_id = module.storage.curated_bucket_id
  force_destroy     = var.force_destroy
  tags              = local.tags
}

module "monitoring" {
  source             = "../monitoring"
  prefix             = var.prefix
  dlq_name           = module.queue.dlq_name
  ingest_queue_name  = module.queue.ingest_queue_name
  processor_name     = module.compute.processor_name
  alarm_email        = var.alarm_email
  enable_budget      = var.enable_budget
  monthly_budget_usd = var.monthly_budget_usd
  tags               = local.tags
}

module "access" {
  source             = "../access"
  prefix             = var.prefix
  region             = var.region
  account_id         = local.account_id
  curated_bucket_arn = module.storage.curated_bucket_arn
  raw_bucket_arn     = module.storage.raw_bucket_arn
  table_arns         = module.database.table_arns
  glue_database      = module.analytics.database
  workgroup_arns     = module.analytics.workgroup_arns
  tags               = local.tags
}
