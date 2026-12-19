"""Cliente del agente: lo invoca en AgentCore Runtime y, si la nube no contesta, lo ejecuta en esta máquina."""
import json
import os
import sys
import threading
import time
import uuid

from frio import agente, costos, herramientas, metricas, nube

RUNTIME = os.environ.get("FRIO_RUNTIME", "")


class SinRuntime(Exception):
    """AgentCore no contestó. Distinto de que el agente haya fallado."""


def nueva_sesion() -> str:
    return f"frio-{uuid.uuid4().hex}"


def nueva_traza() -> str:
    """Identificador de la traza en CloudWatch. Lo elige el portal para poder mostrarlo; empieza con la hora, como pide X-Ray."""
    return f"{int(time.time()):08x}{os.urandom(12).hex()}"


def cliente():
    """Uno por pregunta: una conexión guardada puede estar cerrada después de una pausa larga."""
    from botocore.config import Config

    # Sin reintentos: repetir una pregunta podría repetir una acción.
    with nube._candado:
        return nube.sesion().client("bedrock-agentcore", config=Config(connect_timeout=4, read_timeout=75, retries={"total_max_attempts": 1}))


def invocar(sesion: str, traza_aws: str = "", **carga):
    """Entrega los eventos del agente a medida que ocurren."""
    from botocore.exceptions import BotoCoreError, ClientError, HTTPClientError
    from urllib3.exceptions import HTTPError

    extra = {"traceParent": f"00-{traza_aws}-{os.urandom(8).hex()}-01"} if traza_aws else {}
    try:
        r = cliente().invoke_agent_runtime(agentRuntimeArn=RUNTIME, runtimeSessionId=sesion, payload=json.dumps(carga), contentType="application/json", accept="text/event-stream", **extra)
        for linea in r["response"].iter_lines(chunk_size=1):  # De a uno, para mostrar cada paso apenas llega.
            if linea.startswith(b"data: "):
                evento = json.loads(linea[6:])
                if "tipo" not in evento:
                    raise SinRuntime(str(evento)[:200])
                yield evento
    except (BotoCoreError, ClientError, HTTPClientError, HTTPError) as error:
        raise SinRuntime(f"{type(error).__name__}: {error}") from error


def responder(pregunta: str, rol: str, historial: list, sesion: str, al_paso=lambda p: None, al_reiniciar=lambda: None) -> dict:
    if not RUNTIME:
        return agente.responder(pregunta, rol, historial, al_paso=al_paso)
    traza_aws = nueva_traza()
    try:
        for evento in invocar(sesion, traza_aws, accion="preguntar", pregunta=pregunta, rol=rol, caida=agente.FORZAR_RESPALDO.exists()):
            if evento["tipo"] == "paso":
                al_paso(evento["paso"])
            elif evento["tipo"] == "error":
                raise RuntimeError(f"El agente falló: {evento['error']}")
            elif evento["tipo"] == "fin":
                evento["traza"]["traza_aws"] = traza_aws
                costos.guardar_traza(evento["traza"])
                if evento["propuestas"]:
                    herramientas.guardar_propuestas({**herramientas.leer_propuestas(), **evento["propuestas"]})
                texto = [{"role": r, "content": [{"text": t}]} for r, t in (("user", pregunta), ("assistant", evento["respuesta"]))]
                return {**evento, "historial": historial + texto}  # Copia mínima por si hay que seguir en esta máquina.
        raise SinRuntime("la respuesta llegó incompleta")
    except SinRuntime as error:
        print(f"AgentCore no respondió, sigo en esta máquina: {error}", file=sys.stderr)
        al_reiniciar()
        return agente.responder(pregunta, rol, historial, al_paso=al_paso)


def avisar(sesion: str, accion: str, **datos) -> None:
    """Calentar la sesión o registrar una valoración o decisión, sin hacer esperar a la pantalla."""
    def enviar():
        try:
            list(invocar(sesion, accion=accion, **datos))
        except SinRuntime as error:
            print(f"No se pudo avisar a AgentCore ({accion}): {error}", file=sys.stderr)

    if RUNTIME:
        threading.Thread(target=enviar, daemon=True).start()
    elif accion == "valorar":
        metricas.publicar(metricas.de_valoracion(**datos))
    elif accion == "decidir":
        metricas.publicar(metricas.de_decision(**datos))


if __name__ == "__main__":
    conversacion = nueva_sesion()
    for texto in sys.argv[1:]:
        salida = responder(texto, os.environ.get("ROL", "Operaciones"), [], conversacion, al_paso=lambda p: print("·", p["herramienta"], p["estado"], p["fuente"]))
        print("\n" + salida["respuesta"] + "\n\n" + json.dumps({k: v for k, v in salida["traza"].items() if k != "steps"}, ensure_ascii=False))
