"""Orden estimado de visita de las paradas de una ruta.

Los datos fuente no traen el orden real de recogida, así que se calcula un
camino abierto (sin destino fijo) con una búsqueda local de varios inicios:
1. Vecino más cercano desde cada uno de los ``orden_inicios_max`` inicios más
   alejados del centroide de la ruta (los extremos son los candidatos más
   probables a primer paradero).
2. Mejora hasta un óptimo local con 2-opt para camino abierto (incluye invertir
   el prefijo, porque el inicio también es libre) y Or-opt (mover tramos de 1 a
   3 paradas, con o sin invertirlos), alternados.
3. Se queda el camino más corto; el empate lo decide el orden de los índices.

Con distancias de calles (no euclídeas) 2-opt solo se queda corto: Or-opt y los
varios inicios bajaron el gap contra el óptimo exacto (ver docs/BITACORA.md).
El criterio es la métrica del optimizador (``Metrica.d``: minutos de viaje
expresados en km equivalentes), no los km: el tiempo de viaje es lo que limita
la ruta y lo que vive el pasajero. En línea recta ambos criterios coinciden.
Distancias según ``distancia.py`` (carretera o línea recta, según el modo activo).
Es una estimación.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence

from app.core.config import settings
from app.services.distancia import Coord, haversine_km, matriz_d, metrica

_EPSILON = 1e-9
_MAX_TRAMO_OR_OPT = 3


def ordenar_paradas(coords: Sequence[Coord]) -> list[int]:
    """Devuelve los índices de ``coords`` en orden de visita estimado."""
    n = len(coords)
    if n <= 2:
        return list(range(n))

    centroide = (
        sum(lat for lat, _ in coords) / n,
        sum(lon for _, lon in coords) / n,
    )
    lejanias = sorted(range(n), key=lambda i: (-haversine_km(coords[i], centroide), i))
    return ordenar_por_matriz(matriz_d(coords), lejanias)


def orden_hacia_destino(coords: Sequence[Coord], destino: Coord) -> list[int]:
    """Orden exacto de las paradas de una ruta que termina en ``destino`` (inicio libre, fin fijo).

    Held-Karp con el destino como último nodo: minimiza Σ d(tramos entre paradas) + d(última parada, destino)
    en la métrica del optimizador. Exacto solo hasta ``settings.max_paradas_secuencia_exacta`` paradas.
    """
    n = len(coords)
    if n > settings.max_paradas_secuencia_exacta:
        raise ValueError(f"{n} paradas supera el máximo para la secuencia exacta "
                         f"({settings.max_paradas_secuencia_exacta})")
    if n <= 1:
        return list(range(n))
    m = metrica()
    m.precargar([*coords, destino])
    dist = matriz_d(list(coords))
    fin = [m.d(c, destino) for c in coords]
    INF = float("inf")
    costo = [[INF] * n for _ in range(1 << n)]
    previo = [[-1] * n for _ in range(1 << n)]
    for j in range(n):
        costo[1 << j][j] = 0.0
    for mascara in range(1, 1 << n):
        for j in range(n):
            c = costo[mascara][j]
            if c == INF:
                continue
            for k in range(n):
                if mascara & (1 << k):
                    continue
                nueva = mascara | (1 << k)
                if c + dist[j][k] < costo[nueva][k] - _EPSILON:
                    costo[nueva][k] = c + dist[j][k]
                    previo[nueva][k] = j
    completa = (1 << n) - 1
    j = min(range(n), key=lambda i: (costo[completa][i] + fin[i], i))
    orden, mascara = [], completa
    while j != -1:
        orden.append(j)
        j, mascara = previo[mascara][j], mascara & ~(1 << j)
    return orden[::-1]


def ordenar_por_matriz(dist: list[list[float]], inicios: Sequence[int] | None = None) -> list[int]:
    """Camino abierto corto sobre una matriz simétrica; prueba los primeros ``orden_inicios_max`` de ``inicios``."""
    n = len(dist)
    if n <= 2:
        return list(range(n))
    candidatos = list(range(n)) if inicios is None else list(inicios)
    mejor: tuple[float, list[int]] | None = None
    for inicio in candidatos[: max(1, settings.orden_inicios_max)]:
        ruta = _mejorar(_vecino_mas_cercano(dist, inicio), dist)
        clave = (_largo(ruta, dist), ruta)
        if mejor is None or clave < mejor:
            mejor = clave
    return mejor[1]


def _largo(ruta: Sequence[int], dist: list[list[float]]) -> float:
    return sum(dist[a][b] for a, b in itertools.pairwise(ruta))


def _vecino_mas_cercano(dist: list[list[float]], inicio: int) -> list[int]:
    pendientes = set(range(len(dist))) - {inicio}
    ruta = [inicio]
    while pendientes:
        actual = ruta[-1]
        siguiente = min(pendientes, key=lambda j: (dist[actual][j], j))
        ruta.append(siguiente)
        pendientes.remove(siguiente)
    return ruta


def _mejorar(ruta: list[int], dist: list[list[float]]) -> list[int]:
    """2-opt y Or-opt alternados hasta que ninguno acorte el camino."""
    while True:
        antes = _largo(ruta, dist)
        ruta = _or_opt(_two_opt_abierto(ruta, dist), dist)
        if _largo(ruta, dist) > antes - _EPSILON:
            return ruta


def _two_opt_abierto(ruta: list[int], dist: list[list[float]]) -> list[int]:
    """Invierte segmentos mientras acorte el camino abierto (también el prefijo: el inicio es libre)."""
    n = len(ruta)
    mejorado = True
    while mejorado:
        mejorado = False
        for i in range(-1, n - 2):
            for j in range(i + 2, n):
                b, c = ruta[i + 1], ruta[j]
                if i < 0:
                    if j + 1 >= n:
                        continue  # invertir todo el camino no cambia nada
                    # Inicio libre: solo cambia la arista (c,d) -> (b,d).
                    delta = dist[b][ruta[j + 1]] - dist[c][ruta[j + 1]]
                else:
                    a = ruta[i]
                    if j + 1 < n:
                        d = ruta[j + 1]
                        delta = dist[a][c] + dist[b][d] - dist[a][b] - dist[c][d]
                    else:
                        # Extremo abierto: solo cambian las aristas (a,b) -> (a,c).
                        delta = dist[a][c] - dist[a][b]
                if delta < -_EPSILON:
                    ruta[i + 1 : j + 1] = reversed(ruta[i + 1 : j + 1])
                    mejorado = True
    return ruta


def _or_opt(ruta: list[int], dist: list[list[float]]) -> list[int]:
    """Mueve tramos de 1 a 3 paradas a otra posición (con o sin invertir) mientras acorte el camino."""
    n = len(ruta)
    mejorado = True
    while mejorado:
        mejorado = False
        for largo in range(1, min(_MAX_TRAMO_OR_OPT, n - 1) + 1):
            for i in range(n - largo + 1):
                tramo = ruta[i : i + largo]
                resto = ruta[:i] + ruta[i + largo :]
                previo = ruta[i - 1] if i > 0 else None
                siguiente = ruta[i + largo] if i + largo < n else None
                quitar = 0.0
                if previo is not None:
                    quitar += dist[previo][tramo[0]]
                if siguiente is not None:
                    quitar += dist[tramo[-1]][siguiente]
                if previo is not None and siguiente is not None:
                    quitar -= dist[previo][siguiente]
                mejor = (-_EPSILON, None, None)
                for p in range(len(resto) + 1):
                    if p == i:
                        continue  # su sitio de antes
                    izq = resto[p - 1] if p > 0 else None
                    der = resto[p] if p < len(resto) else None
                    for orientado in (tramo, tramo[::-1]):
                        poner = 0.0
                        if izq is not None:
                            poner += dist[izq][orientado[0]]
                        if der is not None:
                            poner += dist[orientado[-1]][der]
                        if izq is not None and der is not None:
                            poner -= dist[izq][der]
                        delta = poner - quitar
                        if delta < mejor[0]:
                            mejor = (delta, p, orientado)
                if mejor[1] is not None:
                    ruta[:] = resto[: mejor[1]] + list(mejor[2]) + resto[mejor[1] :]
                    mejorado = True
                    break
            if mejorado:
                break
    return ruta
