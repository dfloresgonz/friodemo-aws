import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from strands.models.model import Model  # noqa: E402

from frio import agente, costos, datos, herramientas, lecturas, metricas, nube, remoto  # noqa: E402


class Guion(Model):
    """Modelo simulado: pide las herramientas del guion, una por turno, y luego contesta."""

    def __init__(self, llamadas):
        self.llamadas, self.turno, self.vistos = llamadas, 0, []

    def update_config(self, **_):
        pass

    def get_config(self):
        return {}

    async def structured_output(self, *_, **__):
        raise NotImplementedError
        yield

    async def stream(self, messages, *_, **__):
        self.vistos = messages
        yield {"messageStart": {"role": "assistant"}}
        if self.turno < len(self.llamadas):
            nombre, entrada = self.llamadas[self.turno]
            yield {"contentBlockStart": {"start": {"toolUse": {"name": nombre, "toolUseId": f"t{self.turno}"}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(entrada)}}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "tool_use"}}
        else:
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": "<thinking>x</thinking>Listo"}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "end_turn"}}
        self.turno += 1
        yield {"metadata": {"usage": {"inputTokens": 10, "outputTokens": 5, "totalTokens": 15}, "metrics": {"latencyMs": 1}}}


@pytest.fixture(autouse=True)
def carpeta(tmp_path, monkeypatch):
    monkeypatch.delenv("PORTAL_API_URL", raising=False)
    monkeypatch.setattr(nube, "BASE", "")
    monkeypatch.setattr(metricas, "GRUPO", "")
    monkeypatch.setattr(remoto, "RUNTIME", "")
    monkeypatch.setattr(datos, "LAGO", tmp_path / "lago")
    monkeypatch.setattr(lecturas, "ARCHIVO", tmp_path / "lecturas.jsonl")
    monkeypatch.setattr(herramientas, "PROPUESTAS", tmp_path / "propuestas.json")
    monkeypatch.setattr(costos, "TRAZAS", tmp_path / "trazas.jsonl")
    monkeypatch.setattr(costos, "VALORACIONES", tmp_path / "valoraciones.json")
    monkeypatch.setattr(agente, "FORZAR_RESPALDO", tmp_path / "forzar")
    linea = {"ts_ms": int(time.time() * 1000), "flota": "LIMA", "camiones": {"C-12": {"temp": 9.4, "puerta": 0}}}
    lecturas.ARCHIVO.write_text(json.dumps(linea) + "\n")
    return tmp_path


def test_contrato_manda_a_cuarentena():
    assert datos.generar() == {"bronze": 52, "silver": 48, "cuarentena": 4}
    assert {f["motivo"] for f in datos.leer("cuarentena", "pedidos")} == {"pedido duplicado", "cliente inexistente", "camión inexistente", "cantidad no válida"}


def test_riesgo_depende_del_producto_y_no_trae_datos_personales():
    salida = herramientas.pedidos_en_riesgo("c-12", 9.4)
    assert {p["producto"] for p in salida["en_riesgo"]} == {"Pollo fresco", "Leche fresca", "Yogur", "Queso fresco"}
    assert not {"dni", "telefono", "cliente"} & set(salida["en_riesgo"][0])


def test_busqueda_encuentra_el_procedimiento():
    mejor = herramientas.buscar_procedimiento("camión con pérdida de frío y puerta cerrada")["fragmentos"][0]
    assert mejor["documento"].startswith("PR-07") and mejor["version"] == "3"


def test_ciclo_completo_con_fuentes():
    guion = Guion([("estado_camion", {"camion": "C-12"}), ("pedidos_en_riesgo", {"camion": "C-12", "temperatura_c": 9.4}),
                   ("buscar_procedimiento", {"consulta": "pérdida de frío"}), ("proponer_desvio", {"camion": "C-12", "centro_frio": "CF-SUR", "motivo": "falla"})])
    salida = agente.responder("¿qué hago?", "Operaciones", fabrica=lambda _: guion)
    assert salida["respuesta"] == "Listo"
    assert [p["estado"] for p in salida["traza"]["steps"]] == ["listo"] * 4
    assert all(p["fuente"] for p in salida["traza"]["steps"])
    assert herramientas.leer_propuestas()["C-12"]["estado"] == "pendiente"


@pytest.mark.parametrize("rol,visible", [("Operaciones", False), ("Cumplimiento", True)])
def test_contactos_segun_perfil_y_nunca_pasan_por_el_modelo(rol, visible):
    guion = Guion([("contacto_clientes", {"camion": "C-12"})])
    salida = agente.responder("dame los DNI", rol, fabrica=lambda _: guion)
    tabla, vistos = json.dumps(salida["tablas"], ensure_ascii=False), json.dumps(guion.vistos, ensure_ascii=False)
    cliente = next(c for c in datos.leer("gold", "dim_cliente") if c["cliente_id"] == "CL-006")
    for campo in ("nombre", "dni", "telefono", "correo"):
        assert (cliente[campo] in tabla) is visible
        assert cliente[campo] not in vistos


def test_limite_de_herramientas():
    salida = agente.responder("x", "Operaciones", fabrica=lambda _: Guion([("estado_camion", {"camion": "C-12"})] * 12))
    estados = [p["estado"] for p in salida["traza"]["steps"]]
    assert estados == ["listo"] * 10 + ["rechazado"] * 2


def test_modelo_alterno():
    agente.FORZAR_RESPALDO.touch()
    salida = agente.responder("x", "Operaciones", fabrica=lambda _: Guion([]))
    assert salida["traza"]["fallback_used"] and salida["traza"]["model_id"] == agente.ALTERNO


@pytest.mark.parametrize("texto,pasos,esperado", [("Propongo el desvío", [], True), ("Puedes seguir", [], False), ("El desvío espera la aprobación de una persona", [], True),
                                                  ("He propuesto el desvío", [{"herramienta": "proponer_desvio"}], False)])
def test_detecta_promesa_sin_accion(texto, pasos, esperado):
    control = agente.Control("Operaciones")
    control.pasos = pasos
    assert agente.promete_sin_actuar(texto, control) is esperado


@pytest.mark.parametrize("texto", ["C-12", "c12", "12", "camión 12"])
def test_codigo_de_camion_flexible(texto):
    assert herramientas.validar_camion(texto) == "C-12"


def test_flota_senala_el_camion_con_problemas():
    assert herramientas.estado_flota()["con_problemas"] == ["C-12"]


def test_detecta_cita_inventada():
    assert agente.cita_sin_consultar("Según PF-01 v3, detén el viaje", "PR-07 Pérdida de frío")
    assert not agente.cita_sin_consultar("Según PR-07 v3, C-12 va a CF-SUR", "PR-07 Pérdida de frío")


def test_ficha_ofusca_al_conductor_segun_perfil():
    assert herramientas.ficha_camion("12", "Operaciones")["conductor_hoy"]["nombre"] == "D••• S•••"
    completa = herramientas.ficha_camion("12", "Cumplimiento")
    assert completa["conductor_hoy"]["nombre"] == "Daniel Soto" and completa["mantenimiento"].startswith("vencido")


def test_perfil_desconocido_recibe_datos_ofuscados():
    assert "•••" in datos.leer_segun_perfil("dim_cliente", "Otro")[0]["nombre"]


def test_cumplimiento_no_puede_proponer_desvios():
    guion = Guion([("proponer_desvio", {"camion": "C-12", "centro_frio": "CF-SUR", "motivo": "x"})])
    assert agente.responder("desvíalo", "Cumplimiento", fabrica=lambda _: guion)["traza"]["steps"][0]["estado"] == "rechazado"
    assert not herramientas.leer_propuestas()


def test_historial_del_camion():
    historial = herramientas.historial_camion("12")
    assert (historial["cantidad_de_fallas"], historial["causa_mas_frecuente"]) == (3, "Equipo de frío")
    assert herramientas.historial_camion("5")["cantidad_de_fallas"] == 0


def test_costo_y_respuesta_util():
    assert costos.costo_usd("us.amazon.nova-pro-v1:0", 1_000_000, 1_000_000) == 4.0
    assert costos.costo_usd("modelo-sin-tarifa", 1, 1) is None
    ids = [agente.responder("x", "Operaciones", fabrica=lambda _: Guion([]))["traza"]["trace_id"] for _ in range(2)]
    costos.valorar(ids[0], True)
    r = costos.resumen(costos.leer_trazas())
    assert (r["respuestas"], r["utiles"], r["tokens_entrada"]) == (2, 1, 20)
    assert r["por_respuesta_util"] == pytest.approx(2 * r["por_respuesta"])


def test_detecta_desvio_sin_pedidos():
    control = agente.Control("Operaciones")
    control.pasos = [{"herramienta": "proponer_desvio", "estado": "listo"}]
    assert agente.omite_pedidos("Propuse el desvío a CF-SUR", control)
    assert not agente.omite_pedidos("Hay 5 pedidos en riesgo por 2104 soles", control)


def test_contactos_de_memoria_obligan_a_consultar():
    control = agente.Control("Operaciones")
    assert agente.falta_consultar_contactos("dame los datos de contacto de los clientes del 12", control)
    assert not agente.falta_consultar_contactos("cuántos clientes hay en riesgo", control)
    control.pasos = [{"herramienta": "contacto_clientes"}]
    assert not agente.falta_consultar_contactos("los DNI de los clientes", control)


def test_metricas_sin_texto_ni_datos_personales():
    guion = Guion([("contacto_clientes", {"camion": "C-12"}), ("proponer_desvio", {"camion": "C-12", "centro_frio": "CF-SUR", "motivo": "x"})])
    traza = agente.responder("dame el DNI de Rosa Quispe", "Cumplimiento", fabrica=lambda _: guion)["traza"]
    documentos = metricas.de_respuesta(traza)
    assert len(documentos) == 3 and documentos[2]["RechazosHerramienta"] == 1
    assert documentos[0]["Respuestas"] == 1 and documentos[0]["CostoUSD"] > 0 and documentos[0]["DesviosPropuestos"] == 0
    for d in documentos:
        for directiva in d["_aws"]["CloudWatchMetrics"]:
            assert all(m["Name"] in d for m in directiva["Metrics"]) and all(c in d for corte in directiva["Dimensions"] for c in corte)
    assert "Quispe" not in json.dumps(documentos, ensure_ascii=False)


def eventos_de(traza):
    return [{"tipo": "paso", "paso": {"id": "1", "herramienta": "estado_flota", "estado": "listo", "fuente": "x"}},
            {"tipo": "fin", "respuesta": "Desde la nube", "tablas": [], "traza": traza, "propuestas": {"C-12": {"camion": "C-12", "estado": "pendiente"}}}]


def test_remoto_trae_pasos_traza_y_propuestas(monkeypatch):
    traza = agente.responder("x", "Operaciones", fabrica=lambda _: Guion([]))["traza"]
    monkeypatch.setattr(remoto, "RUNTIME", "arn")
    monkeypatch.setattr(remoto, "invocar", lambda *_, **__: iter(eventos_de(traza)))
    pasos = []
    salida = remoto.responder("x", "Operaciones", [], "s", al_paso=pasos.append)
    assert len(salida["traza"]["traza_aws"]) == 32
    assert salida["respuesta"] == "Desde la nube" and len(pasos) == 1 and len(salida["historial"]) == 2
    assert herramientas.leer_propuestas()["C-12"]["estado"] == "pendiente"


def test_si_la_nube_se_corta_sigue_en_la_laptop(monkeypatch):
    def cortada(*_, **__):
        yield eventos_de({})[0]
        raise remoto.SinRuntime("sin red")

    reinicios = []
    monkeypatch.setattr(remoto, "RUNTIME", "arn")
    monkeypatch.setattr(remoto, "invocar", cortada)
    monkeypatch.setattr(agente, "responder", lambda *_, **__: {"respuesta": "Desde la laptop"})
    assert remoto.responder("x", "Operaciones", [], "s", al_reiniciar=lambda: reinicios.append(1))["respuesta"] == "Desde la laptop"
    assert reinicios


class Filtrado(Guion):
    """Modelo cuyo filtro propio corta la respuesta."""

    async def stream(self, messages, *_, **__):
        yield {"messageStart": {"role": "assistant"}}
        yield {"contentBlockDelta": {"delta": {"text": "corte"}}}
        yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": self.llamadas}}
        yield {"metadata": {"usage": {"inputTokens": 10, "outputTokens": 5, "totalTokens": 15}, "metrics": {"latencyMs": 1}}}


def test_el_filtro_del_modelo_se_repite_una_vez_y_cuenta_sus_tokens():
    modelos = [Filtrado("content_filtered"), Guion([])]
    salida = agente.responder("x", "Operaciones", fabrica=lambda _: modelos.pop(0))
    assert salida["respuesta"] == "Listo" and salida["traza"]["corrections"] == ["filtro del modelo"]
    assert salida["traza"]["input_tokens"] == 20 and salida["traza"]["model_calls"] == 2


@pytest.mark.parametrize("motivo,veces,estado", [("guardrail_intervened", 1, "bloqueado"), ("content_filtered", 2, "filtrado por el modelo")])
def test_lo_que_bloquea_el_guardrail_no_se_repite(motivo, veces, estado):
    creados = []
    salida = agente.responder("x", "Operaciones", fabrica=lambda _: creados.append(1) or Filtrado(motivo))
    assert len(creados) == veces and salida["traza"]["guardrail_status"] == estado and salida["respuesta"].startswith("El filtro")
