#!/bin/bash
# Borra de AWS todo lo de FríoDemo, incluido lo que terraform destroy no alcanza.
#   ./scripts/destruir.sh --revisar   solo muestra lo que existe; no borra nada
#   ./scripts/destruir.sh             borra, pidiendo confirmación en cada etapa
# Con otro perfil de AWS: AWS_PROFILE=mi-perfil ./scripts/destruir.sh
# Se puede repetir si algo falla a la mitad.
set -euo pipefail
cd "$(dirname "$0")/../infra"

export AWS_PROFILE="${AWS_PROFILE:-default}" AWS_REGION="${AWS_REGION:-us-east-1}" AWS_PAGER=""
export TF_VAR_perfil="$AWS_PROFILE" TF_VAR_region="$AWS_REGION"
PROYECTO="day-of-data-lima-2026-friodemo"
REGISTROS=(/aws/bedrock-agentcore/runtimes/frio_demo_agente- /aws/lambda/frio-demo- /frio-demo/)
REGISTROS_CUENTA=(aws/spans /aws/application-signals/data)

for programa in aws terraform python3; do
  command -v "$programa" >/dev/null || { echo "Falta instalar: $programa"; exit 1; }
done

# Escribe un elemento por línea con su tipo delante. Si la consulta falla lo dice: un error no significa "no queda nada".
listar() {
  local tipo="$1" salida; shift
  if salida=$(aws "$@" --output text 2>&1); then
    printf '%s\n' "$salida" | tr '\t' '\n' | { grep -vE '^(None)?$' || true; } | sed "s|^|  $tipo  |"
  else
    echo "  NO SE PUDO REVISAR  $tipo: $(printf '%s' "$salida" | tr '\n' ' ' | cut -c1-160)"
  fi
}

grupos() { aws logs describe-log-groups --log-group-name-prefix "$1" --query 'logGroups[].logGroupName' --output text | tr '\t' '\n' | { grep -vE '^(None)?$' || true; }; }

del_proyecto() {
  local arn estado prefijo
  # Una llave KMS con borrado programado sigue apareciendo hasta 7 días: no cuenta como pendiente.
  listar "recurso" resourcegroupstaggingapi get-resources --tag-filters "Key=Project,Values=$PROYECTO" --query 'ResourceTagMappingList[].ResourceARN' |
    while IFS= read -r linea; do
      arn="${linea##* }"
      if [[ "$arn" == arn:aws:kms:* ]]; then
        estado=$(aws kms describe-key --key-id "$arn" --query KeyMetadata.KeyState --output text 2>/dev/null || true)
        [[ "$estado" == "PendingDeletion" ]] && continue
      fi
      echo "$linea"
    done
  listar "bucket" s3api list-buckets --query "Buckets[?starts_with(Name, 'frio-demo-')].Name"
  listar "rol de IAM" iam list-roles --query "Roles[?starts_with(RoleName, 'frio-demo-')].RoleName"
  listar "base de Glue" glue get-databases --query "DatabaseList[?Name=='frio_demo_db'].Name"
  listar "etiqueta LF" lakeformation list-lf-tags --query "LFTags[?TagKey=='sensibilidad'].TagKey"
  listar "guardrail" bedrock list-guardrails --query "guardrails[?name=='frio-demo-guardrail'].id"
  listar "tablero" cloudwatch list-dashboards --dashboard-name-prefix frio-demo- --query 'DashboardEntries[].DashboardName'
  listar "política de registros" logs describe-resource-policies --query "resourcePolicies[?policyName=='frio-demo-trazas'].policyName"
  for prefijo in "${REGISTROS[@]}"; do
    listar "registros" logs describe-log-groups --log-group-name-prefix "$prefijo" --query 'logGroups[].logGroupName'
  done
}

de_la_cuenta() {
  local grupo
  listar "destino de trazas" xray get-trace-segment-destination --query "Destination=='CloudWatchLogs' && 'CloudWatchLogs (lo normal es XRay)' || ''"
  for grupo in "${REGISTROS_CUENTA[@]}"; do
    listar "registros de trazas" logs describe-log-groups --log-group-name-prefix "$grupo" --query "logGroups[?logGroupName=='$grupo'].logGroupName"
  done
  listar "administrador LF" lakeformation get-data-lake-settings --query "DataLakeSettings.DataLakeAdmins[?DataLakePrincipalIdentifier=='$QUIEN'].DataLakePrincipalIdentifier"
}

mostrar() {
  local proyecto cuenta
  echo; echo "Revisando AWS…"
  proyecto=$(del_proyecto); cuenta=$(de_la_cuenta)
  echo; echo "De FríoDemo:"; echo "${proyecto:-  nada}"
  echo; echo "Ajustes de toda la cuenta que la demo pudo cambiar:"; echo "${cuenta:-  nada}"
  [[ -z "$proyecto" ]]
}

confirmar() {
  local respuesta
  read -r -p "$1 Escribe si para continuar: " respuesta || true
  [[ "$respuesta" == "si" || "$respuesta" == "sí" ]]
}

identidad=$(aws sts get-caller-identity --query '[Account,Arn]' --output text) || { echo "No pude entrar a AWS con el perfil $AWS_PROFILE."; exit 1; }
read -r CUENTA QUIEN <<<"$identidad"
echo "Cuenta $CUENTA · región $AWS_REGION · perfil $AWS_PROFILE"

case "${1:-}" in
  --revisar) mostrar || true; exit 0 ;;
  "") ;;
  *) echo "Uso: ./scripts/destruir.sh [--revisar]"; exit 1 ;;
esac

if pgrep -f "sensores.py --stream" >/dev/null; then
  echo "Los sensores siguen enviando datos: ciérralos con q + Enter y repite."; exit 1
fi

echo; echo "== 1 de 3 · Lo que creó Terraform =="
terraform init -input=false >/dev/null
estado=$(terraform state list)
if [[ -n "$estado" ]]; then
  # No seguir si el estado es de otra cuenta o región.
  bucket=$(terraform output -raw entorno 2>/dev/null | sed -n 's/.*FRIO_BUCKET=\([^ ]*\).*/\1/p' || true)
  if [[ -n "$bucket" && "$bucket" != "frio-demo-data-$CUENTA-$AWS_REGION" ]]; then
    echo "El estado de Terraform es de otra cuenta o región ($bucket). No borré nada."; exit 1
  fi
  # Terraform lee este archivo incluso para borrar.
  [[ -f .build/agente.zip ]] || { mkdir -p .build; : > .build/agente.zip; }
  echo "Terraform mostrará la lista completa y pedirá escribir yes. Los datos del bucket no se pueden recuperar."
  terraform destroy
else
  echo "El estado está vacío: no hay nada que borrar con Terraform."
fi

echo; echo "== 2 de 3 · Registros que crea AWS por su cuenta =="
encontrados=""
for prefijo in "${REGISTROS[@]}"; do
  nuevos=$(grupos "$prefijo"); encontrados+="${nuevos:+$nuevos$'\n'}"
done
if [[ -z "$encontrados" ]]; then
  echo "No queda ninguno."
else
  printf '%s' "$encontrados" | sed 's/^/  /'
  if confirmar "¿Borro estos registros?"; then
    while IFS= read -r grupo <&3; do
      [[ -z "$grupo" ]] || { aws logs delete-log-group --log-group-name "$grupo"; echo "  borrado $grupo"; }
    done 3<<<"$encontrados"
  fi
fi

echo; echo "== 3 de 3 · Ajustes de toda la cuenta =="
echo "Si otro proyecto de esta cuenta los usa, responde no."
if [[ "$(aws xray get-trace-segment-destination --query Destination --output text)" == "CloudWatchLogs" ]]; then
  if confirmar "Transaction Search está activo. ¿Lo apago y devuelvo las trazas a X-Ray?"; then
    aws xray update-trace-segment-destination --destination XRay >/dev/null; echo "  listo"
  fi
fi
for nombre in "${REGISTROS_CUENTA[@]}"; do
  if grupos "$nombre" | grep -qxF "$nombre"; then
    if confirmar "$nombre guarda las trazas de TODA la cuenta. ¿Lo borro?"; then
      aws logs delete-log-group --log-group-name "$nombre"; echo "  borrado"
    fi
  fi
done
ajustes=$(aws lakeformation get-data-lake-settings --query DataLakeSettings --output json)
if nuevos=$(QUIEN="$QUIEN" python3 -c '
import json, os, sys
a = json.load(sys.stdin)
admins = a.get("DataLakeAdmins", [])
a["DataLakeAdmins"] = [x for x in admins if x["DataLakePrincipalIdentifier"] != os.environ["QUIEN"]]
print(json.dumps(a))
sys.exit(0 if len(a["DataLakeAdmins"]) < len(admins) else 3)' <<<"$ajustes"); then
  if confirmar "Eres administrador de Lake Formation ($QUIEN). ¿Te quito ese rol?"; then
    aws lakeformation put-data-lake-settings --data-lake-settings "$nuevos"; echo "  listo"
  fi
fi

if mostrar; then
  echo; echo "No queda nada de FríoDemo en AWS."
else
  echo; echo "Aún aparecen los elementos de arriba. La lista de AWS puede tardar unos minutos en actualizarse:"
  echo "espera y repite con --revisar. Si siguen, ejecuta otra vez este script."
fi
echo "La llave KMS queda programada para borrarse en 7 días y en ese plazo no se cobra. Las métricas de CloudWatch vencen solas."
