# Acceso para la página oficial de KDG. Solo puede escribir en el stream de la demo.
resource "random_password" "kdg" {
  length           = 16
  min_lower        = 1
  min_upper        = 1
  min_numeric      = 1
  min_special      = 1
  override_special = "!#-_"
}

resource "aws_cognito_user_pool" "kdg" {
  name = "${local.prefijo}-kdg-userpool"
  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  tags = { Component = "sensores-simulados" }
}

resource "aws_cognito_user_pool_client" "kdg" {
  name                = "${local.prefijo}-kdg-client"
  user_pool_id        = aws_cognito_user_pool.kdg.id
  generate_secret     = false
  explicit_auth_flows = ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
}

resource "aws_cognito_user" "kdg" {
  user_pool_id   = aws_cognito_user_pool.kdg.id
  username       = "sensores"
  password       = random_password.kdg.result
  message_action = "SUPPRESS"
}

resource "aws_cognito_identity_pool" "kdg" {
  identity_pool_name               = "${local.prefijo}-kdg-identity"
  allow_unauthenticated_identities = false
  cognito_identity_providers {
    client_id               = aws_cognito_user_pool_client.kdg.id
    provider_name           = aws_cognito_user_pool.kdg.endpoint
    server_side_token_check = false
  }

  tags = { Component = "sensores-simulados" }
}

resource "aws_iam_role" "kdg" {
  name = "${local.prefijo}-kdg-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = "cognito-identity.amazonaws.com" }
      Condition = {
        StringEquals             = { "cognito-identity.amazonaws.com:aud" = aws_cognito_identity_pool.kdg.id }
        "ForAnyValue:StringLike" = { "cognito-identity.amazonaws.com:amr" = "authenticated" }
      }
    }]
  })

  tags = { Component = "sensores-simulados" }
}

resource "aws_iam_role_policy" "kdg" {
  name = "escribir-en-el-stream"
  role = aws_iam_role.kdg.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["kinesis:PutRecord", "kinesis:PutRecords", "kinesis:DescribeStream"], Resource = aws_kinesis_stream.sensores.arn },
      { Effect = "Allow", Action = ["kinesis:ListStreams", "firehose:ListDeliveryStreams"], Resource = "*" },
    ]
  })
}

resource "aws_cognito_identity_pool_roles_attachment" "kdg" {
  identity_pool_id = aws_cognito_identity_pool.kdg.id
  roles            = { authenticated = aws_iam_role.kdg.arn }
}
