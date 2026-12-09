"""Cálculo de distancias entre coordenadas (lat, lon) en grados.

Es el único punto de cálculo de distancia del proyecto (regla 3 de AGENTS.md). Dos modos, según
``settings.modo_distancia``:

- ``haversine``: línea recta sobre la esfera terrestre.
- ``carretera``: calles reales con el motor local de ``carretera.py``. Si el motor no existe o falla,
  se cae a línea recta y la ``Metrica`` lo dice en ``aviso`` (quien muestre resultados debe mostrarlo).

El optimizador no mide en km sino en **km equivalentes** (``Metrica.d``): minutos de viaje × velocidad
configurada. Así sus límites ("la ruta cabe en velocidad × tiempo") siguen siendo los mismos y en
carretera equivalen exactamente a "los minutos del motor caben en el tiempo máximo". ``Metrica.km``
es la distancia real, para reportar.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar

RADIO_TIERRA_KM = 6371.0088

Coord = tuple[float, float]

# Dentro de ``forzar_recta()``, ``metrica()`` devuelve línea recta aunque ``modo_distancia`` sea "carretera"
# (el laboratorio: sus coordenadas son sintéticas y no están en el mapa vial). Es un contexto y no config:
# fuera del bloque el comportamiento es el de siempre.
_recta_forzada: ContextVar[bool] = ContextVar("recta_forzada", default=False)


@contextmanager
def forzar_recta() -> Iterator[None]:
    token = _recta_forzada.set(True)
    try:
        yield
    finally:
        _recta_forzada.reset(token)


def haversine_km(a: Coord, b: Coord) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * RADIO_TIERRA_KM * math.asin(math.sqrt(h))


class Metrica:
    """Medida de distancia activa. ``d``: costo del optimizador; ``km``: distancia real; ``min``: minutos."""

    aviso: str | None = None
    modo = "haversine"

    def __init__(self, velocidad_kmh: float):
        from app.core.config import settings

        self.velocidad_kmh = velocidad_kmh
        self.parada_min = settings.tiempo_parada_min

    def _parada(self, a: Coord, b: Coord) -> float:
        """Minutos de detención que suma el tramo ``a→b`` (0 si es el mismo punto)."""
        return 0.0 if a == b else self.parada_min

    def km(self, a: Coord, b: Coord) -> float:
        return haversine_km(a, b)

    def min(self, a: Coord, b: Coord) -> float:
        return self.km(a, b) / self.velocidad_kmh * 60 + self._parada(a, b)

    def d(self, a: Coord, b: Coord) -> float:
        return self.km(a, b) + self._parada(a, b) * self.velocidad_kmh / 60

    def recorrido(self, coords: Sequence[Coord]) -> tuple[float, float]:
        """``(km, minutos)`` reales de recorrer ``coords`` en orden (los minutos incluyen las paradas)."""
        pares = list(itertools.pairwise(coords))
        return sum(self.km(a, b) for a, b in pares), sum(self.min(a, b) for a, b in pares)

    def precargar(self, coords: Sequence[Coord]) -> None:
        """Deja listos los pares entre ``coords`` (en línea recta no hay nada que preparar)."""

    def geometria(self, coords: Sequence[Coord]) -> list[Coord] | None:
        """Polilínea del recorrido por ``coords``; ``None`` si no hay (línea recta: se dibuja uniendo puntos)."""
        return None


class MetricaCarretera(Metrica):
    modo = "carretera"

    def __init__(self, velocidad_kmh: float, via):
        super().__init__(velocidad_kmh)
        self._via = via

    def km(self, a: Coord, b: Coord) -> float:
        return self._via.km(a, b)

    def min(self, a: Coord, b: Coord) -> float:
        return self._via.minutos(a, b) + self._parada(a, b)

    def d(self, a: Coord, b: Coord) -> float:
        return self.min(a, b) * self.velocidad_kmh / 60

    def recorrido(self, coords: Sequence[Coord]) -> tuple[float, float]:
        pares = list(itertools.pairwise(coords))
        return sum(self.km(a, b) for a, b in pares), sum(self.min(a, b) for a, b in pares)

    def precargar(self, coords: Sequence[Coord]) -> None:
        self._via.precargar(list(coords))

    def geometria(self, coords: Sequence[Coord]) -> list[Coord] | None:
        return self._via.geometria(list(coords))


def metrica(velocidad_kmh: float | None = None) -> Metrica:
    """La medida del modo activo; ``velocidad_kmh`` por defecto, la de config."""
    from app.core.config import settings
    from app.services import carretera

    v = velocidad_kmh or settings.velocidad_bus_kmh
    if settings.modo_distancia == "carretera" and not _recta_forzada.get():
        motivo = carretera.motor_disponible()
        if motivo is None:
            return MetricaCarretera(v, carretera.obtener())
        m = Metrica(v)
        m.aviso = f"Distancias en línea recta: {motivo}."
        return m
    return Metrica(v)


def distancia_total_km(coords: Sequence[Coord]) -> float:
    """Suma de los tramos consecutivos de una secuencia ordenada (km reales del modo activo)."""
    m = metrica()
    m.precargar(coords)
    return sum(m.km(a, b) for a, b in itertools.pairwise(coords))


def matriz_km(coords: Sequence[Coord]) -> list[list[float]]:
    """Matriz simétrica de km reales del modo activo."""
    m = metrica()
    m.precargar(coords)
    n = len(coords)
    out = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            out[i][j] = out[j][i] = m.km(coords[i], coords[j])
    return out


def matriz_d(coords: Sequence[Coord]) -> list[list[float]]:
    """Matriz simétrica de la métrica del optimizador (``Metrica.d``): km equivalentes, o sea minutos."""
    m = metrica()
    m.precargar(coords)
    n = len(coords)
    out = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            out[i][j] = out[j][i] = m.d(coords[i], coords[j])
    return out


def total_d(coords: Sequence[Coord]) -> float:
    """Suma de los tramos consecutivos en la métrica del optimizador (km equivalentes)."""
    m = metrica()
    m.precargar(coords)
    return sum(m.d(a, b) for a, b in itertools.pairwise(coords))


def matriz_haversine_km(coords: Sequence[Coord]) -> list[list[float]]:
    n = len(coords)
    m = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            m[i][j] = m[j][i] = haversine_km(coords[i], coords[j])
    return m
