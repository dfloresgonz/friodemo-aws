# Desplegar en AWS

Todo se ejecuta desde la carpeta del repositorio, en macOS o Linux.

> **Usa una cuenta de pruebas.** El despliegue cambia un ajuste de **toda la cuenta** en la región: activa CloudWatch Transaction Search, que envía las trazas a CloudWatch. Si ya lo usas, quita `infra/trazas.tf` y la referencia a él en `depends_on` de `infra/runtime.tf`.

## 1. Requisitos

| Qué | Para qué |
|---|---|
| [Terraform](https://developer.hashicorp.com/terraform/install) 1.9 o superior | Crear los recursos |
| [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) v2 | Credenciales y permisos de Lake Formation |
| [uv](https://docs.astral.sh/uv/), `zip` | Instalar Python y empaquetar el agente |
| Un usuario o rol con permisos de administrador | La demo crea roles de IAM, llaves KMS y permisos |

La demo usa `us-east-1`, que es la única región probada, y los modelos Amazon Nova Pro y Nova Lite.

Se probó con un usuario de IAM. Con SSO u otro rol temporal, los roles de la demo confían en la sesión que desplegó: usa siempre el mismo nombre de sesión.

## 2. Elegir el perfil de AWS

En **cada terminal** que uses, si tu perfil no es `default`:

```bash
export AWS_PROFILE=mi-perfil TF_VAR_perfil=mi-perfil
```

Confirma que es la cuenta correcta:

```bash
aws sts get-caller-identity
```

## 3. Ser administrador de Lake Formation

Hace falta para crear las etiquetas que protegen los datos personales. En la consola: **Lake Formation → Administrative roles and tasks → Data lake administrators → Add**, y agrega tu usuario o rol.

Conserva la opción predeterminada de usar solo control de acceso de IAM para bases y tablas nuevas; el despliegue la retira únicamente en las tablas de la demo.

## 4. Instalar y probar

```bash
uv venv --python 3.13
uv pip install -r portal/requirements.txt -r tests/requirements.txt
.venv/bin/python -m pytest tests
```

## 5. Desplegar

```bash
./scripts/empaquetar.sh
cd infra
terraform init
terraform apply -var "expira=2027-01-31"
cd ..
```

El primer comando arma el paquete del agente y debe ir antes que Terraform. En `expira` pon la fecha en que piensas borrar la demo; solo es una etiqueta. Revisa la lista y escribe `yes`.

## 6. Cargar datos y comprobar

```bash
./scripts/demo.sh cargar
source <(cd infra && terraform output -raw entorno)
.venv/bin/python -m frio.nube probar
.venv/bin/python -m frio.remoto "¿A qué temperatura máxima va el yogur?"
```

La prueba de permisos debe mostrar `OK` en todas las líneas. Repite `cargar` cada día que uses la demo: las fechas son relativas a hoy.

## 7. Usarla

En dos terminales:

```bash
./scripts/demo.sh sensores
```
```bash
./scripts/demo.sh portal
```

El recorrido completo está en [PASOS-DEMO.md](PASOS-DEMO.md). El tablero se abre con la dirección que devuelve:

```bash
cd infra && terraform output -raw dashboard_url; cd ..
```

![Tablero de CloudWatch](docs/img/tablero.png)

Las métricas tardan cerca de un minuto en aparecer. Las trazas están en la consola de CloudWatch, en **GenAI Observability → Bedrock AgentCore**; búscalas con el ID de auditoría que muestra el portal. No guardan preguntas ni respuestas.

## Cambiar el agente

Después de editar `frio/`, `runtime/` o `documentos/`:

```bash
./scripts/empaquetar.sh && cd infra && terraform apply; cd ..
```

Recarga el portal para abrir una conversación nueva.

## Opciones

| Quiero | Cómo |
|---|---|
| Otro modelo, en local | Variables `MODELO_PRINCIPAL` y `MODELO_ALTERNO` |
| Simular la caída del modelo | `touch .local/forzar-respaldo`; se quita con `rm .local/forzar-respaldo` |
| Empezar los costos de cero | Borrar `.local/trazas.jsonl` y `.local/valoraciones.json` |
| Enviar datos con Kinesis Data Generator | `terraform output -raw kdg_url`, `kdg_usuario` y `kdg_clave`, desde `infra/`. Elige `frio-demo-sensors-stream`, 2 registros por segundo, y pega las plantillas de `kdg/` |

## Borrar todo

Cierra los sensores y el portal. Primero mira qué existe, sin borrar nada:

```bash
./scripts/destruir.sh --revisar
```

Después:

```bash
./scripts/destruir.sh
```

Pide confirmación en tres etapas:

1. **Lo que creó Terraform**, incluidos los datos del bucket.
2. **Los registros que crea AWS por su cuenta**, que Terraform no conoce.
3. **Los ajustes de toda la cuenta**: Transaction Search, los registros de trazas y tu rol de administrador de Lake Formation. Responde `no` en lo que use otro proyecto.

Hazlo **antes** de borrar esta carpeta: sin `infra/terraform.tfstate`, Terraform no sabe qué borrar.
