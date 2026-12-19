data "aws_caller_identity" "actual" {}

locals {
  cuenta     = data.aws_caller_identity.actual.account_id
  tablas     = jsondecode(file("${path.module}/../tablas.json"))
  personales = ["dim_cliente", "dim_conductor"]
  # Qué valores de la etiqueta "sensibilidad" puede leer cada perfil.
  perfiles = {
    operaciones  = ["general"]
    cumplimiento = ["general", "personal"]
  }
}

resource "aws_kms_key" "datos" {
  description             = "FríoDemo: cifrado del lakehouse"
  enable_key_rotation     = true
  deletion_window_in_days = 7

  tags = { Component = "lakehouse", DataClassification = "confidential-pii" }
}

resource "aws_kms_alias" "datos" {
  name          = "alias/${local.prefijo}-data-kms"
  target_key_id = aws_kms_key.datos.key_id
}

resource "aws_s3_bucket" "datos" {
  bucket        = "${local.prefijo}-data-${local.cuenta}-${var.region}"
  force_destroy = true

  tags = { Component = "lakehouse", DataClassification = "confidential-pii" }
}

resource "aws_s3_bucket_public_access_block" "datos" {
  bucket                  = aws_s3_bucket.datos.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "datos" {
  bucket = aws_s3_bucket.datos.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "datos" {
  bucket = aws_s3_bucket.datos.id
  rule {
    bucket_key_enabled = true
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.datos.arn
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "datos" {
  bucket = aws_s3_bucket.datos.id
  rule {
    id     = "resultados-de-athena"
    status = "Enabled"
    filter { prefix = "athena-results/" }
    expiration { days = 1 }
    noncurrent_version_expiration { noncurrent_days = 1 }
  }
}

resource "aws_glue_catalog_database" "datos" {
  name = "frio_demo_db"
  tags = { Component = "gobierno" }
}

resource "aws_glue_catalog_table" "tabla" {
  for_each      = local.tablas
  name          = each.key
  database_name = aws_glue_catalog_database.datos.name
  table_type    = "EXTERNAL_TABLE"

  open_table_format_input {
    iceberg_input {
      metadata_operation = "CREATE"
      version            = "2"
    }
  }

  storage_descriptor {
    location = "s3://${aws_s3_bucket.datos.id}/lakehouse/${each.key}"
    dynamic "columns" {
      for_each = each.value
      content {
        name = columns.key
        type = columns.value
      }
    }
  }

  # Iceberg actualiza su metadata en cada carga.
  lifecycle { ignore_changes = [parameters, storage_descriptor, open_table_format_input] }
  depends_on = [aws_s3_bucket_server_side_encryption_configuration.datos]
}

resource "aws_iam_role" "lakeformation" {
  name = "${local.prefijo}-lakeformation-role"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lakeformation.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })

  tags = { Component = "gobierno" }
}

resource "aws_iam_role_policy" "lakeformation" {
  name = "lakehouse"
  role = aws_iam_role.lakeformation.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = "${aws_s3_bucket.datos.arn}/lakehouse/*" },
      { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.datos.arn },
      { Effect = "Allow", Action = ["kms:Decrypt", "kms:GenerateDataKey"], Resource = aws_kms_key.datos.arn },
    ]
  })
}

# Se registra después de crear las tablas. Las etiquetas de más abajo sí necesitan un administrador de Lake Formation.
resource "aws_lakeformation_resource" "lakehouse" {
  arn        = "${aws_s3_bucket.datos.arn}/lakehouse"
  role_arn   = aws_iam_role.lakeformation.arn
  depends_on = [aws_glue_catalog_table.tabla, aws_iam_role_policy.lakeformation]
}

resource "aws_iam_role" "perfil" {
  for_each = local.perfiles
  name     = "${local.prefijo}-${each.key}-role"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { AWS = [data.aws_caller_identity.actual.arn, aws_iam_role.runtime.arn] }, Action = "sts:AssumeRole" }]
  })

  tags = { Component = "gobierno" }
}

resource "aws_iam_role_policy" "perfil" {
  for_each = local.perfiles
  name     = "consultar-con-athena"
  role     = aws_iam_role.perfil[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults"], Resource = aws_athena_workgroup.perfil[each.key].arn },
      { Effect = "Allow", Action = ["glue:GetDatabase", "glue:GetTable", "glue:GetTables", "glue:GetPartitions"], Resource = [
      "arn:aws:glue:${var.region}:${local.cuenta}:catalog", aws_glue_catalog_database.datos.arn, "arn:aws:glue:${var.region}:${local.cuenta}:table/${aws_glue_catalog_database.datos.name}/*"] },
      { Effect = "Allow", Action = "lakeformation:GetDataAccess", Resource = "*" },
      # Solo su carpeta de resultados: no puede leer el lakehouse directamente ni los resultados del otro perfil.
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = "${aws_s3_bucket.datos.arn}/athena-results/${each.key}/*" },
      { Effect = "Allow", Action = "s3:GetBucketLocation", Resource = aws_s3_bucket.datos.arn },
      { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.datos.arn, Condition = { StringLike = { "s3:prefix" = "athena-results/${each.key}/*" } } },
      { Effect = "Allow", Action = ["kms:Decrypt", "kms:GenerateDataKey"], Resource = aws_kms_key.datos.arn },
    ]
  })
}

# La etiqueta decide el acceso: los campos con datos personales llevan "personal" y todo lo demás "general".
resource "aws_lakeformation_lf_tag" "sensibilidad" {
  key    = "sensibilidad"
  values = ["general", "personal"]
}

resource "aws_lakeformation_resource_lf_tags" "tabla" {
  for_each = local.tablas
  table {
    database_name = aws_glue_catalog_database.datos.name
    name          = aws_glue_catalog_table.tabla[each.key].name
  }
  lf_tag {
    key   = aws_lakeformation_lf_tag.sensibilidad.key
    value = "general"
  }
}

# La etiqueta del campo reemplaza a la que hereda de su tabla.
resource "aws_lakeformation_resource_lf_tags" "campos_personales" {
  for_each = toset(local.personales)
  table_with_columns {
    database_name = aws_glue_catalog_database.datos.name
    name          = aws_glue_catalog_table.tabla[each.key].name
    column_names  = ["nombre", "dni", "telefono", "correo"]
  }
  lf_tag {
    key   = aws_lakeformation_lf_tag.sensibilidad.key
    value = "personal"
  }
  depends_on = [aws_lakeformation_resource_lf_tags.tabla]
}

resource "aws_lakeformation_permissions" "etiqueta" {
  for_each    = local.perfiles
  principal   = aws_iam_role.perfil[each.key].arn
  permissions = ["SELECT", "DESCRIBE"]
  lf_tag_policy {
    resource_type = "TABLE"
    expression {
      key    = aws_lakeformation_lf_tag.sensibilidad.key
      values = each.value
    }
  }
  # Primero las etiquetas de los campos: así nadie recibe permiso sobre un campo personal todavía sin marcar.
  depends_on = [aws_lakeformation_resource_lf_tags.campos_personales]
}

# Toda tabla nueva nace con IAM_ALLOWED_PRINCIPALS, que deja pasar a cualquiera con permiso de IAM en Glue.
# Se quita solo en estas tablas; los ajustes de Lake Formation de la cuenta no se tocan.
resource "terraform_data" "cerrar_tabla" {
  for_each         = aws_glue_catalog_table.tabla
  triggers_replace = each.value.id

  provisioner "local-exec" {
    command = "aws lakeformation revoke-permissions --profile ${var.perfil} --region ${var.region} --principal DataLakePrincipalIdentifier=IAM_ALLOWED_PRINCIPALS --permissions ALL --resource '${jsonencode({ Table = { DatabaseName = each.value.database_name, Name = each.value.name } })}'"
  }
}

resource "aws_athena_workgroup" "perfil" {
  for_each      = toset(concat(keys(local.perfiles), ["carga"]))
  name          = "${local.prefijo}-${each.key}"
  force_destroy = true
  configuration {
    enforce_workgroup_configuration = true
    bytes_scanned_cutoff_per_query  = 104857600 # 100 MB: una consulta descontrolada se cancela sola.
    result_configuration {
      output_location = "s3://${aws_s3_bucket.datos.id}/athena-results/${each.key}/"
      encryption_configuration {
        encryption_option = "SSE_KMS"
        kms_key_arn       = aws_kms_key.datos.arn
      }
    }
  }

  tags = { Component = "lakehouse", CostCenter = each.key == "carga" ? "plataforma" : each.key }
}
