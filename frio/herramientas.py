"""Herramientas del agente. Cada una devuelve sus datos y la fuente de donde salieron."""
import json
import re
import time
import unicodedata
from collections import Counter
from datetime import date

from frio import datos, flota, lecturas

PROPUESTAS = lecturas.LOCAL / "propuestas.json"
CONSULTAS = {"estado_flota", "estado_camion", "ficha_camion", "historial_camion", "pedidos_en_riesgo", "buscar_procedimiento", "contacto_clientes"}
PERMISOS = {"Operaciones": CONSULTAS | {"proponer_desvio"}, "Cumplimiento": CONSULTAS}


def validar_camion(camion: str) -> str:
    numero = re.search(r"\d+", camion)
    codigo = f"C-{int(numero.group()):02}" if numero else camion
    if codigo not in flota.RUTAS:
        raise ValueError(f"Ese camión no existe. Camiones: {', '.join(flota.RUTAS)}")
    return codigo


def estado_camion(camion: str) -> dict:
    camion = validar_camion(camion)
    mensajes = [m for m in lecturas.recientes() if camion in m["camiones"]]
    if not mensajes:
        raise ValueError("No hay lecturas recientes de ese camión")
    ultimo = mensajes[-1]
    temperaturas = [float(m["camiones"][camion]["temp"]) for m in mensajes]
    punto = flota.posicion(camion, ultimo["ts_ms"] / 1000)
    seguidas = next((i for i, t in enumerate(reversed(temperaturas)) if t <= flota.LIMITE_C), len(temperaturas))
    return {"camion": camion, "temperatura_c": temperaturas[-1], "limite_c": flota.LIMITE_C, "lecturas_seguidas_sobre_limite": seguidas,
            "puerta_abierta": bool(ultimo["camiones"][camion].get("puerta")), "antiguedad_s": round(time.time() - ultimo["ts_ms"] / 1000),
            "destino": flota.RUTAS[camion][0], "centro_frio_mas_cercano": flota.centro_mas_cercano(punto),
            "fuente": "Ahora · sensores del camión"}


def estado_flota() -> dict:
    mensajes = lecturas.recientes()
    if not mensajes:
        raise ValueError("No hay lecturas recientes de la flota")
    camiones = [{"camion": c, "temperatura_c": float(v["temp"]), "sobre_limite": float(v["temp"]) > flota.LIMITE_C}
                for c, v in mensajes[-1]["camiones"].items() if c in flota.RUTAS]
    problemas = [c["camion"] for c in camiones if c["sobre_limite"]]
    return {"limite_c": flota.LIMITE_C, "con_problemas": problemas, "detalle": [estado_camion(c) for c in problemas], "camiones": camiones,
            "fuente": "Ahora · sensores de la flota"}


def pedidos_en_riesgo(camion: str, temperatura_c: float) -> dict:
    camion = validar_camion(camion)
    filas = [f for f in datos.leer("gold", "pedidos_en_ruta") if f["camion"] == camion]
    columnas = ("pedido", "producto", "temp_max_c", "cantidad", "valor_soles", "hora_prometida", "cliente_id")
    riesgo = [{c: f[c] for c in columnas} for f in filas if float(temperatura_c) > float(f["temp_max_c"])]
    return {"camion": camion, "temperatura_consultada_c": temperatura_c, "cantidad_en_riesgo": len(riesgo), "cantidad_sin_riesgo": len(filas) - len(riesgo), "en_riesgo": riesgo,
            "valor_en_riesgo_soles": sum(int(f["valor_soles"]) for f in riesgo), "fuente": "Gold · pedidos_en_ruta"}


def contacto_clientes(camion: str, rol: str) -> dict:
    """Misma consulta para todos; el perfil decide si llega completa u ofuscada."""
    camion = validar_camion(camion)
    clientes = {c["cliente_id"]: c for c in datos.leer_segun_perfil("dim_cliente", rol)}
    filas = [f for f in datos.leer("gold", "pedidos_en_ruta") if f["camion"] == camion]
    return {"camion": camion, "contactos": [{"pedido": f["pedido"], **clientes[f["cliente_id"]]} for f in filas], **privacidad("dim_cliente", rol)}


def privacidad(tabla: str, rol: str) -> dict:
    completa = rol in datos.VE_DATOS_PERSONALES
    return {"datos_personales": "completos" if completa else "ofuscados por permisos del perfil", "fuente": f"Gold · {tabla}{'' if completa else '_ofuscada'}"}


def estado_mantenimiento(dias: int) -> str:
    """En palabras, para que el modelo no confunda los días desde el último con los días de atraso."""
    atraso = dias - datos.DIAS_MANTENIMIENTO
    return f"vencido: tocaba hacerlo hace {atraso} días" if atraso > 0 else f"al día: toca en {-atraso} días"


def ficha_camion(camion: str, rol: str) -> dict:
    camion = validar_camion(camion)
    ficha = next(f for f in datos.leer("gold", "dim_camion") if f["camion"] == camion)
    viaje = next(v for v in datos.leer("gold", "hecho_viaje") if v["camion"] == camion)
    conductor = next(c for c in datos.leer_segun_perfil("dim_conductor", rol) if c["conductor_id"] == viaje["conductor_id"])
    dias = (date.today() - date.fromisoformat(ficha["ultimo_mantenimiento"])).days
    conductor = {c: conductor[c] for c in ("nombre", "telefono")}  # Lo mínimo para llamarlo; el DNI no hace falta aquí.
    marca = privacidad("dim_conductor", rol)
    return {**ficha, "mantenimiento": estado_mantenimiento(dias), "destino_hoy": viaje["destino"],
            "conductor_hoy": conductor, "datos_personales": marca["datos_personales"], "fuente": "Gold · dim_camion, " + marca["fuente"].split(" · ")[1]}


def historial_camion(camion: str) -> dict:
    camion = validar_camion(camion)
    fallas = [f for f in datos.leer("gold", "hecho_excursion") if f["camion"] == camion]
    causas = Counter(f["causa"] for f in fallas)
    return {"camion": camion, "periodo": "últimos 30 días, sin contar hoy", "cantidad_de_fallas": len(fallas), "minutos_fuera_rango": sum(int(f["minutos_fuera_rango"]) for f in fallas),
            "fallas_repetidas": len(fallas) >= 2,
            "causa_mas_frecuente": causas.most_common(1)[0][0] if causas else None, "fallas": fallas, "fuente": "Gold · hecho_excursion"}


def palabras(texto: str) -> set[str]:
    plano = unicodedata.normalize("NFD", texto.lower()).encode("ascii", "ignore").decode()
    return {p.rstrip("s") for p in re.findall(r"[a-z0-9]{4,}", plano)}


def buscar_procedimiento(consulta: str) -> dict:
    """Búsqueda local por palabras; en AWS la reemplaza Knowledge Base."""
    buscadas, fragmentos = palabras(consulta), []
    for archivo in sorted((lecturas.RAIZ / "documentos").glob("*.md")):
        cabecera, *secciones = archivo.read_text(encoding="utf-8").split("\n## ")
        titulo = cabecera.splitlines()[0].lstrip("# ")
        version = re.search(r"Versión (\d+)", cabecera).group(1)
        for seccion in secciones:
            puntos = 2 * len(buscadas & palabras(titulo + " " + seccion.splitlines()[0])) + len(buscadas & palabras(seccion))
            if puntos:
                fragmentos.append((puntos, {"documento": titulo, "version": version, "seccion": seccion.splitlines()[0], "texto": " ".join(seccion.splitlines()[1:]).strip()}))
    mejores = [f for _, f in sorted(fragmentos, key=lambda x: -x[0])[:4]]
    citas = sorted({f"{f['documento'].split()[0]} v{f['version']}" for f in mejores})
    return {"fragmentos": mejores, "fuente": "Documentos · " + (", ".join(citas) or "sin resultados")}


def proponer_desvio(camion: str, centro_frio: str, motivo: str) -> dict:
    camion = validar_camion(camion)
    if centro_frio not in flota.CENTROS_FRIO:
        raise ValueError(f"Centro de frío no válido. Opciones: {', '.join(flota.CENTROS_FRIO)}")
    propuestas = leer_propuestas()
    propuestas[camion] = {"camion": camion, "centro_frio": centro_frio, "motivo": motivo[:300], "estado": "pendiente"}
    guardar_propuestas(propuestas)
    return {**propuestas[camion], "nota": "Falta la aprobación de una persona. El camión todavía no cambia de ruta.", "fuente": "Acción · propuesta de desvío"}


def leer_propuestas() -> dict:
    return json.loads(PROPUESTAS.read_text(encoding="utf-8")) if PROPUESTAS.exists() else {}


def guardar_propuestas(propuestas: dict) -> None:
    PROPUESTAS.parent.mkdir(exist_ok=True)
    PROPUESTAS.write_text(json.dumps(propuestas, ensure_ascii=False), encoding="utf-8")


def resolver_propuesta(camion: str, estado: str) -> None:
    propuestas = leer_propuestas()
    propuestas[camion]["estado"] = estado
    guardar_propuestas(propuestas)
