# Roles de las personas (Zero Trust). Las credenciales son temporales (STS) y la
# sesión lleva la etiqueta predio_id: IAM filtra por fila con dynamodb:LeadingKeys.

locals {
  principal = var.trusted_principal_arn != "" ? var.trusted_principal_arn : "arn:aws:iam::${var.account_id}:root"
  roles = {
    agronomo  = { requiere_predio = true }
    encargado = { requiere_predio = true }
    analista  = { requiere_predio = false }
  }
  plantilla = {
    region             = var.region
    account_id         = var.account_id
    curated_bucket_arn = var.curated_bucket_arn
    raw_bucket_arn     = var.raw_bucket_arn
    catalogo_arn       = var.table_arns["catalogo"]
    lecturas_arn       = var.table_arns["lecturas"]
    alertas_arn        = var.table_arns["alertas"]
    glue_database      = var.glue_database
    wg_agronomos_arn   = var.workgroup_arns["agronomos"]
    wg_analistas_arn   = var.workgroup_arns["analistas"]
  }
}

resource "aws_iam_role" "this" {
  for_each             = local.roles
  name                 = "${var.prefix}-${each.key}"
  max_session_duration = 3600
  assume_role_policy = templatefile("${path.module}/policies/user-trust-policy.json.tftpl", {
    principal       = local.principal
    requiere_predio = each.value.requiere_predio
  })
  tags = merge(var.tags, { Tipo = "usuario" })
}

resource "aws_iam_role_policy" "this" {
  for_each = local.roles
  name     = "${var.prefix}-${each.key}"
  role     = aws_iam_role.this[each.key].id
  policy   = templatefile("${path.module}/policies/${each.key}-policy.json.tftpl", local.plantilla)
}
