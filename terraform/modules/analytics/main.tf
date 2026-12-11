# Capa 5: historial consultable. Glue Data Catalog + Athena sobre S3 curated.
# Partition projection: Athena calcula las particiones (fecha, predio) sin crawlers.

locals {
  db = replace(var.prefix, "-", "_")
  columnas = {
    sensor_id            = "string"
    zona_id              = "string"
    timestamp            = "string"
    humedad_suelo_pct    = "double"
    humedad_relativa_pct = "double"
    temperatura_c        = "double"
    ph_suelo             = "double"
  }
  orden_columnas = ["sensor_id", "zona_id", "timestamp", "humedad_suelo_pct",
  "humedad_relativa_pct", "temperatura_c", "ph_suelo"]
  proyeccion = {
    "projection.enabled"             = "true"
    "projection.fecha.type"          = "date"
    "projection.fecha.format"        = "yyyy-MM-dd"
    "projection.fecha.range"         = "${var.projection_start_date},NOW"
    "projection.fecha.interval"      = "1"
    "projection.fecha.interval.unit" = "DAYS"
    "projection.predio.type"         = "injected"
  }
  workgroups = ["agronomos", "analistas"]
}

resource "aws_glue_catalog_database" "this" {
  name        = local.db
  description = "AgroSense: historial de lecturas (S3 curated)"
}

# Tabla actual: JSONL comprimido con gzip, un archivo por lote.
resource "aws_glue_catalog_table" "lecturas" {
  name          = "lecturas_curated"
  database_name = aws_glue_catalog_database.this.name
  table_type    = "EXTERNAL_TABLE"
  parameters = merge(local.proyeccion, {
    classification  = "json"
    compressionType = "gzip"
  })

  partition_keys {
    name = "fecha"
    type = "string"
  }

  partition_keys {
    name = "predio"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${var.curated_bucket_id}/curated/lecturas/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
    }

    dynamic "columns" {
      for_each = local.orden_columnas
      content {
        name = columns.value
        type = local.columnas[columns.value]
      }
    }
  }
}

# Evolución (feedback Hito 2): compactar cada día a Parquet columnar.
# Menos archivos y Athena lee solo las columnas pedidas -> consultas más baratas.
resource "aws_glue_catalog_table" "lecturas_parquet" {
  name          = "lecturas_parquet"
  database_name = aws_glue_catalog_database.this.name
  table_type    = "EXTERNAL_TABLE"
  parameters = merge(local.proyeccion, {
    classification        = "parquet"
    "parquet.compression" = "SNAPPY"
  })

  partition_keys {
    name = "fecha"
    type = "string"
  }

  partition_keys {
    name = "predio"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${var.curated_bucket_id}/curated/parquet/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
    }

    dynamic "columns" {
      for_each = local.orden_columnas
      content {
        name = columns.value
        type = local.columnas[columns.value]
      }
    }
  }
}

resource "aws_athena_workgroup" "this" {
  for_each      = toset(local.workgroups)
  name          = "${var.prefix}-${each.value}"
  force_destroy = var.force_destroy

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = var.bytes_scanned_cutoff

    result_configuration {
      output_location = "s3://${var.curated_bucket_id}/athena-results/${each.value}/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }

  tags = var.tags
}

# ---- Consultas guardadas (aparecen en la consola de Athena) ----------------
resource "aws_athena_named_query" "resumen_zona" {
  name        = "01-resumen-diario-por-zona"
  workgroup   = aws_athena_workgroup.this["agronomos"].name
  database    = aws_glue_catalog_database.this.name
  description = "Temperatura mínima y humedad promedio por zona de un predio"
  query       = <<-SQL
    SELECT fecha, zona_id,
           ROUND(MIN(temperatura_c), 1)     AS temp_min,
           ROUND(AVG(humedad_suelo_pct), 1) AS humedad_prom,
           COUNT(*)                          AS lecturas
    FROM ${local.db}.lecturas_curated
    WHERE predio = 'PR-001' AND fecha >= date_format(current_date - interval '7' day, '%Y-%m-%d')
    GROUP BY fecha, zona_id
    ORDER BY fecha, temp_min;
  SQL
}

resource "aws_athena_named_query" "riesgo_helada" {
  name        = "02-lecturas-bajo-2c-por-zona"
  workgroup   = aws_athena_workgroup.this["agronomos"].name
  database    = aws_glue_catalog_database.this.name
  description = "Lecturas en riesgo de helada por zona"
  query       = <<-SQL
    SELECT zona_id, COUNT(*) AS lecturas_bajo_2c
    FROM ${local.db}.lecturas_curated
    WHERE predio = 'PR-001' AND fecha >= '2026-06-01' AND temperatura_c <= 2
    GROUP BY zona_id
    ORDER BY lecturas_bajo_2c DESC;
  SQL
}

resource "aws_athena_named_query" "compactar_parquet" {
  name        = "03-compactar-dia-a-parquet"
  workgroup   = aws_athena_workgroup.this["analistas"].name
  database    = aws_glue_catalog_database.this.name
  description = "Evolución: convierte un día de JSONL.gz a Parquet (cambiar la fecha)"
  query       = <<-SQL
    UNLOAD (
      SELECT sensor_id, zona_id, timestamp, humedad_suelo_pct,
             humedad_relativa_pct, temperatura_c, ph_suelo, predio
      FROM ${local.db}.lecturas_curated
      WHERE fecha = '2026-12-10' AND predio IN ('PR-001', 'PR-002')
    )
    TO 's3://${var.curated_bucket_id}/curated/parquet/fecha=2026-12-10/'
    WITH (format = 'PARQUET', compression = 'SNAPPY', partitioned_by = ARRAY['predio']);
  SQL
}
