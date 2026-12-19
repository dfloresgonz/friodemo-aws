#!/bin/bash
# Demo en AWS, sin tener que acordarse del source.
#   ./scripts/demo.sh cargar     una vez el día de la charla (unos 30 s)
#   ./scripts/demo.sh sensores   terminal 1, se queda abierta: f = falla, n = normal, q = salir
#   ./scripts/demo.sh portal     terminal 2, se queda abierta
set -euo pipefail
cd "$(dirname "$0")/.."

entorno=$(cd infra && terraform output -raw entorno) || { echo "No pude leer la configuración de Terraform."; exit 1; }
eval "$entorno"
: "${PORTAL_API_URL:?falta la configuración de AWS}" "${FRIO_RUNTIME:?falta la configuración de AWS}"

case "${1:-}" in
  cargar)
    echo "Cargando los datos de hoy. Tarda unos 30 segundos…"
    .venv/bin/python -m frio.nube cargar
    echo "Listo. Si el portal estaba abierto, reinícialo."
    ;;
  sensores)
    if pgrep -f "sensores.py --stream" >/dev/null; then
      echo "Ya hay sensores encendidos. Con dos a la vez, el normal tapa la falla: cierra el otro con q."; exit 1
    fi
    exec .venv/bin/python scripts/sensores.py --stream frio-demo-sensors-stream
    ;;
  portal)
    if lsof -nP -iTCP:8501 -sTCP:LISTEN >/dev/null 2>&1; then
      echo "Ya hay un portal abierto en http://localhost:8501. Ciérralo con Ctrl+C en su terminal y repite."; exit 1
    fi
    .venv/bin/python - <<'PY'
import time
from datetime import date

from frio import datos, lecturas

archivos = list((datos.LAGO / "bronze").glob("*.csv"))
if not archivos or date.fromtimestamp(max(a.stat().st_mtime for a in archivos)) != date.today():
    print("AVISO  Los datos no son de hoy: ejecuta ./scripts/demo.sh cargar y vuelve a abrir el portal.")
else:
    print("OK     Datos cargados hoy")
try:
    recientes = [m for m in lecturas.recientes() if m["ts_ms"] > (time.time() - 15) * 1000]
    print("OK     Llegan lecturas de los sensores" if recientes else "AVISO  No llegan lecturas: ejecuta ./scripts/demo.sh sensores en otra terminal.")
except Exception as error:
    print(f"AVISO  No pude leer la API de AWS ({type(error).__name__}): revisa el internet.")
PY
    cd portal
    exec ../.venv/bin/streamlit run app.py
    ;;
  *)
    echo "Uso: ./scripts/demo.sh cargar | sensores | portal"; exit 1
    ;;
esac
