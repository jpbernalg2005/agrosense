module "agrosense" {
  source         = "../../modules/agrosense"
  entorno        = "ministack"
  region         = var.region
  lambda_src_dir = "${path.root}/../../../lambda"

  # Las Lambdas corren localmente y deben hablar con MiniStack, no con AWS.
  extra_env = merge(
    { AWS_ENDPOINT_URL = var.endpoint },
    var.lambda_ca_bundle == "" ? {} : { AWS_CA_BUNDLE = var.lambda_ca_bundle }
  )

  force_destroy       = true
  deletion_protection = false

  # Parámetros de la capa 3 (feedback Hito 2): timeout 10 s y visibilidad 60 s.
  processor_timeout_s        = 10
  queue_visibility_timeout_s = 60

  demo_predios       = ["PR-001", "PR-002"]
  demo_gateway_token = var.demo_gateway_token
}
