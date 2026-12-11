# Provider apuntando a MiniStack (emulador local de AWS).
#   Modo simple      : http://localhost:4566                       (IAM no se evalúa)
#   Modo Zero Trust  : AUTH=true USE_SSL=1 -> https://localhost:4566 (IAM SÍ se evalúa)
provider "aws" {
  region     = var.region
  access_key = "test"
  secret_key = "test"

  skip_credentials_validation = true
  skip_metadata_api_check     = true
  # false: el provider pide el ID de cuenta a STS (MiniStack responde 000000000000).
  # Con true, los ARN de Glue y Athena quedan sin cuenta y falla la lectura de tags.
  skip_requesting_account_id = false
  s3_use_path_style          = true
  insecure                   = startswith(var.endpoint, "https://") # certificado autofirmado de MiniStack

  endpoints {
    apigatewayv2 = var.endpoint
    athena       = var.endpoint
    cloudwatch   = var.endpoint
    dynamodb     = var.endpoint
    glue         = var.endpoint
    iam          = var.endpoint
    lambda       = var.endpoint
    logs         = var.endpoint
    s3           = var.endpoint
    sns          = var.endpoint
    sqs          = var.endpoint
    sts          = var.endpoint
  }
}
