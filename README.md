# FríoDemo: datos e IA gobernados sobre AWS

Demo de la charla **"Arquitecturas de Datos e IA Resilientes sobre AWS: Seguridad, Gobierno y FinOps"**, Day of Data Lima 2026.

Una empresa ficticia reparte alimentos refrigerados en Lima. Un camión pierde frío y un agente de IA ayuda a decidir qué hacer: consulta los datos, cita los procedimientos, respeta los permisos de quien pregunta y deja la decisión final a una persona.

![Portal con un camión en alerta y la respuesta del agente](docs/img/portal.png)

Todos los datos son sintéticos: las personas, los DNI, los teléfonos y los correos no existen.

## Qué demuestra

| Pregunta | Cómo se responde aquí |
|---|---|
| ¿Quién puede ver este dato? | Lake Formation decide por la etiqueta `sensibilidad`: Operaciones ve los datos personales ofuscados y Cumplimiento los ve completos |
| ¿De dónde salió esta respuesta? | Cada respuesta muestra sus fuentes y un ID de auditoría para buscar la traza |
| ¿Qué puede hacer la IA? | Herramientas por perfil, guardrail de Bedrock, máximo de pasos y aprobación humana |
| ¿Qué pasa si algo falla? | Modelo alterno, agente de respaldo en tu computadora y cuarentena de datos malos |
| ¿Cuánto cuesta? | Tokens y costo estimado por respuesta, por área y por modelo |

## Arquitectura desplegada

```mermaid
flowchart LR
  S[Sensores simulados] --> K[Kinesis Data Streams] --> L1[Lambda] --> D[(DynamoDB)]
  D --> L2[Lambda] --> G[API Gateway]
  G --> P[Portal Streamlit<br/>en tu computadora]
  G --> A[Agente Strands<br/>AgentCore Runtime]
  P <--> A
  A --> B[Bedrock: Nova Pro / Lite<br/>con guardrail]
  C[Carga de datos] --> I[(S3 + Iceberg<br/>bronze · silver · gold)]
  I --> F[Lake Formation] --> T[Athena]
  T --> A
  T --> P
  L1 -.-> W[CloudWatch]
  A -.-> W
```

La charla también mostró piezas que **no** están en este repositorio, como Firehose, Glue ETL, Step Functions, SageMaker, DMS o Knowledge Bases. Aquí la carga por capas la hace un programa de Python y los procedimientos se buscan por palabras.

## Probarla sin desplegar nada

Necesitas [uv](https://docs.astral.sh/uv/). Desde la carpeta del repositorio:

```bash
uv venv --python 3.13
uv pip install -r portal/requirements.txt -r tests/requirements.txt
.venv/bin/python scripts/sensores.py --local       # f + Enter = el C-12 pierde frío, n = normal, q = salir
```

En otra terminal:

```bash
cd portal && ../.venv/bin/streamlit run app.py
```

El mapa y las vistas funcionan sin AWS. Para conversar con el agente necesitas credenciales de AWS con acceso a Amazon Nova en Bedrock; cada respuesta costó alrededor de US$ 0.01 en nuestras pruebas. En este modo los permisos los aplica el código y no hay guardrail.

## Desplegarla en AWS

Sigue **[DESPLIEGUE.md](DESPLIEGUE.md)**. Para el recorrido de la demo, **[PASOS-DEMO.md](PASOS-DEMO.md)**.

> **Cuesta dinero mientras exista**, aunque no la uses: Kinesis cobra por hora. Al terminar ejecuta `./scripts/destruir.sh`.

![La vista de Operaciones, con los datos personales ofuscados](docs/img/datos-ofuscados.png)

## Qué hay en cada carpeta

| Carpeta | Contenido |
|---|---|
| `frio/` | El agente, sus herramientas, los datos, los costos y las métricas |
| `runtime/` | Entrada del agente en AgentCore Runtime |
| `portal/` | Portal en Streamlit |
| `lambda/` | Lectura de Kinesis y API de telemetría |
| `infra/` | Terraform |
| `documentos/` | Procedimientos ficticios que cita el agente |
| `kdg/` | Plantillas para Kinesis Data Generator, alternativa a `sensores.py` |
| `scripts/` | Sensores, empaquetado, demo y borrado |
| `tests/` | `.venv/bin/python -m pytest tests` |

## Límites conocidos

Es una demo, no una plantilla de producción.

- El perfil se elige en una lista del portal; no hay inicio de sesión. Quien tenga acceso al portal puede elegir cualquiera.
- Aprobar un desvío es simulado y no registra quién aprobó.
- El estado de Terraform es local y contiene contraseñas. Para trabajar en equipo usa un backend remoto cifrado.
- Si preguntas en general qué hacer cuando sube la temperatura, el agente puede proponer un desvío que nadie pidió.
- Si preguntas por un código, como "¿qué dice el PR-07?", puede no encontrarlo. Pregunta por el tema.
- Si preguntas por una falla que ya no está activa, la respuesta puede ser equivocada.
