module "agrosense" {
  source         = "../../modules/agrosense"
  entorno        = "aws"
  region         = var.region
  lambda_src_dir = "${path.root}/../../../lambda"

  # Para desmontar: terraform apply -var permitir_destroy=true  y luego  terraform destroy
  force_destroy       = var.permitir_destroy
  deletion_protection = !var.permitir_destroy

  processor_timeout_s            = 10
  queue_visibility_timeout_s     = 60
  processor_reserved_concurrency = var.processor_reserved_concurrency

  demo_predios       = ["PR-001"]
  demo_gateway_token = var.demo_gateway_token

  alarm_email        = var.alarm_email
  enable_budget      = true
  monthly_budget_usd = 10
}
