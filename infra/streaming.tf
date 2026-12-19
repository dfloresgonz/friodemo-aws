resource "aws_kinesis_stream" "sensores" {
  name             = "${local.prefijo}-sensors-stream"
  shard_count      = 1
  retention_period = 24
  encryption_type  = "KMS"
  kms_key_id       = "alias/aws/kinesis"

  tags = { Component = "streaming" }
}

resource "aws_dynamodb_table" "lecturas" {
  name         = "${local.prefijo}-readings-table"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "flota"
  range_key    = "orden"
  attribute {
    name = "flota"
    type = "S"
  }
  attribute {
    name = "orden"
    type = "S"
  }
  ttl {
    attribute_name = "expira"
    enabled        = true
  }

  tags = { Component = "streaming" }
}

data "archive_file" "telemetria" {
  type        = "zip"
  source_file = "${path.module}/../lambda/telemetria.py"
  output_path = "${path.module}/.build/telemetria.zip"
}

data "aws_iam_policy_document" "confianza_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

locals {
  funciones = {
    consumer = {
      handler = "telemetria.consumir"
      env     = {}
      permisos = [
        { acciones = ["kinesis:GetRecords", "kinesis:GetShardIterator", "kinesis:DescribeStream", "kinesis:DescribeStreamSummary", "kinesis:ListShards"], recurso = aws_kinesis_stream.sensores.arn },
        { acciones = ["dynamodb:BatchWriteItem"], recurso = aws_dynamodb_table.lecturas.arn },
      ]
    }
    portal-api = {
      handler = "telemetria.api"
      env     = { DEMO_TOKEN = random_password.token.result }
      permisos = [
        { acciones = ["dynamodb:Query"], recurso = aws_dynamodb_table.lecturas.arn },
      ]
    }
  }
}

resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = local.funciones
  name              = "/aws/lambda/${local.prefijo}-${each.key}-fn"
  retention_in_days = 7

  tags = { Component = "streaming" }
}

resource "aws_iam_role" "lambda" {
  for_each           = local.funciones
  name               = "${local.prefijo}-${each.key}-role"
  assume_role_policy = data.aws_iam_policy_document.confianza_lambda.json

  tags = { Component = "streaming" }
}

resource "aws_iam_role_policy" "lambda" {
  for_each = local.funciones
  name     = "minimo-privilegio"
  role     = aws_iam_role.lambda[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [for p in each.value.permisos : { Effect = "Allow", Action = p.acciones, Resource = p.recurso }],
      [{ Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.lambda[each.key].arn}:*" }],
    )
  })
}

resource "aws_lambda_function" "telemetria" {
  for_each         = local.funciones
  function_name    = "${local.prefijo}-${each.key}-fn"
  role             = aws_iam_role.lambda[each.key].arn
  handler          = each.value.handler
  runtime          = "python3.13"
  memory_size      = 512
  timeout          = 10
  filename         = data.archive_file.telemetria.output_path
  source_code_hash = data.archive_file.telemetria.output_base64sha256
  environment {
    variables = merge({ TABLA = aws_dynamodb_table.lecturas.name }, each.value.env)
  }
  depends_on = [aws_iam_role_policy.lambda]

  tags = { Component = "streaming" }
}

resource "aws_lambda_event_source_mapping" "sensores" {
  event_source_arn                   = aws_kinesis_stream.sensores.arn
  function_name                      = aws_lambda_function.telemetria["consumer"].arn
  starting_position                  = "LATEST"
  batch_size                         = 100
  maximum_batching_window_in_seconds = 0
  maximum_retry_attempts             = 2

  tags = { Component = "streaming" }
}
