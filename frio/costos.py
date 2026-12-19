"""FinOps del agente: costo estimado por respuesta a partir de la traza."""
import json

from frio.lecturas import LOCAL

TRAZAS = LOCAL / "trazas.jsonl"
VALORACIONES = LOCAL / "valoraciones.json"
# USD por millón de tokens (entrada, salida). API de precios de AWS, us-east-1, 16-dic-2026.
TARIFAS = {"us.amazon.nova-pro-v1:0": (0.80, 3.20), "us.amazon.nova-lite-v1:0": (0.06, 0.24)}
AREAS = {"Operaciones": "operaciones", "Cumplimiento": "cumplimiento"}


def costo_usd(modelo: str, entrada: int, salida: int) -> float | None:
    """None si no conocemos la tarifa: mejor sin dato que un costo inventado."""
    if modelo not in TARIFAS:
        return None
    por_entrada, por_salida = TARIFAS[modelo]
    return round((entrada * por_entrada + salida * por_salida) / 1_000_000, 6)


def guardar_traza(traza: dict) -> None:
    TRAZAS.parent.mkdir(parents=True, exist_ok=True)
    with TRAZAS.open("a", encoding="utf-8") as archivo:
        archivo.write(json.dumps(traza, ensure_ascii=False) + "\n")


def leer_trazas() -> list[dict]:
    if not TRAZAS.exists():
        return []
    valoraciones = leer_valoraciones()
    return [{**t, "util": valoraciones.get(t["trace_id"])} for t in map(json.loads, TRAZAS.read_text(encoding="utf-8").splitlines()) if "cost_center" in t]


def leer_valoraciones() -> dict:
    return json.loads(VALORACIONES.read_text(encoding="utf-8")) if VALORACIONES.exists() else {}


def valorar(trace_id: str, util: bool) -> None:
    valoraciones = {**leer_valoraciones(), trace_id: util}
    VALORACIONES.write_text(json.dumps(valoraciones), encoding="utf-8")


def resumen(trazas: list[dict]) -> dict:
    conocidas = [t for t in trazas if t["estimated_cost_usd"] is not None]
    total, utiles = sum(t["estimated_cost_usd"] for t in conocidas), sum(1 for t in trazas if t["util"])
    return {"respuestas": len(trazas), "costo_usd": total, "por_respuesta": total / len(conocidas) if conocidas else None,
            "utiles": utiles, "por_respuesta_util": total / utiles if utiles else None,
            "tokens_entrada": sum(t["input_tokens"] for t in trazas), "tokens_salida": sum(t["output_tokens"] for t in trazas),
            "segundos": sum(t["latency_ms"] for t in trazas) / len(trazas) / 1000 if trazas else None,
            "con_alterno": sum(1 for t in trazas if t["fallback_used"])}
