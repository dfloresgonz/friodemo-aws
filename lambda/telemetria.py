"""Telemetría de FríoDemo: Kinesis -> DynamoDB (consumidor) y DynamoDB -> portal (API)."""
import base64
import hmac
import json
import os
import re
import time
from decimal import Decimal

FLOTA = "LIMA"
VENTANA_S = 120
MAX_MENSAJES = 300
RETENCION_S = 3600
CAMION = re.compile(r"C-(03|05|07|09|11|12)")
ESPACIO, LIMITE_C = "FrioDemo/Flota", 8
RANGO_VALIDO = (Decimal("-40"), Decimal("60"))


def tabla():
    import boto3

    return boto3.resource("dynamodb").Table(os.environ["TABLA"])


def a_item(registro: dict) -> dict:
    """Valida un mensaje de la flota y lo convierte en item. Lanza ValueError si no sirve."""
    kinesis = registro["kinesis"]
    mensaje = json.loads(base64.b64decode(kinesis["data"]), parse_float=Decimal, parse_int=Decimal)
    if not isinstance(mensaje, dict) or not isinstance(mensaje.get("camiones"), dict) or not mensaje["camiones"]:
        raise ValueError("mensaje sin camiones")
    for camion, lectura in mensaje["camiones"].items():
        temperatura = lectura.get("temp") if isinstance(lectura, dict) else None
        if not isinstance(temperatura, Decimal) or not RANGO_VALIDO[0] <= temperatura <= RANGO_VALIDO[1]:
            raise ValueError(f"temperatura invalida en {camion}")
        if lectura.get("puerta") not in (0, 1):
            raise ValueError(f"puerta invalida en {camion}")
    llegada = kinesis["approximateArrivalTimestamp"]
    return {
        "flota": FLOTA,
        "orden": f"{int(llegada * 1000):013d}#{kinesis['sequenceNumber']}",
        "camiones": mensaje["camiones"],
        "expira": int(llegada) + RETENCION_S,
    }


def metrica(valores: dict, **dimensiones) -> None:
    """Embedded Metric Format: la línea de log también crea métricas, con detalle de un segundo."""
    nombres = [{"Name": n, "StorageResolution": 1} for n in valores]
    directiva = {"Namespace": ESPACIO, "Dimensions": [list(dimensiones)], "Metrics": nombres}
    print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [directiva]}, **dimensiones, **valores}))


def medir(items: list[dict], rechazados: int) -> None:
    temperaturas = {}
    for item in items:
        for camion, lectura in item["camiones"].items():
            temperaturas.setdefault(camion, []).append(float(lectura["temp"]))
    for camion, valores in temperaturas.items():
        if CAMION.fullmatch(camion):  # Un código inventado no debe crear métricas nuevas.
            metrica({"TemperaturaC": valores[-100:]}, Camion=camion)
    totales = {"LecturasAceptadas": len(items), "LecturasRechazadas": rechazados}
    if items:
        totales["CamionesSobreLimite"] = sum(v[-1] > LIMITE_C for v in temperaturas.values())
        totales["TemperaturaMaximaC"] = max(v[-1] for v in temperaturas.values())
        totales["DemoraSegundos"] = round(time.time() - int(items[0]["orden"][:13]) / 1000, 3)
    metrica(totales)


def consumir(evento, _contexto):
    aceptados, rechazados = [], 0
    with tabla().batch_writer(overwrite_by_pkeys=["flota", "orden"]) as lote:
        for registro in evento["Records"]:
            try:
                item = a_item(registro)
            except (ValueError, KeyError) as error:
                rechazados += 1
                print(json.dumps({"evento": "lectura_rechazada", "motivo": str(error)}))
                continue
            lote.put_item(Item=item)
            aceptados.append(item)
    medir(aceptados, rechazados)


def responder(codigo: int, cuerpo: dict) -> dict:
    return {
        "statusCode": codigo,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(cuerpo, default=float),
    }


def api(evento, _contexto):
    token = (evento.get("headers") or {}).get("x-demo-token", "")
    if not hmac.compare_digest(token.encode(), os.environ["DEMO_TOKEN"].encode()):
        return responder(401, {"error": "no autorizado"})
    from boto3.dynamodb.conditions import Key

    desde = f"{int((time.time() - VENTANA_S) * 1000):013d}"
    items = tabla().query(
        KeyConditionExpression=Key("flota").eq(FLOTA) & Key("orden").gte(desde),
        ScanIndexForward=False,
        Limit=MAX_MENSAJES,
    )["Items"]
    mensajes = [{"ts_ms": int(i["orden"].split("#")[0]), "camiones": i["camiones"]} for i in reversed(items)]
    return responder(200, {"mensajes": mensajes})
