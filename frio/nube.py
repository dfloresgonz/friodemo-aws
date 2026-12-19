"""Lakehouse en AWS: carga las tablas Iceberg y las consulta con el rol de cada perfil.

  python -m frio.nube cargar     genera los datos de hoy y los publica
  python -m frio.nube probar     comprueba qué puede y qué no puede ver cada perfil
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from frio.lecturas import RAIZ

BASE = os.environ.get("FRIO_BASE", "")
BUCKET = os.environ.get("FRIO_BUCKET", "")
ROLES = {"Operaciones": os.environ.get("FRIO_ROL_OPERACIONES", ""), "Cumplimiento": os.environ.get("FRIO_ROL_CUMPLIMIENTO", ""),
         "Agente": os.environ.get("FRIO_ROL_AGENTE", "")}
TABLAS = json.loads((RAIZ / "tablas.json").read_text(encoding="utf-8"))
CACHE_S = 7200
_cache, _candados, _candado = {}, {}, threading.Lock()


class AccesoDenegado(Exception):
    pass


def activa() -> bool:
    return bool(BASE)


@lru_cache
def sesion(perfil: str = ""):
    """Sesión con credenciales temporales del rol, que se renuevan solas. Sin perfil, usa las del usuario."""
    import boto3
    from botocore.credentials import DeferredRefreshableCredentials
    from botocore.session import get_session

    region = os.environ.get("AWS_REGION", "us-east-1")
    if not perfil:
        return boto3.Session(region_name=region)
    sts = boto3.client("sts", region_name=region)

    def renovar():
        c = sts.assume_role(RoleArn=ROLES[perfil], RoleSessionName=f"frio-{perfil.lower()}")["Credentials"]
        return {"access_key": c["AccessKeyId"], "secret_key": c["SecretAccessKey"], "token": c["SessionToken"], "expiry_time": c["Expiration"].isoformat()}

    base = get_session()
    base._credentials = DeferredRefreshableCredentials(refresh_using=renovar, method="sts-assume-role")
    return boto3.Session(botocore_session=base, region_name=region)


@lru_cache
def cliente(servicio: str, perfil: str = ""):
    with _candado:
        return sesion(perfil).client(servicio)


def consultar(sql: str, perfil: str = "") -> list[dict]:
    athena, grupo = cliente("athena", perfil), f"frio-demo-{perfil.lower() or 'carga'}"
    qid = athena.start_query_execution(QueryString=sql, QueryExecutionContext={"Database": BASE}, WorkGroup=grupo)["QueryExecutionId"]
    while True:
        estado = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if estado["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.25)
    if estado["State"] != "SUCCEEDED":
        motivo = estado.get("StateChangeReason", estado["State"])
        sin_permiso = any(t in motivo for t in ("Insufficient permissions", "AccessDenied", "not authorized", "cannot be resolved", "does not exist", "Insufficient Lake Formation"))
        raise (AccesoDenegado if sin_permiso else RuntimeError)(motivo)
    filas = [[c.get("VarCharValue", "") for c in f["Data"]] for p in athena.get_paginator("get_query_results").paginate(QueryExecutionId=qid) for f in p["ResultSet"]["Rows"]]
    return [dict(zip(filas[0], f)) for f in filas[1:]] if filas else []


def leer(tabla: str, perfil: str) -> list[dict]:
    """Lee una tabla con el rol del perfil. La caché es por perfil, para no pasar datos de uno a otro."""
    clave = (perfil, tabla)
    with _candado:
        candado = _candados.setdefault(clave, threading.Lock())
    with candado:
        if clave not in _cache or time.time() - _cache[clave][0] > CACHE_S:
            _cache[clave] = (time.time(), consultar(f'SELECT {", ".join(TABLAS[tabla])} FROM "{tabla}"', perfil))
        return [dict(f) for f in _cache[clave][1]]


def precalentar() -> None:
    """Llena la caché en segundo plano para que la primera respuesta no espere a Athena."""
    from frio import datos

    pares = [(t, "Operaciones") for t in TABLAS if t not in datos.PERSONALES] + [(t, "Cumplimiento") for t in datos.PERSONALES]
    with ThreadPoolExecutor(6) as grupo:
        list(grupo.map(lambda p: leer(*p), pares))


def literal(valor: str, tipo: str) -> str:
    return "'" + str(valor).replace("'", "''") + "'" if tipo == "string" else str({"int": int, "double": float}[tipo](valor))


def cargar() -> None:
    from frio import datos

    print("Datos generados:", datos.generar())
    s3 = cliente("s3")
    for ruta in sorted((datos.LAGO / "bronze").glob("*.csv")):
        s3.upload_file(str(ruta), BUCKET, f"bronze/{ruta.stem}/fecha={time.strftime('%Y-%m-%d')}/{ruta.name}")

    def publicar(tabla: str) -> str:
        capa, nombre = tabla.split("_", 1) if tabla.startswith(("silver_", "cuarentena_")) else ("gold", tabla)
        columnas, filas = TABLAS[tabla], datos.leer_local(capa, nombre)
        valores = ", ".join("(" + ", ".join(literal(f[c], t) for c, t in columnas.items()) + ")" for f in filas)
        consultar(f'DELETE FROM "{tabla}"')
        consultar(f'INSERT INTO "{tabla}" ({", ".join(columnas)}) VALUES {valores}')
        total = consultar(f'SELECT count(*) AS n FROM "{tabla}"')[0]["n"]
        if int(total) != len(filas):
            raise RuntimeError(f"{tabla}: se esperaban {len(filas)} filas y hay {total}")
        return f"{tabla}: {total} filas"

    with ThreadPoolExecutor(4) as grupo:
        print("\n".join(grupo.map(publicar, TABLAS)))


def probar() -> bool:
    """Los permisos los decide Lake Formation, no este código: aquí solo se intenta leer."""
    bien = True
    for perfil, tabla, debe in [("Operaciones", "dim_cliente_ofuscada", True), ("Operaciones", "dim_cliente", False), ("Operaciones", "dim_conductor", False),
                                ("Cumplimiento", "dim_cliente", True), ("Cumplimiento", "dim_conductor", True)]:
        try:
            resultado, puede = consultar(f'SELECT nombre, dni, telefono, correo FROM "{tabla}" LIMIT 1', perfil)[0], True
        except AccesoDenegado as error:
            resultado, puede = str(error)[:150], False
        bien &= puede == debe
        print("OK   " if puede == debe else "FALLA", perfil, "→", tabla, "→", resultado)
    from botocore.exceptions import ClientError

    for perfil, prefijo in [("Operaciones", "lakehouse/dim_cliente/"), ("Operaciones", "bronze/clientes/"), ("Operaciones", "athena-results/cumplimiento/"), ("Cumplimiento", "lakehouse/dim_cliente/")]:
        llave = next((o["Key"] for o in cliente("s3").list_objects_v2(Bucket=BUCKET, Prefix=prefijo).get("Contents", [])), None)
        if not llave:
            print("SIN ARCHIVO", prefijo)
            bien = False
            continue
        try:
            cliente("s3", perfil).get_object(Bucket=BUCKET, Key=llave)["Body"].read(1)
            bien, texto = False, "FALLA: pudo leer el archivo"
        except ClientError as error:
            texto = "OK    bloqueado: " + error.response["Error"]["Code"]
        print(texto, "·", perfil, "directo a S3 →", prefijo)
    return bien


if __name__ == "__main__":
    if not activa():
        sys.exit("Falta el entorno: source <(cd infra && terraform output -raw entorno)")
    if sys.argv[1:] == ["cargar"]:
        cargar()
    elif sys.argv[1:] == ["probar"]:
        sys.exit(0 if probar() else 1)
    else:
        sys.exit(__doc__)
