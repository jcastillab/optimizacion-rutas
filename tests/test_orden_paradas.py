from app.services.distancia import distancia_total_km
from app.services.orden_paradas import ordenar_paradas


def test_puntos_en_linea_se_recorren_de_extremo_a_extremo():
    # Puntos colineales en orden desordenado: el camino óptimo es recorrerlos
    # de un extremo al otro, sin retrocesos.
    coords = [(4.80, -74.30), (4.84, -74.34), (4.82, -74.32), (4.86, -74.36), (4.81, -74.31)]
    orden = ordenar_paradas(coords)

    assert sorted(orden) == list(range(len(coords)))
    recorrido = [coords[i] for i in orden]
    longitud_extremos = distancia_total_km([min(coords), max(coords)])
    assert abs(distancia_total_km(recorrido) - longitud_extremos) < 0.01


def test_resultado_es_permutacion_de_indices():
    coords = [(4.7 + i * 0.01, -74.2 - (i % 3) * 0.02) for i in range(10)]
    orden = ordenar_paradas(coords)
    assert sorted(orden) == list(range(10))


def test_pocos_puntos_se_devuelven_tal_cual():
    assert ordenar_paradas([]) == []
    assert ordenar_paradas([(4.0, -74.0)]) == [0]
    assert sorted(ordenar_paradas([(4.0, -74.0), (4.1, -74.1)])) == [0, 1]


# --- Matrices tipo calles: la heurística se mide contra el óptimo exacto (regla 2) ---------------
import itertools
import random

from app.core.config import settings
from app.services import orden_paradas as op


def _matriz_de_calles(n: int, semilla: int) -> list[list[float]]:
    """Distancias de caminos mínimos sobre un grafo aleatorio: simétrica, con desigualdad triangular y
    no euclídea (como una red de calles con rodeos)."""
    r = random.Random(semilla)
    pts = [(r.random(), r.random()) for _ in range(n)]
    d = [[0.0 if i == j else ((pts[i][0] - pts[j][0]) ** 2 + (pts[i][1] - pts[j][1]) ** 2) ** 0.5
          * (1 + 2 * r.random() ** 3) for j in range(n)] for i in range(n)]
    for i in range(n):
        for j in range(i):
            d[i][j] = d[j][i]
    for k, i, j in itertools.product(range(n), repeat=3):
        d[i][j] = min(d[i][j], d[i][k] + d[k][j])
    return d


def _largo(orden, d):
    return sum(d[a][b] for a, b in itertools.pairwise(orden))


def _optimo(d):
    return min(_largo(p, d) for p in itertools.permutations(range(len(d))))


def _viejo(d):
    """Lo que hacía la versión anterior: vecino más cercano desde un inicio + 2-opt sin mover el inicio."""
    n = len(d)
    inicio = 0
    ruta, pend = [inicio], set(range(1, n))
    while pend:
        sig = min(pend, key=lambda j: d[ruta[-1]][j])
        ruta.append(sig)
        pend.remove(sig)
    return _dos_opt_anterior(ruta, d)


def _dos_opt_anterior(ruta, d):
    """2-opt de la versión anterior: no podía invertir el prefijo (el inicio quedaba fijo)."""
    n = len(ruta)
    mejorado = True
    while mejorado:
        mejorado = False
        for i in range(n - 2):
            for j in range(i + 2, n):
                a, b, c = ruta[i], ruta[i + 1], ruta[j]
                delta = (d[a][c] + d[b][ruta[j + 1]] - d[a][b] - d[c][ruta[j + 1]]) if j + 1 < n else d[a][c] - d[a][b]
                if delta < -1e-9:
                    ruta[i + 1 : j + 1] = reversed(ruta[i + 1 : j + 1])
                    mejorado = True
    return ruta


def test_la_mejora_se_acerca_mas_al_optimo_que_vecino_mas_cercano_con_2opt():
    gaps_nuevo, gaps_viejo, peor = [], [], 0
    for semilla in range(60):
        d = _matriz_de_calles(8, semilla)
        o = _optimo(d)
        nuevo, viejo = _largo(op.ordenar_por_matriz(d), d), _largo(_viejo(d), d)
        gaps_nuevo.append((nuevo - o) / o)
        gaps_viejo.append((viejo - o) / o)
        peor += nuevo > viejo + 1e-9
    assert sum(gaps_nuevo) < sum(gaps_viejo)
    assert max(gaps_nuevo) < max(gaps_viejo)
    assert peor <= 3  # casi nunca peor que el método anterior (la búsqueda local no es monótona entre inicios)


def test_la_mayoria_de_las_instancias_pequenas_quedan_en_el_optimo():
    en_optimo = sum(abs(_largo(op.ordenar_por_matriz(d), d) - _optimo(d)) < 1e-9
                    for d in (_matriz_de_calles(8, s) for s in range(60)))
    assert en_optimo >= 54


def test_2opt_puede_cambiar_el_inicio_del_camino_abierto():
    # El camino 1-0-2-3 (inicio en el medio) se arregla invirtiendo el prefijo: 0-1-... no; el óptimo es 0-1-2-3.
    d = [[0, 1, 2, 3], [1, 0, 1, 2], [2, 1, 0, 1], [3, 2, 1, 0]]
    assert _largo(op._two_opt_abierto([1, 0, 2, 3], [list(map(float, f)) for f in d]), d) == 3


def test_or_opt_reubica_un_paradero_aislado():
    # 0-1-2-3 en línea y el 4 pegado al 1: visitarlo entre 1 y 2 evita el desvío final.
    d = [[0, 1, 2, 3, 1.5], [1, 0, 1, 2, 0.5], [2, 1, 0, 1, 1.5], [3, 2, 1, 0, 2.5], [1.5, 0.5, 1.5, 2.5, 0]]
    d = [list(map(float, f)) for f in d]
    antes = [0, 1, 2, 3, 4]
    despues = op._or_opt(antes[:], d)
    assert _largo(despues, d) < _largo(antes, d) - 1e-9 and sorted(despues) == [0, 1, 2, 3, 4]


def test_es_determinista_y_no_toca_el_orden_de_entrada():
    d = _matriz_de_calles(12, 7)
    a = op.ordenar_por_matriz(d)
    assert a == op.ordenar_por_matriz([f[:] for f in d]) and sorted(a) == list(range(12))


def test_los_inicios_se_limitan_por_config(monkeypatch):
    d = _matriz_de_calles(12, 3)
    monkeypatch.setattr(settings, "orden_inicios_max", 1)
    una = op.ordenar_por_matriz(d)
    monkeypatch.setattr(settings, "orden_inicios_max", 12)
    todas = op.ordenar_por_matriz(d)
    assert _largo(todas, d) <= _largo(una, d) + 1e-9


def test_ordenar_paradas_devuelve_el_mejor_de_los_inicios_probados():
    coords = [(4.7 + i * 0.013 % 0.05, -74.2 - (i * 7 % 11) * 0.011) for i in range(14)]
    o = op.ordenar_paradas(coords)
    assert sorted(o) == list(range(14))
    assert distancia_total_km([coords[i] for i in o]) <= distancia_total_km([coords[i] for i in _viejo(op.matriz_km(coords))]) + 1e-9
