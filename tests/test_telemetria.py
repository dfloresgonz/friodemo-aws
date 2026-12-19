import base64
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "lambda"), str(RAIZ / "scripts")]
import sensores  # noqa: E402
import telemetria  # noqa: E402

from frio import flota  # noqa: E402


def registro(cuerpo: str) -> dict:
    return {"kinesis": {"data": base64.b64encode(cuerpo.encode()).decode(), "approximateArrivalTimestamp": 1765850000.5, "sequenceNumber": "49"}}


@pytest.mark.parametrize("plantilla,grados", [("1-normal", 3), ("2-subiendo", 6), ("3-critico", 9)])
def test_plantillas_kdg(plantilla, grados):
    texto = re.sub(r"\{\{random\.number\(9\)\}\}", "4", (RAIZ / "kdg" / f"{plantilla}.txt").read_text())
    item = telemetria.a_item(registro(texto))
    assert item["camiones"]["C-12"]["temp"] == Decimal(f"{grados}.4")
    assert set(item["camiones"]) == set(flota.RUTAS)
    assert item["flota"] == "LIMA" and item["orden"] == "1765850000500#49"


@pytest.mark.parametrize("cuerpo", ["no json", "[]", '{"camiones":{}}', '{"camiones":{"C-12":9}}', '{"camiones":{"C-12":{"temp":"9","puerta":0}}}',
                                    '{"camiones":{"C-12":{"temp":85,"puerta":0}}}', '{"camiones":{"C-12":{"temp":9,"puerta":7}}}'])
def test_rechaza_invalidos(cuerpo):
    with pytest.raises(ValueError):
        telemetria.a_item(registro(cuerpo))


def test_api_exige_token(monkeypatch):
    monkeypatch.setenv("DEMO_TOKEN", "x")
    assert telemetria.api({"headers": {}}, None)["statusCode"] == 401


def test_falla_solo_sube_c12():
    actual = dict(sensores.NORMAL)
    for _ in range(12):
        actual = sensores.siguiente(actual, True)
    assert actual["C-12"] > 8
    assert all(t < 8 for c, t in actual.items() if c != "C-12")


def test_posicion_sin_saltos():
    for camion in flota.RUTAS:
        for s in range(0, 1800):
            assert flota.km(flota.posicion(camion, s), flota.posicion(camion, s + 1)) < 0.1


def test_metricas_de_la_flota(capsys):
    items = [{"orden": "1765850000500#1", "camiones": {"C-12": {"temp": Decimal(t)}, "C-03": {"temp": Decimal("3")}, "X-99": {"temp": Decimal("1")}}} for t in ("7.9", "9.4")]
    telemetria.medir(items, 1)
    lineas = [__import__("json").loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [x.get("Camion") for x in lineas] == ["C-12", "C-03", None]
    assert lineas[0]["TemperaturaC"] == [7.9, 9.4]
    assert (lineas[2]["CamionesSobreLimite"], lineas[2]["TemperaturaMaximaC"], lineas[2]["LecturasRechazadas"]) == (1, 9.4, 1)
