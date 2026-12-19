"""Lecturas recientes: API de AWS si hay PORTAL_API_URL; si no, el archivo de sensores.py --local."""
import json
import os
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
LOCAL = Path(os.environ.get("FRIO_LOCAL", RAIZ / ".local"))
ARCHIVO = LOCAL / "lecturas.jsonl"
VENTANA_S = 120


def recientes() -> list[dict]:
    url = os.environ.get("PORTAL_API_URL", "").rstrip("/")
    if url:
        import requests

        respuesta = requests.get(f"{url}/telemetria", headers={"x-demo-token": os.environ.get("PORTAL_TOKEN", "")}, timeout=4)
        respuesta.raise_for_status()
        return respuesta.json()["mensajes"]
    if not ARCHIVO.exists():
        return []
    lineas = ARCHIVO.read_text(encoding="utf-8").split("\n")[:-1]
    desde = (time.time() - VENTANA_S) * 1000
    mensajes = [json.loads(linea) for linea in lineas[-VENTANA_S * 3:] if linea]
    return [m for m in mensajes if m["ts_ms"] >= desde]
