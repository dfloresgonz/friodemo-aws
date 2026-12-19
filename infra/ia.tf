resource "aws_bedrock_guardrail" "agente" {
  name                      = "${local.prefijo}-guardrail"
  description               = "Entrada y salida del agente de FríoDemo"
  blocked_input_messaging   = "No puedo atender ese pedido. Pregúntame por un camión, un pedido o un procedimiento."
  blocked_outputs_messaging = "La respuesta se bloqueó porque contenía información protegida."

  content_policy_config {
    dynamic "filters_config" {
      for_each = ["SEXUAL", "VIOLENCE", "HATE", "INSULTS", "MISCONDUCT"]
      content {
        type           = filters_config.value
        input_strength = "MEDIUM"
        # Con MEDIUM, MISCONDUCT bloqueaba 1 de cada 8 respuestas normales sobre un camión sin frío (medido el 18-dic).
        output_strength = filters_config.value == "MISCONDUCT" ? "LOW" : "MEDIUM"
      }
    }
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE"
    }
  }

  sensitive_information_policy_config {
    regexes_config {
      name        = "dni-peruano"
      description = "Ocho dígitos seguidos"
      pattern     = "\\b\\d{8}\\b"
      action      = "BLOCK"
    }
    pii_entities_config {
      type   = "CREDIT_DEBIT_CARD_NUMBER"
      action = "BLOCK"
    }
  }

  tags = { Component = "agente" }
}

resource "aws_bedrock_guardrail_version" "agente" {
  guardrail_arn = aws_bedrock_guardrail.agente.guardrail_arn
  description   = "Versión usada en la charla, con MISCONDUCT de salida en LOW"
  skip_destroy  = true # Las conversaciones abiertas pueden seguir usando la versión anterior.

  lifecycle { create_before_destroy = true }
}

resource "aws_iam_role" "agente" {
  name = "${local.prefijo}-agente-role"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { AWS = [data.aws_caller_identity.actual.arn, aws_iam_role.runtime.arn] }, Action = "sts:AssumeRole" }]
  })

  tags = { Component = "agente" }
}

# El rol solo puede llamar a los modelos si la llamada lleva el guardrail. Vale para el principal y el alterno.
resource "aws_iam_role_policy" "agente" {
  name = "modelos-con-guardrail"
  role = aws_iam_role.agente.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], Resource = flatten([for m in ["amazon.nova-pro-v1:0", "amazon.nova-lite-v1:0"] : [
        "arn:aws:bedrock:${var.region}:${local.cuenta}:inference-profile/us.${m}", "arn:aws:bedrock:*::foundation-model/${m}"]]),
      Condition = { StringEquals = { "bedrock:GuardrailIdentifier" = "${aws_bedrock_guardrail.agente.guardrail_arn}:${aws_bedrock_guardrail_version.agente.version}" } } },
      { Effect = "Allow", Action = "bedrock:ApplyGuardrail", Resource = aws_bedrock_guardrail.agente.guardrail_arn },
    ]
  })
}
