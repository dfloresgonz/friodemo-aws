"""Flota de FríoDemo: camiones, rutas fijas y posición simulada (los sensores no envían GPS)."""
import math

LIMITE_C = 8.0
CICLO_S = 900
BASE = (-12.045, -76.965)
COSTA = [(-11.90, -77.15), (-11.96, -77.14), (-12.02, -77.14), (-12.065, -77.165), (-12.075, -77.11), (-12.10, -77.055),
         (-12.13, -77.035), (-12.165, -77.035), (-12.19, -77.01), (-12.23, -76.97), (-12.28, -76.90)]
RUTAS = {
    "C-03": ("Callao", [BASE, (-12.05, -77.00), (-12.05, -77.05), (-12.055, -77.11)]),
    "C-05": ("Comas", [BASE, (-12.02, -76.99), (-11.985, -77.03), (-11.94, -77.06)]),
    "C-07": ("Miraflores", [BASE, (-12.08, -76.975), (-12.10, -77.00), (-12.12, -77.03)]),
    "C-09": ("San Juan de Lurigancho", [BASE, (-12.02, -76.98), (-11.99, -77.00), (-11.95, -76.985)]),
    "C-11": ("Chorrillos", [BASE, (-12.09, -76.97), (-12.13, -76.99), (-12.17, -77.015)]),
    "C-12": ("Villa El Salvador", [BASE, (-12.10, -76.965), (-12.16, -76.96), (-12.21, -76.935)]),
}
CENTROS_FRIO = {"CF-ATE": ("Ate", (-12.02, -76.91)), "CF-SUR": ("San Juan de Miraflores", (-12.155, -76.97)),
                "CF-CALLAO": ("Callao", (-12.015, -77.085))}


def km(a, b) -> float:
    dy = (a[0] - b[0]) * 111.2
    dx = (a[1] - b[1]) * 111.2 * math.cos(math.radians(a[0]))
    return math.hypot(dx, dy)


def posicion(camion: str, segundos: float) -> tuple[float, float]:
    """Punto de la ruta fija en ese instante; va y vuelve sin saltos."""
    puntos = RUTAS[camion][1]
    desfase = list(RUTAS).index(camion) * 0.11
    vuelta = (segundos / CICLO_S + 0.2 + desfase) % 1
    avance = 0.35 + 0.65 * (1 - abs(2 * vuelta - 1))
    tramos = [km(a, b) for a, b in zip(puntos, puntos[1:])]
    falta = avance * sum(tramos)
    for (a, b), largo in zip(zip(puntos, puntos[1:]), tramos):
        if falta <= largo:
            f = falta / largo
            return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        falta -= largo
    return puntos[-1]


def centro_mas_cercano(punto) -> dict:
    codigo, (distrito, lugar) = min(CENTROS_FRIO.items(), key=lambda c: km(punto, c[1][1]))
    return {"codigo": codigo, "distrito": distrito, "km_en_linea_recta": round(km(punto, lugar), 1)}
