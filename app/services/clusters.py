"""Clusters de fincas por distancia (2.2): qué fincas pueden compartir una ruta.

Agrupamiento jerárquico de enlace completo: dos clusters se unen si **todas** las parejas de fincas
quedan a menos de ``radio_km`` (el diámetro del cluster no pasa del radio, aunque haya cadenas de fincas
vecinas) y el resultado no supera ``max_fincas``. Se une siempre el par más cercano; los empates se
rompen por id, así que el resultado es determinista y no depende del orden de entrada (no hay semilla
porque no hay azar).

La distancia entre fincas es en línea recta: solo decide quién *puede* compartir ruta. El tiempo real de
cada persona lo verifica el simulador con la métrica del optimizador.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.services.distancia import Coord, haversine_km


def agrupar_fincas(puntos: Mapping[int, Coord], radio_km: float, max_fincas: int) -> list[list[int]]:
    """``[[id, ...], ...]``: cada cluster con sus ids ordenados; clusters ordenados por su primer id."""
    ids = sorted(puntos)
    dist = {(a, b): haversine_km(puntos[a], puntos[b]) for a in ids for b in ids if a < b}
    clusters = [[i] for i in ids]

    def enlace(x: list[int], y: list[int]) -> float:
        return max(dist[(min(a, b), max(a, b))] for a in x for b in y)

    while True:
        mejor = None
        for i, x in enumerate(clusters):
            for y in clusters[i + 1:]:
                if len(x) + len(y) > max_fincas:
                    continue
                d = enlace(x, y)
                if d <= radio_km and (mejor is None or (d, x[0], y[0]) < mejor[0]):
                    mejor = ((d, x[0], y[0]), x, y)
        if mejor is None:
            return sorted(clusters)
        _, x, y = mejor
        clusters.remove(y)
        clusters[clusters.index(x)] = sorted(x + y)
