# Capa 3: cómputo. Dos Lambdas con roles separados (menor privilegio):
#   presign   : valida el token del gateway y entrega una URL prefirmada (5 min)
#   processor : consume la cola, valida el CSV, evalúa umbrales por zona y persiste

locals {
  funciones = {
    processor = "${var.prefix}-processor"
    presign   = "${var.prefix}-presign"
  }
  plantilla = {
    region             = var.region
    account_id         = var.account_id
    raw_bucket_arn     = var.raw_bucket_arn
    curated_bucket_arn = var.curated_bucket_arn
    ingest_queue_arn   = var.ingest_queue_arn
    catalogo_arn       = var.table_arns["catalogo"]
    lecturas_arn       = var.table_arns["lecturas"]
    alertas_arn        = var.table_arns["alertas"]
    processor_name     = local.funciones.processor
    presign_name       = local.funciones.presign
  }
}

# ---------------------------------------------------------------- empaquetado
data "archive_file" "zip" {
  for_each    = local.funciones
  type        = "zip"
  source_file = "${var.lambda_src_dir}/${each.key}/handler.py"
  output_path = "${path.root}/.build/${each.key}.zip"
}

# ---------------------------------------------------------------- IAM
resource "aws_iam_role" "this" {
  for_each = local.funciones
  name     = "${each.value}-role"
  assume_role_policy = templatefile("${path.module}/policies/lambda-trust-policy.json.tftpl", {
    account_id = var.account_id
  })
  tags = var.tags
}

resource "aws_iam_role_policy" "this" {
  for_each = local.funciones
  name     = each.value
  role     = aws_iam_role.this[each.key].id
  policy   = templatefile("${path.module}/policies/${each.key}-policy.json.tftpl", local.plantilla)
}

resource "aws_cloudwatch_log_group" "this" {
  for_each          = local.funciones
  name              = "/aws/lambda/${each.value}"
  retention_in_days = var.log_retention_days
  tags              = var.tags
}

# ---------------------------------------------------------------- processor
resource "aws_lambda_function" "processor" {
  function_name                  = local.funciones.processor
  description                    = "AgroSense C3: valida lotes, evalúa zonas y persiste"
  role                           = aws_iam_role.this["processor"].arn
  runtime                        = "python3.12"
  architectures                  = ["arm64"]
  handler                        = "handler.lambda_handler"
  filename                       = data.archive_file.zip["processor"].output_path
  source_code_hash               = data.archive_file.zip["processor"].output_base64sha256
  memory_size                    = var.processor_memory_mb
  timeout                        = var.processor_timeout_s
  reserved_concurrent_executions = var.processor_reserved_concurrency

  environment {
    variables = merge({
      CURATED_BUCKET = var.curated_bucket_id
      TABLA_LECTURAS = var.table_names["lecturas"]
      TABLA_ALERTAS  = var.table_names["alertas"]
      TABLA_CATALOGO = var.table_names["catalogo"]
      TTL_DIAS       = tostring(var.lecturas_ttl_days)
    }, var.extra_env)
  }

  tags       = merge(var.tags, { Capa = "C3-computo" })
  depends_on = [aws_iam_role_policy.this, aws_cloudwatch_log_group.this]
}

resource "aws_lambda_event_source_mapping" "sqs" {
  event_source_arn                   = var.ingest_queue_arn
  function_name                      = aws_lambda_function.processor.arn
  batch_size                         = var.batch_size
  maximum_batching_window_in_seconds = var.batching_window_s
  function_response_types            = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = var.max_concurrency
  }

  lifecycle {
    precondition {
      condition     = var.ingest_queue_visibility_timeout >= 6 * var.processor_timeout_s
      error_message = "La visibilidad de la cola debe ser al menos 6 veces el timeout de la Lambda (recomendación de AWS)."
    }
  }
}

# ---------------------------------------------------------------- presign
resource "aws_lambda_function" "presign" {
  function_name    = local.funciones.presign
  description      = "AgroSense entrada: token del gateway -> URL prefirmada"
  role             = aws_iam_role.this["presign"].arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.zip["presign"].output_path
  source_code_hash = data.archive_file.zip["presign"].output_base64sha256
  memory_size      = 128
  timeout          = 5

  environment {
    variables = merge({
      RAW_BUCKET     = var.raw_bucket_id
      TABLA_CATALOGO = var.table_names["catalogo"]
      URL_EXPIRA_S   = tostring(var.presign_url_ttl_s)
    }, var.extra_env)
  }

  tags       = merge(var.tags, { Capa = "entrada" })
  depends_on = [aws_iam_role_policy.this, aws_cloudwatch_log_group.this]
}
