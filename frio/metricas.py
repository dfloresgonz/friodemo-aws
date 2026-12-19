"""Métricas del agente en CloudWatch con Embedded Metric Format: una línea de log que también crea métricas.

No se registra el texto de las preguntas ni de las respuestas: podrían traer datos personales.
"""
import json
import os
import sys
import threading
import time
import uuid

from frio import nube

ESPACIO = "FrioDemo/Agente"
GRUPO = os.environ.get("FRIO_LOG_AGENTE", "")
UNIDADES = {"CostoUSD": "None", "LatenciaMs": "Milliseconds", "LatenciaHerramientaMs": "Milliseconds", "RespuestaUtil": "Percent"}
_canales: list[str] = []
_candado = threading.Lock()


def documento(valores: dict, desglose: dict[str, list[str]] | None = None, **campos) -> dict:
    """Todas las métricas llevan su total; solo las de desglose se abren por dimensión, porque CloudWatch cobra cada combinación."""
    def directiva(dimensiones, nombres):
        return {"Namespace": ESPACIO, "Dimensions": [dimensiones], "Metrics": [{"Name": n, "Unit": UNIDADES.get(n, "Count")} for n in nombres]}

    directivas = [directiva([], valores)] + [directiva([d], [n for n in nombres if n in valores]) for d, nombres in (desglose or {}).items()]
    return {"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": directivas}, **campos, **valores}


def de_respuesta(traza: dict) -> list[dict]:
    pasos = traza["steps"]
    valores = {"Respuestas": 1, "TokensEntrada": traza["input_tokens"], "TokensSalida": traza["output_tokens"], "LatenciaMs": traza["latency_ms"],
               "LlamadasModelo": traza["model_calls"], "Bloqueadas": int(traza["guardrail_status"] == "bloqueado"), "ConAlterno": int(traza["fallback_used"]),
               "Correcciones": len(traza["corrections"]), "DesviosPropuestos": sum(p["herramienta"] == "proponer_desvio" and p["estado"] == "listo" for p in pasos)}
    if traza["estimated_cost_usd"] is not None:
        valores["CostoUSD"] = traza["estimated_cost_usd"]
    general = documento(valores, {"Perfil": ["Respuestas", "CostoUSD"], "Modelo": ["Respuestas", "CostoUSD"]}, tipo="respuesta", Perfil=traza["user_role"], Modelo=traza["model_id"].split(".")[-1].split(":")[0], trace_id=traza["trace_id"],
                        area=traza["cost_center"], corre_en=traza["runs_on"], guardrail=traza["guardrail_status"], herramientas=[p["herramienta"] for p in pasos],
                        fuentes=traza["sources_used"], motivos_correccion=traza["corrections"])
    por_paso = [documento({"UsosHerramienta": 1, "LatenciaHerramientaMs": p.get("ms", 0), "RechazosHerramienta": int(p["estado"] == "rechazado"), "ErroresHerramienta": int(p["estado"] == "error")},
                          {"Herramienta": ["UsosHerramienta", "LatenciaHerramientaMs"]}, tipo="herramienta", Herramienta=p["herramienta"], Perfil=traza["user_role"], trace_id=traza["trace_id"], estado=p["estado"],
                          motivo=p["fuente"] if p["estado"] == "rechazado" else "") for p in pasos]
    return [general, *por_paso]


def de_error(rol: str, error: BaseException) -> list[dict]:
    return [documento({"ErroresAgente": 1}, tipo="error", Perfil=rol, error=type(error).__name__)]


def de_valoracion(trace_id: str, util: bool) -> list[dict]:
    return [documento({"Valoraciones": 1, "Utiles": int(util), "RespuestaUtil": 100 * int(util)}, tipo="valoracion", trace_id=trace_id)]


def de_decision(camion: str, estado: str) -> list[dict]:
    return [documento({"DesviosAprobados": int(estado == "aprobado"), "DesviosRechazados": int(estado == "rechazado")}, tipo="decision", camion=camion, decision=estado)]


def publicar(documentos: list[dict]) -> threading.Thread | None:
    """En segundo plano: medir no debe demorar ni romper la respuesta."""
    if not GRUPO:
        return None
    hilo = threading.Thread(target=_enviar, args=(documentos,))
    hilo.start()
    return hilo


def _enviar(documentos: list[dict]) -> None:
    try:
        logs = nube.cliente("logs")
        with _candado:
            # El nombre se crea al primer envío: AgentCore copia la memoria del arranque entre sesiones y uno creado al importar se repetiría.
            if not _canales:
                canal = uuid.uuid4().hex[:12]
                logs.create_log_stream(logGroupName=GRUPO, logStreamName=canal)
                _canales.append(canal)
        logs.put_log_events(logGroupName=GRUPO, logStreamName=_canales[0],
                            logEvents=[{"timestamp": d["_aws"]["Timestamp"], "message": json.dumps(d, ensure_ascii=False)} for d in documentos])
    except Exception as error:
        print(f"No se pudieron publicar las métricas: {type(error).__name__}: {error}", file=sys.stderr)
