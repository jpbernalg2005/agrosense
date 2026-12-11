# Capa 4: estado. Un solo servicio (DynamoDB) con tres tablas.
#   catalogo  : zonas, sensores, umbrales y hash del token de cada gateway
#   lecturas  : última lectura de cada sensor (TTL 30 días)
#   alertas   : alertas por zona
# Todas con PK predio_id: habilita el acceso por fila (dynamodb:LeadingKeys).

locals {
  tablas = {
    catalogo = "zona_id"
    lecturas = "zona_ts_sensor"
    alertas  = "zona_ts_tipo"
  }
}

resource "aws_dynamodb_table" "this" {
  for_each                    = local.tablas
  name                        = "${var.prefix}-${each.key}"
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "predio_id"
  range_key                   = each.value
  deletion_protection_enabled = var.deletion_protection

  attribute {
    name = "predio_id"
    type = "S"
  }

  attribute {
    name = each.value
    type = "S"
  }

  dynamic "ttl" {
    for_each = each.key == "lecturas" ? [1] : []
    content {
      attribute_name = "ttl"
      enabled        = true
    }
  }

  tags = merge(var.tags, { Capa = "C4-estado" })
}

# ---- Catálogo de demostración: 1 gateway + N zonas por predio -------------
locals {
  zonas_demo = merge([
    for predio in var.demo_predios : {
      for z in range(var.zonas_por_predio) :
      "${predio}/Z-${format("%02d", z + 1)}" => {
        predio   = predio
        zona     = "Z-${format("%02d", z + 1)}"
        sensores = [for s in range(var.sensores_por_zona) : "S-${format("%03d", z * var.sensores_por_zona + s + 1)}"]
      }
    }
  ]...)
}

resource "aws_dynamodb_table_item" "gateway" {
  for_each   = toset(var.demo_predios)
  table_name = aws_dynamodb_table.this["catalogo"].name
  hash_key   = "predio_id"
  range_key  = "zona_id"
  item = jsonencode({
    predio_id    = { S = each.value }
    zona_id      = { S = "_gateway" }
    token_sha256 = { S = sha256(var.demo_gateway_token) }
  })
}

resource "aws_dynamodb_table_item" "zona" {
  for_each   = local.zonas_demo
  table_name = aws_dynamodb_table.this["catalogo"].name
  hash_key   = "predio_id"
  range_key  = "zona_id"
  item = jsonencode({
    predio_id     = { S = each.value.predio }
    zona_id       = { S = each.value.zona }
    cultivo       = { S = "uva de mesa" }
    superficie_ha = { N = "2" }
    sensores      = { L = [for s in each.value.sensores : { S = s }] }
    umbrales = { M = {
      helada_c        = { N = "2" }
      calor_c         = { N = "35" }
      humedad_min_pct = { N = "20" }
      ph_min          = { N = "5.5" }
      ph_max          = { N = "7.5" }
    } }
  })
}
