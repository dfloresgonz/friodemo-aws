# CloudWatch Transaction Search: guarda las trazas como registros que se pueden consultar.
# Ojo: es un ajuste de toda la cuenta en esta región, no solo de la demo.
resource "aws_cloudwatch_log_resource_policy" "trazas" {
  policy_name = "${local.prefijo}-trazas"
  policy_document = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "TransactionSearchXRayAccess", Effect = "Allow", Principal = { Service = "xray.amazonaws.com" }, Action = "logs:PutLogEvents"
      Resource  = ["arn:aws:logs:${var.region}:${local.cuenta}:log-group:aws/spans:*", "arn:aws:logs:${var.region}:${local.cuenta}:log-group:/aws/application-signals/data:*"]
      Condition = { ArnLike = { "aws:SourceArn" = "arn:aws:xray:${var.region}:${local.cuenta}:*" }, StringEquals = { "aws:SourceAccount" = local.cuenta } }
    }]
  })
}

resource "aws_xray_trace_segment_destination" "cloudwatch" {
  destination = "CloudWatchLogs"
  depends_on  = [aws_cloudwatch_log_resource_policy.trazas]
}
