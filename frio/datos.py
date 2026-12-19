"""Datos sintéticos por capas: bronze -> silver (o cuarentena) -> gold.

  python -m frio.datos        regenera el lakehouse local con la fecha de hoy

Las tablas con datos personales se publican dos veces en gold: completa y ofuscada. El perfil decide cuál se lee.
"""
import csv
import random
import threading
from datetime import date, timedelta

from frio import nube
from frio.flota import RUTAS
from frio.lecturas import LOCAL

LAGO = LOCAL / "lakehouse"
DIAS_MANTENIMIENTO = 180
TURNO = threading.Lock()
VE_DATOS_PERSONALES = {"Cumplimiento"}
PERSONALES = {"dim_cliente", "dim_conductor"}
PRODUCTOS = {"PR-01": ("Pollo fresco", 5, 14), "PR-02": ("Leche fresca", 6, 5), "PR-03": ("Yogur", 8, 7),
             "PR-04": ("Queso fresco", 8, 24), "PR-05": ("Fruta cortada", 10, 12), "PR-06": ("Chocolate", 18, 30)}
PERSONAS = ["Rosa Quispe", "Luis Ramos", "Carmen Flores", "Jorge Huamán", "Ana Torres", "Pedro Rojas", "Lucía Vargas", "Miguel Castro", "Elena Díaz",
            "Raúl Mendoza", "Sofía Chávez", "Víctor Salas"]
CONDUCTORES = ["Mario Paredes", "Julia Cáceres", "Óscar Medina", "Teresa Luna", "Hugo Benites", "Daniel Soto"]
MODELOS = ["Hyundai HD65", "Isuzu NPR", "Hino 300"]
# Días atrás, minutos fuera de rango, temperatura máxima y causa
FALLAS = {"C-03": [(9, 6, 8.6, "Puerta abierta")], "C-05": [], "C-07": [(21, 12, 9.1, "Puerta abierta")], "C-09": [(14, 6, 8.4, "Puerta abierta")], "C-11": [],
          "C-12": [(24, 14, 9.0, "Equipo de frío"), (11, 22, 9.8, "Equipo de frío"), (3, 31, 10.4, "Equipo de frío")]}


def escribir(capa: str, tabla: str, filas: list[dict]) -> None:
    ruta = LAGO / capa / f"{tabla}.csv"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)


def leer(capa: str, tabla: str, rol: str = "Operaciones") -> list[dict]:
    """Con AWS consulta Athena con el rol del perfil; por defecto, el de menos permisos."""
    return nube.leer(tabla if capa == "gold" else f"{capa}_{tabla}", rol) if nube.activa() else leer_local(capa, tabla)


def leer_local(capa: str, tabla: str) -> list[dict]:
    """Regenera si los datos son de otro día. El candado evita leer a medias: el agente llama herramientas en paralelo."""
    ruta = LAGO / capa / f"{tabla}.csv"
    with TURNO:
        if not ruta.exists() or date.fromtimestamp(ruta.stat().st_mtime) != date.today():
            generar()
        with ruta.open(encoding="utf-8") as archivo:
            return list(csv.DictReader(archivo))


def leer_segun_perfil(tabla: str, rol: str) -> list[dict]:
    """Único acceso a tablas con datos personales. En AWS lo decide Lake Formation con la etiqueta "sensibilidad"."""
    return leer("gold", tabla, rol) if rol in VE_DATOS_PERSONALES else leer("gold", f"{tabla}_ofuscada")


def ofuscar(fila: dict) -> dict:
    """Deja lo mínimo para reconocer el registro. Es ofuscación, no anonimización: la tabla completa sigue existiendo."""
    reglas = {
        "nombre": lambda v: " ".join(p[0] + "•••" for p in v.split()),
        "dni": lambda v: "••••••" + v[-2:],
        "telefono": lambda v: "••• ••• " + v[-3:],
        "correo": lambda v: v[0] + "•••@" + v.split("@")[1],
    }
    return {c: reglas[c](v) if c in reglas else v for c, v in fila.items()}


def persona(clave: str, codigo: str, nombre: str, numero: int) -> dict:
    """DNI y teléfonos claramente ficticios; correos en un dominio reservado para ejemplos."""
    usuario = nombre.lower().split()[0].translate(str.maketrans("áéíóú", "aeiou"))
    return {clave: codigo, "nombre": nombre, "dni": f"{numero:08}", "telefono": f"900000{numero:03}", "correo": f"{usuario}{numero}@example.com"}


def motivo_rechazo(pedido: dict, clientes: set, camiones: set, vistos: set) -> str:
    """Contrato de datos del pedido. Vacío si cumple."""
    if pedido["pedido"] in vistos:
        return "pedido duplicado"
    if pedido["cliente_id"] not in clientes:
        return "cliente inexistente"
    if pedido["camion"] not in camiones:
        return "camión inexistente"
    if pedido["producto_id"] not in PRODUCTOS:
        return "producto inexistente"
    if int(pedido["cantidad"]) <= 0:
        return "cantidad no válida"
    return ""


def generar(hoy: date | None = None) -> dict:
    hoy, azar = hoy or date.today(), random.Random(12)
    clientes = [persona("cliente_id", f"CL-{i:03}", PERSONAS[(i + i // 12 * 5) % 12], i) for i in range(1, 37)]
    conductores = [persona("conductor_id", f"CO-{i:02}", nombre, 100 + i) for i, nombre in enumerate(CONDUCTORES, 1)]
    productos = [{"producto_id": k, "producto": n, "temp_max_c": t, "precio_soles": p} for k, (n, t, p) in PRODUCTOS.items()]
    camiones = [{"camion": c, "placa": f"FRA-{100 + int(c[2:])}", "modelo": MODELOS[i % 3], "capacidad_kg": (2500, 3500, 4500)[i % 3],
                 "ultimo_mantenimiento": (hoy - timedelta(days=214 if c == "C-12" else 35 + 20 * i)).isoformat()} for i, c in enumerate(RUTAS)]
    viajes = [{"viaje": f"V-{c[2:]}", "fecha": hoy.isoformat(), "camion": c, "conductor_id": conductores[i]["conductor_id"], "destino": RUTAS[c][0]}
              for i, c in enumerate(RUTAS)]
    excursiones = [{"fecha": (hoy - timedelta(days=d)).isoformat(), "camion": c, "minutos_fuera_rango": m, "temp_max_c": t, "causa": causa,
                    "valor_perdido_soles": m * 25} for c, fallas in FALLAS.items() for d, m, t, causa in fallas]
    pedidos = []
    for i in range(48):
        camion = list(RUTAS)[i % 6]
        pedidos.append({"pedido": f"PED-{1001 + i}", "cliente_id": clientes[i % 36]["cliente_id"], "camion": camion, "viaje": f"V-{camion[2:]}",
                        "producto_id": list(PRODUCTOS)[(i // 6 + i) % 6], "cantidad": azar.randint(10, 60),
                        "hora_prometida": f"{13 + i // 12}:{azar.choice(('00', '15', '30', '45'))}"})
    malos = [{**pedidos[0]}, {**pedidos[1], "pedido": "PED-1901", "cliente_id": "CL-999"}, {**pedidos[2], "pedido": "PED-1902", "camion": "C-99"},
             {**pedidos[3], "pedido": "PED-1903", "cantidad": -5}]
    for tabla, filas in {"clientes": clientes, "conductores": conductores, "productos": productos, "camiones": camiones, "viajes": viajes,
                         "excursiones": excursiones, "pedidos": pedidos + malos}.items():
        escribir("bronze", tabla, filas)

    validos, rechazados, vistos = [], [], set()
    for pedido in pedidos + malos:
        motivo = motivo_rechazo(pedido, {c["cliente_id"] for c in clientes}, {c["camion"] for c in camiones}, vistos)
        if motivo:
            rechazados.append({**pedido, "motivo": motivo})
        else:
            validos.append(pedido)
            vistos.add(pedido["pedido"])
    escribir("silver", "pedidos", validos)
    escribir("cuarentena", "pedidos", rechazados)

    for tabla, filas in {"dim_cliente": clientes, "dim_conductor": conductores}.items():
        escribir("gold", tabla, filas)
        escribir("gold", f"{tabla}_ofuscada", [ofuscar(f) for f in filas])
    escribir("gold", "dim_camion", camiones)
    escribir("gold", "dim_producto", productos)
    escribir("gold", "hecho_viaje", viajes)
    escribir("gold", "hecho_excursion", excursiones)
    escribir("gold", "pedidos_en_ruta", [
        {"pedido": p["pedido"], "camion": p["camion"], "viaje": p["viaje"], "destino": RUTAS[p["camion"]][0], "producto": PRODUCTOS[p["producto_id"]][0],
         "temp_max_c": PRODUCTOS[p["producto_id"]][1], "cantidad": p["cantidad"], "valor_soles": p["cantidad"] * PRODUCTOS[p["producto_id"]][2],
         "hora_prometida": p["hora_prometida"], "cliente_id": p["cliente_id"]} for p in validos])
    diario = []
    for atras in range(30, 0, -1):
        fecha, entregas = (hoy - timedelta(days=atras)).isoformat(), azar.randint(42, 56)
        fuera = sum(e["minutos_fuera_rango"] for e in excursiones if e["fecha"] == fecha)
        diario.append({"fecha": fecha, "entregas": entregas, "a_tiempo": entregas - azar.randint(1, 4) - fuera // 8, "minutos_fuera_rango": fuera,
                       "valor_perdido_soles": sum(e["valor_perdido_soles"] for e in excursiones if e["fecha"] == fecha)})
    escribir("gold", "operacion_diaria", diario)
    return {"bronze": len(pedidos + malos), "silver": len(validos), "cuarentena": len(rechazados)}


if __name__ == "__main__":
    print(generar())
