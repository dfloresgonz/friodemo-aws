"""Respaldo de KDG: simula los sensores de los camiones de FríoDemo.

  python sensores.py --local             escribe en un archivo, sin red (plan B)
  python sensores.py --stream NOMBRE     envía a Kinesis Data Streams

Con el programa corriendo:  f + Enter = sube C-12   n + Enter = normaliza   q + Enter = salir
"""
import argparse
import json
import os
import random
import select
import sys
import time
from pathlib import Path

ARCHIVO_LOCAL = Path(os.environ.get("FRIO_LOCAL", Path(__file__).resolve().parents[1] / ".local")) / "lecturas.jsonl"
NORMAL = {"C-03": 3.2, "C-05": 2.8, "C-07": 4.1, "C-09": 3.6, "C-11": 2.4, "C-12": 3.9}
TEMPERATURA_FALLA = 9.4
PASO_MAXIMO = 0.7


def siguiente(actual: dict, falla: bool) -> dict:
    """Acerca cada camión a su objetivo, con algo de ruido."""
    nuevo = {}
    for camion, base in NORMAL.items():
        objetivo = TEMPERATURA_FALLA if falla and camion == "C-12" else base
        paso = max(-PASO_MAXIMO, min(PASO_MAXIMO, objetivo - actual[camion]))
        nuevo[camion] = round(actual[camion] + paso + random.uniform(-0.08, 0.08), 1)
    return nuevo


def emisor(args):
    if args.local:
        ARCHIVO_LOCAL.parent.mkdir(exist_ok=True)
        ARCHIVO_LOCAL.write_text("", encoding="utf-8")

        def enviar(mensaje):
            with ARCHIVO_LOCAL.open("a", encoding="utf-8") as archivo:
                archivo.write(json.dumps({"ts_ms": int(time.time() * 1000), **mensaje}) + "\n")

        return enviar
    import boto3

    kinesis = boto3.client("kinesis", region_name=args.region)
    return lambda mensaje: kinesis.put_record(
        StreamName=args.stream, Data=json.dumps(mensaje).encode(), PartitionKey=mensaje["flota"]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    destino = parser.add_mutually_exclusive_group(required=True)
    destino.add_argument("--local", action="store_true")
    destino.add_argument("--stream")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--falla-en", type=float, help="segundos hasta la falla automática")
    parser.add_argument("--duracion", type=float, help="segundos hasta terminar")
    args = parser.parse_args()

    enviar, lecturas, falla, inicio = emisor(args), dict(NORMAL), False, time.time()
    teclado = sys.stdin.isatty()
    print("f = falla C-12 · n = normal · q = salir")
    while args.duracion is None or time.time() - inicio < args.duracion:
        if args.falla_en is not None and time.time() - inicio >= args.falla_en:
            falla, args.falla_en = True, None
        lecturas = siguiente(lecturas, falla)
        enviar({"flota": "LIMA", "camiones": {c: {"temp": t, "puerta": 0} for c, t in lecturas.items()}})
        print(f"\rC-12 {lecturas['C-12']:>4} °C  {'FALLA ' if falla else 'normal'}", end="", flush=True)
        if teclado and select.select([sys.stdin], [], [], 1)[0]:
            tecla = sys.stdin.readline().strip().lower()
            if tecla == "q":
                break
            falla = {"f": True, "n": False}.get(tecla, falla)
        elif not teclado:
            time.sleep(1)
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
