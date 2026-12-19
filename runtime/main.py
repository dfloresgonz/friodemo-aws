"""Entrada del agente en Bedrock AgentCore Runtime. Cada conversación corre en su propia microVM.

El perfil lo envía el portal, que es el único con permiso de IAM para invocar; el modelo no puede cambiarlo.
"""
import queue
import threading

import strands.models  # noqa: F401  Se importa al arrancar para que la primera pregunta no lo espere.
from bedrock_agentcore import BedrockAgentCoreApp

from frio import agente, herramientas, metricas, nube

MAX_PREGUNTA = 2000
app = BedrockAgentCoreApp()
conversacion = {"rol": None, "historial": []}
turno = threading.Lock()
threading.Thread(target=nube.precalentar, daemon=True).start()


def propuestas_de(traza: dict) -> dict:
    """Solo los desvíos propuestos en esta respuesta."""
    camiones = {herramientas.validar_camion(p["entrada"]["camion"]) for p in traza["steps"] if p["herramienta"] == "proponer_desvio" and p["estado"] == "listo"}
    return {c: p for c, p in herramientas.leer_propuestas().items() if c in camiones}


def trabajar(carga: dict, salida: queue.Queue) -> None:
    rol, pregunta = carga.get("rol"), str(carga.get("pregunta", "")).strip()
    try:
        if rol not in herramientas.PERMISOS or not 0 < len(pregunta) <= MAX_PREGUNTA:
            raise ValueError("pregunta o perfil no válido")
        with turno:
            if conversacion["rol"] != rol:  # Nada pasa de un perfil a otro.
                conversacion.update(rol=rol, historial=[])
            r = agente.responder(pregunta, rol, conversacion["historial"], al_paso=lambda p: salida.put({"tipo": "paso", "paso": dict(p)}), caida=bool(carga.get("caida")))
            conversacion["historial"] = r["historial"]
        salida.put({"tipo": "fin", "respuesta": r["respuesta"], "tablas": r["tablas"], "traza": r["traza"], "propuestas": propuestas_de(r["traza"])})
    except Exception as error:
        app.logger.exception("Falló la respuesta")
        salida.put({"tipo": "error", "error": type(error).__name__})


@app.entrypoint
def invocar(carga: dict):
    accion = carga.get("accion", "preguntar")
    if accion == "preguntar":
        salida = queue.Queue()
        threading.Thread(target=trabajar, args=(carga, salida), daemon=True).start()
        while True:
            evento = salida.get()
            yield evento
            if evento["tipo"] != "paso":
                return
    if accion == "calentar":
        nube.precalentar()
    elif accion == "valorar":
        metricas.publicar(metricas.de_valoracion(str(carga["trace_id"])[:40], bool(carga["util"])))
    elif accion == "decidir":
        metricas.publicar(metricas.de_decision(herramientas.validar_camion(carga["camion"]), str(carga["estado"])[:20]))
    yield {"tipo": "listo"}


if __name__ == "__main__":
    app.run()
