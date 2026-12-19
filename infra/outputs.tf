output "portal_api_url" {
  value = aws_apigatewayv2_api.portal.api_endpoint
}

output "portal_token" {
  value     = random_password.token.result
  sensitive = true
}

output "stream" {
  value = aws_kinesis_stream.sensores.name
}

output "kdg_url" {
  value = "https://awslabs.github.io/amazon-kinesis-data-generator/web/producer.html?upid=${aws_cognito_user_pool.kdg.id}&ipid=${aws_cognito_identity_pool.kdg.id}&cid=${aws_cognito_user_pool_client.kdg.id}&r=${var.region}"
}

output "kdg_usuario" {
  value = aws_cognito_user.kdg.username
}

output "kdg_clave" {
  value     = random_password.kdg.result
  sensitive = true
}

output "dashboard_url" {
  value = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards/dashboard/${aws_cloudwatch_dashboard.operacion.dashboard_name}"
}

# Uso: source <(cd infra && terraform output -raw entorno)
output "entorno" {
  sensitive = true
  value     = <<-EOT
    export AWS_PROFILE=${var.perfil} AWS_REGION=${var.region}
    export PORTAL_API_URL=${aws_apigatewayv2_api.portal.api_endpoint} PORTAL_TOKEN=${random_password.token.result}
    export FRIO_BUCKET=${aws_s3_bucket.datos.id} FRIO_BASE=${aws_glue_catalog_database.datos.name}
    export FRIO_ROL_OPERACIONES=${aws_iam_role.perfil["operaciones"].arn} FRIO_ROL_CUMPLIMIENTO=${aws_iam_role.perfil["cumplimiento"].arn}
    export FRIO_RUNTIME=${aws_bedrockagentcore_agent_runtime.agente.agent_runtime_arn} FRIO_LOG_AGENTE=${aws_cloudwatch_log_group.agente.name}
    export FRIO_ROL_AGENTE=${aws_iam_role.agente.arn} FRIO_GUARDRAIL=${aws_bedrock_guardrail.agente.guardrail_id} FRIO_GUARDRAIL_VERSION=${aws_bedrock_guardrail_version.agente.version}
  EOT
}
