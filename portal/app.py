"""Portal de FríoDemo: flota en vivo, vista gerencial y agente operativo.

Con PORTAL_API_URL y PORTAL_TOKEN lee la telemetría de AWS. Sin ellas, usa el archivo de sensores.py --local.
"""
import html
import sys
import threading
import time
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from frio import costos, datos, flota, herramientas, lecturas, nube, remoto  # noqa: E402

SIN_SENAL_S = 15
ROJO, AZUL = "#b3261e", "#0b6e8a"
ROLES = {"Operaciones": "Jefatura de Operaciones", "Cumplimiento": "Gerencia de Cumplimiento"}
PASOS = {"estado_flota": "Revisar la flota", "estado_camion": "Revisar el camión", "ficha_camion": "Ver ficha y conductor",
         "historial_camion": "Revisar historial de fallas", "pedidos_en_riesgo": "Buscar pedidos en riesgo", "buscar_procedimiento": "Consultar procedimientos",
         "proponer_desvio": "Proponer desvío", "contacto_clientes": "Consultar contacto de clientes"}
ICONOS = {"listo": "✅", "en curso": "⏳", "rechazado": "⛔", "error": "⚠️"}
ESTILO = """
<style>
[data-testid="stDecoration"], [data-testid="stToolbar"], [data-testid="stHeader"], footer {display: none;}
.block-container {padding: 1.2rem 2rem; max-width: 1700px;}
[data-testid="stElementContainer"], [data-stale="true"] {opacity: 1 !important; transition: none !important;}
.aviso {border-radius: 10px; padding: .8rem 1.1rem; font-size: 1.25rem; margin-bottom: .6rem;}
.aviso.ok {background: #e6f4ee; color: #12573a;}
.aviso.alerta {background: #b3261e; color: #fff; font-weight: 600;}
.aviso.sin {background: #eceff1; color: #37474f;}
.camiones {display: grid; grid-template-columns: repeat(6, 1fr); gap: .6rem; margin: .2rem 0 .6rem;}
.camion {border-radius: 10px; padding: .6rem .8rem; background: #f3f7f9; border: 2px solid transparent;}
.camion b {display: block; font-size: 1.6rem; line-height: 1.2; font-variant-numeric: tabular-nums; white-space: nowrap;}
.camion small {color: #52616b;}
.camion.alerta {background: #fdecea; border-color: #b3261e; color: #8c1d18; animation: pulso 1s ease-in-out infinite alternate;}
@keyframes pulso {to {box-shadow: 0 0 0 6px rgba(179, 38, 30, .22);}}
@media (prefers-reduced-motion: reduce) {.camion.alerta {animation: none;}}
</style>
"""


def aviso(clase: str, texto: str) -> None:
    st.markdown(f'<div class="aviso {clase}" role="status">{texto}</div>', unsafe_allow_html=True)


def mapa(temperaturas: dict[str, float], en_alerta: list[str]) -> alt.LayerChart:
    """Mapa esquemático: no usa teselas, así que funciona sin internet."""
    escala_x = alt.X("lon:Q", scale=alt.Scale(domain=[-77.19, -76.86], nice=False), axis=None)
    escala_y = alt.Y("lat:Q", scale=alt.Scale(domain=[-12.26, -11.91], nice=False), axis=None)
    mar = pd.DataFrame([{"lat": a, "lon": b, "borde": -77.19} for a, b in flota.COSTA])
    rutas = pd.DataFrame([{"camion": c, "n": n, "lat": p[0], "lon": p[1]} for c, (_, ps) in flota.RUTAS.items() for n, p in enumerate(ps)])
    ahora = time.time()
    camiones = pd.DataFrame([{"camion": c, "lat": (p := flota.posicion(c, ahora))[0], "lon": p[1], "alerta": c in en_alerta, "texto": f"{c} · {t:.1f} °C"}
                             for c, t in temperaturas.items()])
    centros = pd.DataFrame([{"nombre": f"Frío {codigo[3:].title()}", "lat": p[0], "lon": p[1]} for codigo, (_, p) in flota.CENTROS_FRIO.items()])
    base = pd.DataFrame([{"nombre": "Almacén", "lat": flota.BASE[0], "lon": flota.BASE[1]}])
    color = alt.condition("datum.alerta", alt.value(ROJO), alt.value(AZUL))
    capas = [
        alt.Chart(mar).mark_area(color="#dcebf3", orient="horizontal", clip=True).encode(y=escala_y, x=escala_x, x2="borde:Q"),
        alt.Chart(rutas).mark_line(color="#c3ced4", strokeWidth=3).encode(x=escala_x, y=escala_y, detail="camion:N", order="n:Q"),
        alt.Chart(centros).mark_point(shape="square", size=130, filled=True, color="#4b7f52", opacity=1).encode(x=escala_x, y=escala_y),
        alt.Chart(centros).mark_text(dy=17, fontSize=12, color="#4b7f52").encode(x=escala_x, y=escala_y, text="nombre:N"),
        alt.Chart(base).mark_point(shape="diamond", size=200, filled=True, color="#37474f", opacity=1).encode(x=escala_x, y=escala_y),
        alt.Chart(base).mark_text(align="left", dx=12, fontSize=12, color="#37474f").encode(x=escala_x, y=escala_y, text="nombre:N"),
        alt.Chart(camiones[camiones["alerta"]]).mark_circle(size=1500, color=ROJO, opacity=.22).encode(x=escala_x, y=escala_y),
        alt.Chart(camiones).mark_circle(size=330, opacity=1, stroke="white", strokeWidth=2).encode(x=escala_x, y=escala_y, color=color),
        alt.Chart(camiones).mark_text(dy=-19, fontSize=14, fontWeight="bold").encode(x=escala_x, y=escala_y, text="texto:N", color=color),
    ]
    return alt.layer(*capas).properties(height=370).configure_view(stroke=None, fill="#fafbfb")


def grafica(mensajes: list[dict], en_alerta: list[str]) -> alt.LayerChart:
    tabla = pd.DataFrame([{"hora": pd.Timestamp(m["ts_ms"], unit="ms", tz="UTC").tz_convert("America/Lima").tz_localize(None), "camion": c, "temperatura": float(v["temp"])}
                          for m in mensajes for c, v in m["camiones"].items()])
    codigos = sorted(tabla["camion"].unique())
    tope = max(11.0, float(tabla["temperatura"].max()) + 1)
    lineas = alt.Chart(tabla).mark_line(strokeWidth=3, interpolate="monotone").encode(
        x=alt.X("hora:T", title=None, axis=alt.Axis(format="%H:%M:%S", tickCount=5, labelFontSize=13)),
        y=alt.Y("temperatura:Q", title="°C", scale=alt.Scale(domain=[0, tope]), axis=alt.Axis(labelFontSize=13)),
        color=alt.Color("camion:N", scale=alt.Scale(domain=codigos, range=[ROJO if c in en_alerta else "#8fb3bf" for c in codigos]), legend=None))
    limite = pd.DataFrame({"y": [flota.LIMITE_C], "texto": [f"Límite {flota.LIMITE_C:g} °C"]})
    regla = alt.Chart(limite).mark_rule(strokeDash=[6, 5], color=ROJO, strokeWidth=2).encode(y="y:Q")
    rotulo = alt.Chart(limite).mark_text(align="left", dy=-9, fontSize=13, color=ROJO).encode(x=alt.value(6), y="y:Q", text="texto:N")
    return alt.layer(lineas, regla, rotulo).properties(height=170)


@st.fragment(run_every=1)
def en_vivo() -> None:
    try:
        st.session_state.mensajes = lecturas.recientes()
    except (requests.RequestException, ValueError, KeyError):
        pass  # Se conserva la última lectura; si envejece, el aviso lo dice.
    mensajes = st.session_state.get("mensajes", [])
    if not mensajes:
        aviso("sin", "Esperando lecturas de los camiones…")
        return
    ultimos = mensajes[-1]["camiones"]
    actuales = {c: float(v["temp"]) for c, v in ultimos.items() if c in flota.RUTAS}
    en_alerta = sorted(c for c, t in actuales.items() if t > flota.LIMITE_C)
    antiguedad = time.time() - mensajes[-1]["ts_ms"] / 1000
    if antiguedad > SIN_SENAL_S:
        aviso("sin", f"Sin señal hace {antiguedad:.0f} s. Se muestran las últimas lecturas.")
    elif en_alerta:
        aviso("alerta", "Cadena de frío en riesgo · " + " · ".join(f"{c}: {actuales[c]:.1f} °C" for c in en_alerta))
    else:
        aviso("ok", f"Los {len(actuales)} camiones están bajo {flota.LIMITE_C:g} °C")
    tarjetas = "".join(f'<div class="camion{" alerta" if c in en_alerta else ""}">{c}<b>{t:.1f} °C</b><small>Puerta {"abierta" if ultimos[c].get("puerta") else "cerrada"}</small></div>'
                       for c, t in sorted(actuales.items()))
    st.markdown(f'<div class="camiones">{tarjetas}</div>', unsafe_allow_html=True)
    st.altair_chart(mapa(actuales, en_alerta), use_container_width=True)
    st.altair_chart(grafica(mensajes, en_alerta), use_container_width=True)


def gerencial(rol: str) -> None:
    diario = pd.DataFrame(datos.leer("gold", "operacion_diaria")).astype({"entregas": int, "a_tiempo": int, "minutos_fuera_rango": int, "valor_perdido_soles": int})
    pedidos = pd.DataFrame(datos.leer("gold", "pedidos_en_ruta")).astype({"valor_soles": int})
    a, b, c, d = st.columns(4)
    a.metric("Entregas a tiempo, 30 días", f"{diario['a_tiempo'].sum() / diario['entregas'].sum():.1%}")
    b.metric("Minutos fuera de rango", f"{diario['minutos_fuera_rango'].sum():,}")
    c.metric("Producto perdido", f"S/ {diario['valor_perdido_soles'].sum():,}")
    d.metric("Valor en ruta hoy", f"S/ {pedidos['valor_soles'].sum():,}")
    barras = alt.Chart(diario).mark_bar(color=AZUL).encode(x=alt.X("fecha:T", title=None, axis=alt.Axis(format="%d/%m", labelFontSize=13)),
                                                         y=alt.Y("minutos_fuera_rango:Q", title="Minutos fuera de rango", axis=alt.Axis(labelFontSize=13)))
    st.altair_chart(barras.properties(height=220), use_container_width=True)
    st.markdown("**Pedidos en ruta**")
    clientes = pd.DataFrame(datos.leer_segun_perfil("dim_cliente", rol))
    nota_privacidad(rol)
    visibles = pedidos.merge(clientes, on="cliente_id")[["pedido", "camion", "nombre", "dni", "telefono", "correo", "producto", "cantidad", "valor_soles", "hora_prometida"]]
    st.dataframe(visibles.sort_values("pedido"), use_container_width=True, hide_index=True, height=300, key=f"pedidos-{rol}")
    st.caption(f"Pedidos en cuarentena por no cumplir el contrato de datos: {len(datos.leer('cuarentena', 'pedidos'))}")


def nota_privacidad(rol: str) -> None:
    if rol in datos.VE_DATOS_PERSONALES:
        st.caption("🔓 Este perfil ve los datos personales completos. Son ficticios.")
    else:
        st.caption("🔒 Datos personales ofuscados para este perfil.")


def maestros(rol: str) -> None:
    camiones = pd.DataFrame(datos.leer("gold", "dim_camion"))
    viajes = pd.DataFrame(datos.leer("gold", "hecho_viaje"))[["camion", "conductor_id", "destino"]]
    conductores = pd.DataFrame(datos.leer_segun_perfil("dim_conductor", rol)).rename(columns={"nombre": "conductor"})
    fallas = pd.DataFrame(datos.leer("gold", "hecho_excursion"))
    camiones["fallas_30_dias"] = camiones["camion"].map(fallas["camion"].value_counts()).fillna(0).astype(int)
    st.markdown("**Camiones y conductor de hoy**")
    nota_privacidad(rol)
    tabla = camiones.merge(viajes, on="camion").merge(conductores, on="conductor_id")
    st.dataframe(tabla[["camion", "placa", "ultimo_mantenimiento", "fallas_30_dias", "destino", "conductor", "dni", "telefono", "correo"]],
                 use_container_width=True, hide_index=True, key=f"flota-{rol}")
    st.markdown("**Fallas de frío, últimos 30 días**")
    st.dataframe(fallas.sort_values("fecha", ascending=False), use_container_width=True, hide_index=True)


def usd(valor: float | None) -> str:
    return "Sin dato" if valor is None else f"US$ {valor:.4f}"


@st.fragment(run_every=3)
def finops() -> None:
    trazas = costos.leer_trazas()
    if not trazas:
        st.info("Todavía no hay respuestas. Haz una pregunta y aquí aparecerá su costo.")
        return
    r = costos.resumen(trazas)
    a, b, c, d = st.columns(4)
    a.metric("Costo del agente", usd(r["costo_usd"]))
    b.metric("Por respuesta", usd(r["por_respuesta"]))
    c.metric("Por respuesta útil", usd(r["por_respuesta_util"]), help="Costo total entre las respuestas marcadas con 👍.")
    d.metric("Tiempo promedio", f"{r['segundos']:.1f} s")
    a, b, c, d = st.columns(4)
    a.metric("Respuestas", r["respuestas"])
    b.metric("Tokens de entrada", f"{r['tokens_entrada']:,}")
    c.metric("Tokens de salida", f"{r['tokens_salida']:,}")
    d.metric("Con modelo alterno", r["con_alterno"])
    tabla = pd.DataFrame(trazas)
    tabla["modelo"] = tabla["model_id"].str.split(".").str[-1].str.split(":").str[0]
    st.markdown("**Por área y modelo**")
    grupos = tabla.groupby(["cost_center", "modelo"], as_index=False).agg(respuestas=("trace_id", "count"), tokens_entrada=("input_tokens", "sum"),
                                                                        tokens_salida=("output_tokens", "sum"), costo_usd=("estimated_cost_usd", lambda v: v.sum(min_count=1)))
    formato = {"costo_usd": st.column_config.NumberColumn("costo US$", format="%.5f"), "estimated_cost_usd": st.column_config.NumberColumn("costo US$", format="%.5f")}
    st.dataframe(grupos.rename(columns={"cost_center": "área"}), use_container_width=True, hide_index=True, column_config=formato)
    st.markdown("**Últimas respuestas**")
    tabla["hora"] = pd.to_datetime(tabla["ts_ms"], unit="ms", utc=True).dt.tz_convert("America/Lima").dt.strftime("%H:%M:%S")
    tabla["segundos"] = tabla["latency_ms"] / 1000
    tabla["herramientas"] = tabla["steps"].str.len()
    tabla["útil"] = tabla["util"].map({True: "👍", False: "👎"}).fillna("")
    columnas = ["hora", "trace_id", "cost_center", "modelo", "model_calls", "herramientas", "input_tokens", "output_tokens", "estimated_cost_usd", "segundos", "útil"]
    st.dataframe(tabla[columnas].iloc[::-1].head(20).rename(columns={"cost_center": "área", "model_calls": "llamadas al modelo", "input_tokens": "entrada", "output_tokens": "salida"}),
                 use_container_width=True, hide_index=True, column_config=formato)
    st.caption("Estimado: tokens × tarifa pública de Bedrock en us-east-1. Solo cuenta el modelo: no incluye el guardrail ni el resto de la plataforma.")


def lanzar(pregunta: str, rol: str) -> None:
    """El agente corre en otro hilo para que el mapa siga moviéndose mientras piensa."""
    turno = {"pregunta": pregunta, "pasos": {}, "respuesta": None, "tablas": [], "error": None, "traza": None}
    st.session_state.turnos.append(turno)
    historial, sesion = st.session_state.historial, st.session_state.sesion

    def trabajo():
        try:
            salida = remoto.responder(pregunta, rol, historial, sesion, al_paso=lambda p: turno["pasos"].__setitem__(p["id"], dict(p)), al_reiniciar=turno["pasos"].clear)
            historial[:] = salida["historial"]
            turno["traza"], turno["tablas"], turno["respuesta"] = salida["traza"], salida["tablas"], salida["respuesta"]
        except Exception as error:
            print(f"Error del agente: {type(error).__name__}: {error}", file=sys.stderr)
            turno["error"] = "No pude responder en este momento. Revisa el procedimiento PR-07 o llama a Operaciones."

    threading.Thread(target=trabajo, daemon=True).start()


def mostrar_turno(turno: dict) -> None:
    with st.chat_message("user"):
        st.markdown(html.escape(turno["pregunta"]))
    with st.chat_message("assistant"):
        for paso in list(turno["pasos"].values()):
            nota = " · sin permiso" if paso["estado"] == "rechazado" else ""
            st.markdown(f"{ICONOS[paso['estado']]} {PASOS.get(paso['herramienta'], paso['herramienta'])}{nota}")
        if turno["error"]:
            st.warning(turno["error"])
        elif turno["respuesta"] is None:
            st.caption("Pensando…")
        else:
            st.markdown(turno["respuesta"])
            for tabla in turno["tablas"]:
                st.dataframe(pd.DataFrame(tabla).drop(columns="cliente_id"), use_container_width=True, hide_index=True)
            if turno["traza"]["guardrail_status"] == "bloqueado":
                st.error("Bloqueado por el guardrail", icon="🛡️")
            with st.expander("¿De dónde salió?"):
                for paso in turno["traza"]["steps"]:
                    st.markdown(f"- {paso['fuente'] or 'Sin dato'}")
                if not turno["traza"]["steps"]:
                    st.markdown("- No se consultó ninguna fuente nueva para esta respuesta")
                st.caption(f"Traza {turno['traza']['trace_id']} · perfil {turno['traza']['user_role']} · guardrail: {turno['traza']['guardrail_status']} · corre en {turno['traza']['runs_on']}")
                if turno["traza"].get("traza_aws"):
                    st.caption("ID de auditoría")
                    st.code(turno["traza"]["traza_aws"], language=None)
            traza = turno["traza"]
            st.caption(f"{traza['input_tokens'] + traza['output_tokens']:,} tokens · {usd(traza['estimated_cost_usd'])} · {traza['latency_ms'] / 1000:.1f} s")
            clave = f"util-{traza['trace_id']}"
            st.feedback("thumbs", key=clave, on_change=valorar, args=(traza["trace_id"], clave))


def valorar(trace_id: str, clave: str) -> None:
    if st.session_state[clave] is not None:
        costos.valorar(trace_id, bool(st.session_state[clave]))
        remoto.avisar(st.session_state.sesion, "valorar", trace_id=trace_id, util=bool(st.session_state[clave]))


def decidir(camion: str, estado: str) -> None:
    herramientas.resolver_propuesta(camion, estado)
    remoto.avisar(st.session_state.sesion, "decidir", camion=camion, estado=estado)


@st.fragment(run_every=1)
def conversacion(rol: str) -> None:
    with st.container(height=720):
        if not st.session_state.turnos:
            st.caption("Pregunta por un camión, un pedido o un procedimiento.")
        for turno in st.session_state.turnos:
            mostrar_turno(turno)
        for camion, p in herramientas.leer_propuestas().items():
            if p["estado"] == "pendiente" and rol == "Operaciones":
                st.info(f"Desvío propuesto: {camion} a {flota.CENTROS_FRIO[p['centro_frio']][0]} ({p['centro_frio']}). Simulado.")
                si, no = st.columns(2)
                si.button("Aprobar desvío", key=f"si-{camion}", type="primary", use_container_width=True, on_click=decidir, args=(camion, "aprobado"))
                no.button("Rechazar", key=f"no-{camion}", use_container_width=True, on_click=decidir, args=(camion, "rechazado"))
            elif p["estado"] == "aprobado":
                st.success(f"Desvío de {camion} a {p['centro_frio']} aprobado por una persona (simulado).")
    ocupado = bool(st.session_state.turnos) and st.session_state.turnos[-1]["respuesta"] is None and st.session_state.turnos[-1]["error"] is None
    pregunta = st.chat_input("Escribe tu pregunta", disabled=ocupado)
    if pregunta:
        lanzar(pregunta, rol)
        st.rerun(scope="fragment")


@st.cache_resource
def preparar_datos() -> None:
    """Una vez por arranque: trae de Athena las tablas que se van a usar."""
    if nube.activa():
        nube.precalentar()


def reiniciar() -> None:
    """Al cambiar de perfil se borra el chat, para no pasar datos de un perfil a otro."""
    st.session_state.turnos, st.session_state.historial, st.session_state.sesion = [], [], remoto.nueva_sesion()
    remoto.avisar(st.session_state.sesion, "calentar")  # La microVM arranca antes de la primera pregunta.


st.set_page_config(page_title="FríoDemo", layout="wide")
st.markdown(ESTILO, unsafe_allow_html=True)
preparar_datos()
if "turnos" not in st.session_state:
    reiniciar()
    herramientas.guardar_propuestas({})
titulo, selector = st.columns([3, 1], vertical_alignment="center")
titulo.markdown("## FríoDemo · Reparto refrigerado en Lima")
rol_actual = selector.selectbox("Perfil", list(ROLES), format_func=ROLES.get, on_change=reiniciar, label_visibility="collapsed")
izquierda, derecha = st.columns([1.75, 1], gap="large")
with izquierda:
    vivo, gestion, flotilla, gasto = st.tabs(["En vivo", "Gerencial", "Flota", "Costos"])
    with vivo:
        en_vivo()
    with gestion:
        gerencial(rol_actual)
    with flotilla:
        maestros(rol_actual)
    with gasto:
        finops()
with derecha:
    st.markdown("#### Asistente operativo")
    conversacion(rol_actual)
