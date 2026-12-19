resource "random_password" "token" {
  length  = 32
  special = false
}

resource "aws_apigatewayv2_api" "portal" {
  name          = "${local.prefijo}-portal-api"
  protocol_type = "HTTP"

  tags = { Component = "portal" }
}

resource "aws_apigatewayv2_stage" "portal" {
  api_id      = aws_apigatewayv2_api.portal.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_burst_limit = 20
    throttling_rate_limit  = 10
  }

  tags = { Component = "portal" }
}

resource "aws_apigatewayv2_integration" "telemetria" {
  api_id                 = aws_apigatewayv2_api.portal.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.telemetria["portal-api"].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "telemetria" {
  api_id    = aws_apigatewayv2_api.portal.id
  route_key = "GET /telemetria"
  target    = "integrations/${aws_apigatewayv2_integration.telemetria.id}"
}

resource "aws_lambda_permission" "portal" {
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.telemetria["portal-api"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.portal.execution_arn}/*/*"
}
