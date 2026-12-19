# Tablero y alarmas. Métricas propias (Embedded Metric Format) junto a las nativas de cada servicio.
locals {
  ag  = "FrioDemo/Agente"
  fl  = "FrioDemo/Flota"
  rt  = ["Resource", aws_bedrockagentcore_agent_runtime.agente.agent_runtime_arn, "Operation", "InvokeAgentRuntime", "Name", "${aws_bedrockagentcore_agent_runtime.agente.agent_runtime_name}::DEFAULT"]
  gr  = ["GuardrailArn", aws_bedrock_guardrail.agente.guardrail_arn, "GuardrailVersion", aws_bedrock_guardrail_version.agente.version]
  api = ["ApiId", aws_apigatewayv2_api.portal.id]
  str = ["StreamName", aws_kinesis_stream.sensores.name]

  rojo       = "#b3261e"
  azul       = "#0b6e8a"
  verde      = "#2e7d32"
  ambar      = "#b26a00"
  gris       = "#78909c"
  camiones   = { "C-03" = "#8fb3bf", "C-05" = "#6f9fae", "C-07" = "#4f8b9d", "C-09" = "#a9c4cc", "C-11" = "#2f7489", "C-12" = local.rojo }
  perfiles_v = { Operaciones = local.azul, Cumplimiento = local.ambar }
  modelos    = { principal = "us.amazon.nova-pro-v1:0", alterno = "us.amazon.nova-lite-v1:0" }
  fn         = { for k, f in aws_lambda_function.telemetria : k => f.function_name }

  # Cada fila: alto y elementos con su ancho (suman 24). La posición se calcula abajo.
  filas = [
    { alto = 2, items = [{ ancho = 24, tipo = "text", props = { markdown = join("\n", [
      "# FríoDemo · Reparto refrigerado con un agente de IA",
      "**¿La carga está fría? · ¿El agente ayuda? · ¿Respeta sus límites? · ¿Qué pasa si algo falla? · ¿Cuánto cuesta?**  El costo es una **estimación**: tokens × tarifa pública de Nova. No se guardan preguntas ni respuestas.",
    ]) } }] },
    { alto = 2, items = [{ ancho = 24, tipo = "alarm", props = { title = "Alarmas", alarms = [for a in aws_cloudwatch_metric_alarm.alarma : a.arn] } }] },
    { alto = 4, items = [{ ancho = 24, tipo = "metric", props = {
      title = "Resumen del periodo", view = "singleValue", setPeriodToTimeRange = true, stat = "Sum"
      metrics = [
        [local.ag, "Respuestas", { label = "Respuestas del agente" }],
        [local.ag, "LatenciaMs", { id = "lat", stat = "p50", visible = false }],
        [{ expression = "lat/1000", label = "Segundos por respuesta (p50)" }],
        [local.ag, "Bloqueadas", { label = "Bloqueadas por el guardrail" }],
        [local.ag, "RechazosHerramienta", { label = "Acciones sin permiso" }],
        [local.ag, "ConAlterno", { label = "Con modelo alterno" }],
        [local.ag, "CostoUSD", { id = "costo", label = "Costo del modelo (US$)" }],
        [local.ag, "Utiles", { id = "utiles", visible = false }],
        [{ expression = "IF(utiles>0, costo/utiles)", label = "US$ por respuesta útil" }],
    ] } }] },

    { alto = 1, items = [{ ancho = 24, tipo = "text", props = { markdown = "## ¿La carga está fría? Sensores en vivo" } }] },
    { alto = 7, items = [
      { ancho = 12, tipo = "metric", props = {
        title       = "Temperatura por camión (°C), cada 10 segundos", view = "timeSeries", period = 10, stat = "Maximum"
        metrics     = [for c, color in local.camiones : [local.fl, "TemperaturaC", "Camion", c, { label = c, color = color }]]
        yAxis       = { left = { min = 0, max = 12, showUnits = false } }
        annotations = { horizontal = [{ value = 8, label = "Límite 8 °C", color = local.rojo }] }
      } },
      { ancho = 6, tipo = "metric", props = {
        title       = "Camión más caliente ahora (°C)", view = "gauge", period = 10, stat = "Maximum"
        metrics     = [[local.fl, "TemperaturaMaximaC", { label = "Máxima" }]]
        yAxis       = { left = { min = 0, max = 15 } }
        annotations = { horizontal = [[{ value = 0, label = "Bien", color = local.verde }, { value = 8 }], [{ value = 8, label = "Riesgo", color = local.rojo }, { value = 15 }]] }
      } },
      { ancho = 6, tipo = "metric", props = {
        title = "Lecturas por minuto y demora", view = "timeSeries", period = 60, stat = "Sum"
        metrics = [
          [local.fl, "LecturasAceptadas", { label = "Aceptadas", color = local.azul }],
          [local.fl, "LecturasRechazadas", { label = "Rechazadas por el contrato", color = local.rojo }],
          [local.fl, "DemoraSegundos", { label = "Demora p90 (s)", stat = "p90", yAxis = "right", color = local.ambar }],
        ]
        yAxis = { left = { min = 0, showUnits = false }, right = { min = 0, showUnits = false } }
      } },
    ] },

    { alto = 1, items = [{ ancho = 24, tipo = "text", props = { markdown = "## ¿El agente ayuda? Respuestas, herramientas y personas" } }] },
    { alto = 6, items = [
      { ancho = 8, tipo = "metric", props = {
        title = "Respuestas por perfil", view = "timeSeries", stacked = true, period = 60, stat = "Sum"
        metrics = concat([for p, color in local.perfiles_v : [local.ag, "Respuestas", "Perfil", p, { id = lower(p), visible = false }]],
        [for p, color in local.perfiles_v : [{ expression = "FILL(${lower(p)}, 0)", label = p, color = color }]])
      } },
      { ancho = 8, tipo = "metric", props = {
        title = "Segundos por respuesta", view = "timeSeries", period = 60
        metrics = [
          [local.ag, "LatenciaMs", { id = "a", stat = "p50", visible = false }], [local.ag, "LatenciaMs", { id = "b", stat = "p90", visible = false }],
          [{ expression = "a/1000", label = "p50", color = local.azul }], [{ expression = "b/1000", label = "p90", color = local.ambar }],
        ]
        yAxis = { left = { min = 0, showUnits = false } }
      } },
      { ancho = 8, tipo = "metric", props = {
        title = "Decisiones de personas", view = "bar", setPeriodToTimeRange = true, stat = "Sum"
        metrics = [
          [local.ag, "DesviosPropuestos", { label = "Desvíos propuestos", color = local.azul }],
          [local.ag, "DesviosAprobados", { label = "Aprobados por una persona", color = local.verde }],
          [local.ag, "DesviosRechazados", { label = "Rechazados", color = local.rojo }],
          [local.ag, "Valoraciones", { label = "Respuestas valoradas", color = local.gris }],
          [local.ag, "Utiles", { label = "Marcadas como útiles", color = local.verde }],
        ]
      } },
    ] },
    { alto = 6, items = [
      { ancho = 8, tipo = "metric", props = {
        title   = "Herramientas más usadas", view = "bar", setPeriodToTimeRange = true, stat = "Sum"
        metrics = [[{ expression = "SEARCH('{${local.ag},Herramienta} MetricName=\"UsosHerramienta\"', 'Sum')", label = "" }]]
      } },
      { ancho = 8, tipo = "metric", props = {
        title   = "Demora por herramienta (ms)", view = "timeSeries", period = 60
        metrics = [[{ expression = "SEARCH('{${local.ag},Herramienta} MetricName=\"LatenciaHerramientaMs\"', 'Average', 60)", label = "" }]]
        yAxis   = { left = { min = 0, showUnits = false } }
      } },
      { ancho = 8, tipo = "metric", props = {
        title = "Calidad: correcciones automáticas y errores", view = "timeSeries", period = 60, stat = "Sum"
        metrics = [
          [local.ag, "Correcciones", { id = "m0", visible = false }],
          [{ expression = "FILL(m0, 0)", label = "Respuestas corregidas por una regla", color = local.ambar }],
          [local.ag, "ErroresHerramienta", { id = "m1", visible = false }],
          [{ expression = "FILL(m1, 0)", label = "Herramientas con error", color = local.gris }],
          [local.ag, "ErroresAgente", { id = "m2", visible = false }],
          [{ expression = "FILL(m2, 0)", label = "Agente sin respuesta", color = local.rojo }],
        ]
        yAxis = { left = { min = 0, showUnits = false } }
      } },
    ] },

    { alto = 1, items = [{ ancho = 24, tipo = "text", props = { markdown = "## ¿Respeta sus límites? Guardrail y permisos" } }] },
    { alto = 6, items = [
      { ancho = 8, tipo = "metric", props = {
        title = "Guardrail: evaluaciones e intervenciones", view = "timeSeries", period = 60, stat = "Sum"
        metrics = [
          concat(["AWS/Bedrock/Guardrails", "Invocations"], local.gr, [{ label = "Evaluaciones", color = local.azul }]),
          concat(["AWS/Bedrock/Guardrails", "InvocationsIntervened"], local.gr, [{ label = "Intervenciones", color = local.rojo }]),
          concat(["AWS/Bedrock/Guardrails", "InvocationLatency"], local.gr, [{ label = "Demora p90 (ms)", stat = "p90", yAxis = "right", color = local.ambar }]),
        ]
        yAxis = { left = { min = 0, showUnits = false }, right = { min = 0, showUnits = false } }
      } },
      { ancho = 8, tipo = "metric", props = {
        title = "Motivo de la intervención (toda la cuenta)", view = "bar", setPeriodToTimeRange = true, stat = "Sum"
        metrics = [
          ["AWS/Bedrock/Guardrails", "InvocationsIntervened", "GuardrailPolicyType", "SensitiveInformationPolicy", "Operation", "ApplyGuardrail", { label = "Dato sensible", color = local.ambar }],
          ["AWS/Bedrock/Guardrails", "InvocationsIntervened", "GuardrailPolicyType", "ContentPolicy", "Operation", "ApplyGuardrail", { label = "Contenido o manipulación", color = local.rojo }],
        ]
      } },
      { ancho = 8, tipo = "metric", props = {
        title = "Freno al agente", view = "timeSeries", period = 60, stat = "Sum"
        metrics = [
          [local.ag, "Bloqueadas", { id = "m3", visible = false }],
          [{ expression = "FILL(m3, 0)", label = "Preguntas bloqueadas", color = local.rojo }],
          [local.ag, "RechazosHerramienta", { id = "m4", visible = false }],
          [{ expression = "FILL(m4, 0)", label = "Acciones sin permiso", color = local.ambar }],
        ]
        yAxis = { left = { min = 0, showUnits = false } }
      } },
    ] },

    { alto = 1, items = [{ ancho = 24, tipo = "text", props = { markdown = "## ¿Cuánto cuesta? FinOps" } }] },
    { alto = 6, items = [
      { ancho = 6, tipo = "metric", props = {
        title = "Costo por área (US$)", view = "timeSeries", stacked = true, period = 300, stat = "Sum"
        metrics = concat([for p, color in local.perfiles_v : [local.ag, "CostoUSD", "Perfil", p, { id = lower(p), visible = false }]],
        [for p, color in local.perfiles_v : [{ expression = "FILL(${lower(p)}, 0)", label = p, color = color }]])
        yAxis = { left = { min = 0, showUnits = false } }
      } },
      { ancho = 6, tipo = "metric", props = {
        title   = "Costo por modelo (US$)", view = "bar", setPeriodToTimeRange = true, stat = "Sum"
        metrics = [[local.ag, "CostoUSD", "Modelo", "nova-pro-v1", { label = "Principal · Nova Pro", color = local.azul }], [local.ag, "CostoUSD", "Modelo", "nova-lite-v1", { label = "Alterno · Nova Lite", color = local.gris }]]
      } },
      { ancho = 6, tipo = "metric", props = {
        title   = "Tokens del agente", view = "timeSeries", stacked = true, period = 60, stat = "Sum"
        metrics = [[local.ag, "TokensEntrada", { id = "m5", visible = false }], [{ expression = "FILL(m5, 0)", label = "Entrada", color = local.azul }], [local.ag, "TokensSalida", { id = "m6", visible = false }], [{ expression = "FILL(m6, 0)", label = "Salida", color = local.ambar }]]
      } },
      { ancho = 6, tipo = "metric", props = {
        title   = "Athena: datos leídos por área (bytes)", view = "bar", setPeriodToTimeRange = true, stat = "Sum"
        metrics = [for k, w in aws_athena_workgroup.perfil : ["AWS/Athena", "ProcessedBytes", "WorkGroup", w.name, { label = title(k) }]]
      } },
    ] },

    { alto = 1, items = [{ ancho = 24, tipo = "text", props = { markdown = "## ¿Qué pasa si algo falla? Modelos y plataforma" } }] },
    { alto = 6, items = [
      { ancho = 8, tipo = "metric", props = {
        title   = "Modelo principal y alterno: llamadas", view = "timeSeries", stacked = true, period = 60, stat = "Sum"
        metrics = [["AWS/Bedrock", "Invocations", "ModelId", local.modelos.principal, { label = "Principal · Nova Pro", color = local.azul }], ["AWS/Bedrock", "Invocations", "ModelId", local.modelos.alterno, { label = "Alterno · Nova Lite", color = local.ambar }]]
      } },
      { ancho = 8, tipo = "metric", props = {
        title = "Bedrock: demora, límites y errores", view = "timeSeries", period = 60, stat = "Sum"
        metrics = [
          ["AWS/Bedrock", "InvocationLatency", "ModelId", local.modelos.principal, { label = "Demora p90 (ms)", stat = "p90", color = local.azul }],
          ["AWS/Bedrock", "InvocationThrottles", "ModelId", local.modelos.principal, { label = "Límite de cuota", yAxis = "right", color = local.ambar }],
          ["AWS/Bedrock", "InvocationServerErrors", "ModelId", local.modelos.principal, { label = "Errores del servicio", yAxis = "right", color = local.rojo }],
        ]
        yAxis = { left = { min = 0, showUnits = false }, right = { min = 0, showUnits = false } }
      } },
      { ancho = 8, tipo = "metric", props = {
        title = "AgentCore: invocaciones, conversaciones y errores", view = "timeSeries", period = 60, stat = "Sum"
        metrics = [
          concat(["AWS/Bedrock-AgentCore", "Invocations"], local.rt, [{ label = "Invocaciones", color = local.azul }]),
          concat(["AWS/Bedrock-AgentCore", "Sessions"], local.rt, [{ label = "Conversaciones nuevas", color = local.verde }]),
          concat(["AWS/Bedrock-AgentCore", "SystemErrors"], local.rt, [{ label = "Errores del servicio", color = local.rojo }]),
          concat(["AWS/Bedrock-AgentCore", "UserErrors"], local.rt, [{ label = "Errores de uso", color = local.ambar }]),
        ]
        yAxis = { left = { min = 0, showUnits = false } }
      } },
    ] },
    { alto = 6, items = [
      { ancho = 6, tipo = "metric", props = {
        title = "AgentCore: CPU y memoria (llega con retraso)", view = "timeSeries", period = 300
        metrics = [
          [{ expression = "SEARCH('{AWS/Bedrock-AgentCore,Service,Resource} MetricName=\"CPUUsed-vCPUHours\" \"${aws_bedrockagentcore_agent_runtime.agente.agent_runtime_arn}\"', 'Sum', 300)", label = "vCPU-hora" }],
          [{ expression = "SEARCH('{AWS/Bedrock-AgentCore,Service,Resource} MetricName=\"MemoryUsed-GBHours\" \"${aws_bedrockagentcore_agent_runtime.agente.agent_runtime_arn}\"', 'Sum', 300)", label = "GB-hora", yAxis = "right" }],
        ]
      } },
      { ancho = 6, tipo = "metric", props = {
        title = "Kinesis: lecturas y atraso", view = "timeSeries", period = 60, stat = "Sum"
        metrics = [
          concat(["AWS/Kinesis", "IncomingRecords"], local.str, [{ label = "Recibidas", color = local.azul }]),
          concat(["AWS/Kinesis", "GetRecords.IteratorAgeMilliseconds"], local.str, [{ label = "Atraso máximo (ms)", stat = "Maximum", yAxis = "right", color = local.ambar }]),
        ]
        yAxis = { left = { min = 0, showUnits = false }, right = { min = 0, showUnits = false } }
      } },
      { ancho = 6, tipo = "metric", props = {
        title = "Lambdas: demora y errores", view = "timeSeries", period = 60
        metrics = concat(
          [for k, n in local.fn : ["AWS/Lambda", "Duration", "FunctionName", n, { label = "${k} p90 (ms)", stat = "p90" }]],
          [for k, n in local.fn : ["AWS/Lambda", "Errors", "FunctionName", n, { label = "${k} errores", stat = "Sum", yAxis = "right" }]],
        )
        yAxis = { left = { min = 0, showUnits = false }, right = { min = 0, showUnits = false } }
      } },
      { ancho = 6, tipo = "metric", props = {
        title = "API del portal", view = "timeSeries", period = 60, stat = "Sum"
        metrics = [
          concat(["AWS/ApiGateway", "Count"], local.api, [{ label = "Peticiones", color = local.azul }]),
          concat(["AWS/ApiGateway", "4xx"], local.api, [{ label = "4xx", color = local.ambar }]),
          concat(["AWS/ApiGateway", "5xx"], local.api, [{ label = "5xx", color = local.rojo }]),
          concat(["AWS/ApiGateway", "Latency"], local.api, [{ label = "Demora p90 (ms)", stat = "p90", yAxis = "right", color = local.gris }]),
        ]
        yAxis = { left = { min = 0, showUnits = false }, right = { min = 0, showUnits = false } }
      } },
    ] },

    { alto = 1, items = [{ ancho = 24, tipo = "text", props = { markdown = "## Detalle reciente: cada respuesta se puede rastrear" } }] },
    { alto = 7, items = [{ ancho = 24, tipo = "log", props = { title = "Últimas respuestas", view = "table", query = join(" | ", [
      "SOURCE '${aws_cloudwatch_log_group.agente.name}'", "filter tipo = 'respuesta'", "sort @timestamp desc", "limit 20",
      "fields @timestamp, trace_id, area, Modelo, guardrail, LatenciaMs/1000 as segundos, TokensEntrada, TokensSalida, CostoUSD, motivos_correccion.0 as correccion, corre_en",
    ]) } }] },
    { alto = 7, items = [{ ancho = 24, tipo = "log", props = { title = "¿En qué se va el tiempo? Segundos por paso, según las trazas", view = "bar", query = join(" | ", [
      "SOURCE 'aws/spans'", "filter resource.attributes.service.name = '${aws_bedrockagentcore_agent_runtime.agente.agent_runtime_name}.DEFAULT'", "filter name = 'chat' or name like /^execute_tool /",
      "fields if(name = 'chat', 'Modelo', attributes.gen_ai.tool.name) as Paso", "stats avg(durationNano) / 1000000000 as Segundos by Paso", "sort Segundos desc",
    ]) } }] },
    { alto = 7, items = [
      { ancho = 12, tipo = "log", props = { title = "Acciones rechazadas por permisos", view = "table", query = join(" | ", [
        "SOURCE '${aws_cloudwatch_log_group.agente.name}'", "filter tipo = 'herramienta' and estado = 'rechazado'", "sort @timestamp desc", "limit 20", "fields @timestamp, trace_id, Perfil, Herramienta, motivo",
      ]) } },
      { ancho = 12, tipo = "log", props = { title = "Lecturas de sensores rechazadas", view = "table", query = join(" | ", [
        "SOURCE '${aws_cloudwatch_log_group.lambda["consumer"].name}'", "filter evento = 'lectura_rechazada'", "sort @timestamp desc", "limit 20", "fields @timestamp, motivo",
      ]) } },
    ] },
  ]

  alarmas = {
    cadena-de-frio       = { texto = "Un camión superó 8 °C durante 30 segundos", espacio = local.fl, metrica = "TemperaturaMaximaC", estadistica = "Maximum", umbral = 8, periodo = 10, veces = 3, dims = {} }
    agente-sin-respuesta = { texto = "El agente no pudo responder", espacio = local.ag, metrica = "ErroresAgente", estadistica = "Sum", umbral = 0, periodo = 60, veces = 1, dims = {} }
    costo-del-agente     = { texto = "El agente gastó más de US$ 1 en una hora", espacio = local.ag, metrica = "CostoUSD", estadistica = "Sum", umbral = 1, periodo = 3600, veces = 1, dims = {} }
    sensores-atrasados = { texto = "Las lecturas se procesan con más de 30 segundos de atraso", espacio = "AWS/Kinesis", metrica = "GetRecords.IteratorAgeMilliseconds", estadistica = "Maximum", umbral = 30000, periodo = 60, veces = 2
    dims = { StreamName = aws_kinesis_stream.sensores.name } }
  }
}

# Solo cambian de color en el tablero: no envían avisos ni ejecutan acciones.
resource "aws_cloudwatch_metric_alarm" "alarma" {
  for_each            = local.alarmas
  alarm_name          = "${local.prefijo}-${each.key}"
  alarm_description   = each.value.texto
  namespace           = each.value.espacio
  metric_name         = each.value.metrica
  dimensions          = each.value.dims
  statistic           = each.value.estadistica
  comparison_operator = "GreaterThanThreshold"
  threshold           = each.value.umbral
  period              = each.value.periodo
  evaluation_periods  = each.value.veces
  treat_missing_data  = "notBreaching"

  tags = { Component = "observabilidad" }
}

resource "aws_cloudwatch_dashboard" "operacion" {
  dashboard_name = "${local.prefijo}-dashboard"
  dashboard_body = jsonencode({
    start          = "-PT1H"
    periodOverride = "inherit"
    widgets = flatten([for i, fila in local.filas : [for j, w in fila.items : {
      type       = w.tipo
      x          = sum(concat([0], [for k in range(j) : fila.items[k].ancho]))
      y          = sum(concat([0], [for k in range(i) : local.filas[k].alto]))
      width      = w.ancho
      height     = fila.alto
      properties = merge(w.tipo == "text" || w.tipo == "alarm" ? {} : { region = var.region }, w.props)
    }]])
  })
}
