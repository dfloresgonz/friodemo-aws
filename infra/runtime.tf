# Agente en Bedrock AgentCore Runtime. El paquete se arma antes con scripts/empaquetar.sh
locals {
  paquete = "${path.module}/.build/agente.zip"
}

resource "aws_s3_object" "agente" {
  bucket      = aws_s3_bucket.datos.id
  key         = "codigo/agente.zip"
  source      = local.paquete
  source_hash = filemd5(local.paquete)
  depends_on  = [aws_s3_bucket_server_side_encryption_configuration.datos, aws_s3_bucket_versioning.datos]

  tags = { Component = "agente", DataClassification = "internal" }
}

# Métricas del agente (Embedded Metric Format). No guarda preguntas ni respuestas.
resource "aws_cloudwatch_log_group" "agente" {
  name              = "/${local.prefijo}/agente"
  retention_in_days = 7

  tags = { Component = "observabilidad" }
}

resource "aws_iam_role" "runtime" {
  name = "${local.prefijo}-runtime-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Principal = { Service = "bedrock-agentcore.amazonaws.com" }, Action = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = local.cuenta }, ArnLike = { "aws:SourceArn" = "arn:aws:bedrock-agentcore:${var.region}:${local.cuenta}:*" } }
    }]
  })

  tags = { Component = "agente" }
}

# El runtime no tiene permisos propios sobre datos ni modelos: toma el rol del perfil para leer y el rol del agente para llamar al modelo con guardrail.
resource "aws_iam_role_policy" "runtime" {
  name = "minimo-privilegio"
  role = aws_iam_role.runtime.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = "sts:AssumeRole", Resource = concat([aws_iam_role.agente.arn], [for r in aws_iam_role.perfil : r.arn]) },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.agente.arn}:*" },
      { Effect = "Allow", Action = ["logs:CreateLogGroup", "logs:DescribeLogStreams", "logs:CreateLogStream", "logs:PutLogEvents"], Resource = "arn:aws:logs:${var.region}:${local.cuenta}:log-group:/aws/bedrock-agentcore/runtimes/*" },
      { Effect = "Allow", Action = "logs:DescribeLogGroups", Resource = "arn:aws:logs:${var.region}:${local.cuenta}:log-group:*" },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion"], Resource = "${aws_s3_bucket.datos.arn}/codigo/*" },
      { Effect = "Allow", Action = "kms:Decrypt", Resource = aws_kms_key.datos.arn, Condition = { StringEquals = { "kms:ViaService" = "s3.${var.region}.amazonaws.com" } } },
      { Effect = "Allow", Action = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"], Resource = "*" }, # X-Ray no admite recursos en estas acciones.
      { Effect = "Allow", Action = "cloudwatch:PutMetricData", Resource = "*", Condition = { StringEquals = { "cloudwatch:namespace" = "bedrock-agentcore" } } },
    ]
  })
}

resource "aws_bedrockagentcore_agent_runtime" "agente" {
  agent_runtime_name = "frio_demo_agente"
  description        = "Agente operativo de FríoDemo"
  role_arn           = aws_iam_role.runtime.arn

  agent_runtime_artifact {
    code_configuration {
      runtime     = "PYTHON_3_13"
      entry_point = ["opentelemetry-instrument", "main.py"] # Envía las trazas a CloudWatch.
      code {
        s3 {
          bucket     = aws_s3_object.agente.bucket
          prefix     = aws_s3_object.agente.key
          version_id = aws_s3_object.agente.version_id
        }
      }
    }
  }

  network_configuration { network_mode = "PUBLIC" }
  protocol_configuration { server_protocol = "HTTP" }

  lifecycle_configuration {
    idle_runtime_session_timeout = 1800 # Una conversación puede esperar 30 minutos sin volver a arrancar.
    max_lifetime                 = 14400
  }

  environment_variables = {
    # Las trazas guardan tiempos, herramientas y tokens, pero no preguntas, respuestas ni datos.
    OTEL_SEMCONV_STABILITY_OPT_IN                      = "gen_ai_unredacted_attributes="
    OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT = "false"

    FRIO_CORRE_EN          = "AgentCore"
    FRIO_LOCAL             = "/tmp/frio"
    FRIO_LOG_AGENTE        = aws_cloudwatch_log_group.agente.name
    PORTAL_API_URL         = aws_apigatewayv2_api.portal.api_endpoint
    PORTAL_TOKEN           = random_password.token.result
    FRIO_BUCKET            = aws_s3_bucket.datos.id
    FRIO_BASE              = aws_glue_catalog_database.datos.name
    FRIO_ROL_OPERACIONES   = aws_iam_role.perfil["operaciones"].arn
    FRIO_ROL_CUMPLIMIENTO  = aws_iam_role.perfil["cumplimiento"].arn
    FRIO_ROL_AGENTE        = aws_iam_role.agente.arn
    FRIO_GUARDRAIL         = aws_bedrock_guardrail.agente.guardrail_id
    FRIO_GUARDRAIL_VERSION = aws_bedrock_guardrail_version.agente.version
  }

  depends_on = [aws_iam_role_policy.runtime, aws_xray_trace_segment_destination.cloudwatch]
  tags       = { Component = "agente" }
}
