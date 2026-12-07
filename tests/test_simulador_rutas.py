
import itertools

import pandas as pd
import pytest

from app.core.config import settings
from app.services.distancia import haversine_km
from app.services.simulador_rutas import (
    Bus,
    catalogo_buses,
    construir_rutas,
    construir_rutas_voraz,
    demanda_por_paradero,
    elegir_bus,
    simular,
)

BUSES = [Bus("MICRO", 19, 315000.0), Bus("BUSETA", 25, 378000.0), Bus("BUS", 40, 458000.0)]
FINCA = (4.70, -74.10)  # destino de prueba: la ruta termina aquí


def _dem(filas):
    """filas = [(parada_id, personas, lat, lon)] -> demanda de una sola finca."""
    return pd.DataFrame(filas, columns=["parada_id", "personas", "lat", "lon"])


def _km_total(dem, ruta, destino):
    coords = {r.parada_id: (r.lat, r.lon) for r in dem.itertuples()}
    tramos = list(itertools.pairwise(ruta))
    km = sum(haversine_km(coords[a], coords[b]) for a, b in tramos)
    return km + haversine_km(coords[ruta[-1]], destino)


def test_catalogo_buses_usa_mediana_regular_y_capacidad():
    tarifas = pd.DataFrame(
        [("BUS", 40, 400000, "REGULAR"), ("BUS", 40, 500000, "REGULAR"),
         ("BUS", 40, 999999, "FESTIVOS"), ("MICRO", 19, 300000, "REGULAR")],
        columns=["tipo_vehiculo", "capacidad", "tarifa", "tipo_tarifa"],
    )
    buses = {b.tipo: b for b in catalogo_buses(tarifas)}
    assert buses["BUS"] == Bus("BUS", 40, 450000.0)  # mediana de REGULAR, sin FESTIVOS
    assert buses["MICRO"].capacidad == 19


def test_demanda_agrupa_por_paradero_y_finca():
    empleados = pd.DataFrame({"parada_id": [1, 1, 1, 2, None],
                              "cod_nivel2": [86, 86, 87, 86, 86]})
    paradas = pd.DataFrame({"parada_id": [1, 2, 3], "nombre": ["A", "B", "C"],
                            "lat": [4.7, 4.8, 4.9], "lon": [-74.2, -74.3, -74.4]})
    dem = demanda_por_paradero(empleados, paradas)
    por = {(r.parada_id, r.cod_nivel2): r.personas for r in dem.itertuples()}
    assert por == {(1, 86): 2, (1, 87): 1, (2, 86): 1}
    assert 3 not in set(dem["parada_id"])  # sin personas no entra


def test_elegir_bus_minimiza_costo_total_no_el_bus_mas_grande():
    # 19 personas: un MICRO basta y cuesta menos que un BUS de 40 plazas.
    bus, n, costo = elegir_bus(19, BUSES)
    assert (bus.tipo, n, costo) == ("MICRO", 1, 315000.0)
    # 45 personas: BUSETA x2 = 756000 < BUS x2 = 916000 < MICRO x3 = 945000.
    bus, n, costo = elegir_bus(45, BUSES)
    assert (bus.tipo, n) == ("BUSETA", 2)
    assert costo == pytest.approx(756000.0)


def test_construir_rutas_asigna_cada_parada_una_vez_o_la_marca_sin_servicio():
    # Paradas cerca de la finca y una lejana (fuera de 25 km): esa queda sin servicio.
    dem = _dem([(i, 5, 4.70, -74.10 - i * 0.02) for i in range(1, 9)] + [(99, 5, 5.2, -74.1)])
    rutas, sin = construir_rutas(dem, FINCA, 25.0, 60.0, BUSES)
    asignadas = [p for ruta, _ in rutas for p in ruta]
    assert sorted(asignadas + sin) == sorted(dem["parada_id"])
    assert len(asignadas) == len(set(asignadas))
    assert sin == [99]


def test_construir_rutas_respeta_tiempo_maximo_incluido_el_tramo_a_la_finca():
    # Paradas en línea hacia el oeste, cada una ~6,5 km de la siguiente y la finca
    # al este de la primera. Parada i queda a ~6,5·i km de la finca: 1, 2 y 3 son
    # alcanzables (3 ~19,6 km), 4, 5 y 6 quedan fuera de 25 km.
    dem = _dem([(i, 5, 4.70, -74.10 - i * 0.06) for i in range(1, 7)])
    max_km = settings.velocidad_bus_kmh * settings.tiempo_max_viaje_min / 60
    rutas, sin = construir_rutas(dem, FINCA, settings.velocidad_bus_kmh,
                                 settings.tiempo_max_viaje_min, BUSES)
    assert sorted(sin) == [4, 5, 6]
    # ruta 1 = [1, 2] (19,5 km); con 3 el tramo final supera 25 km => ruta 2 = [3]
    assert sorted(len(r) for r, _ in rutas) == [1, 2]
    for ruta, km in rutas:
        assert km <= max_km + 1e-9
        assert km == pytest.approx(_km_total(dem, ruta, FINCA))  # incluye tramo final


def test_construir_rutas_fusiona_si_baja_el_costo_de_buses():
    # Dos grupos de 10 personas: separados son 2 MICRO (630000); juntos, 1 BUSETA (378000).
    dem = _dem([(1, 10, 4.70, -74.11), (2, 10, 4.70, -74.12)])
    rutas, _ = construir_rutas(dem, FINCA, 25.0, 60.0, BUSES)
    assert [sorted(r) for r, _ in rutas] == [[1, 2]]


def test_construir_rutas_no_fusiona_si_supera_el_recorrido():
    # Dos paraderos a ~20 km de la finca, en lados opuestos: juntos no caben en 25 km.
    dem = _dem([(1, 10, 4.70, -74.10 - 0.18), (2, 10, 4.70, -74.10 + 0.18)])
    rutas, sin = construir_rutas(dem, FINCA, 25.0, 60.0, BUSES)
    assert len(rutas) == 2 and sin == []


def test_simular_cuadra_personas_buses_y_costo_por_finca():
    empleados = pd.DataFrame({"parada_id": [1] * 45 + [2] * 3,
                              "cod_nivel2": [86] * 48})
    paradas = pd.DataFrame({"parada_id": [1, 2], "nombre": ["A", "B"],
                            "lat": [4.70, 4.705], "lon": [-74.11, -74.11]})
    tarifas = pd.DataFrame(
        [("MICRO", 19, 315000, "REGULAR"), ("BUSETA", 25, 378000, "REGULAR"),
         ("BUS", 40, 458000, "REGULAR")],
        columns=["tipo_vehiculo", "capacidad", "tarifa", "tipo_tarifa"],
    )
    rutas, sin = simular(empleados, paradas, tarifas, 25.0, 60.0, {86: FINCA})
    assert rutas["personas"].sum() == 48
    assert sin.empty
    assert (rutas["buses"] * rutas["capacidad"] >= rutas["personas"]).all()
    tarifa_de = {"MICRO": 315000, "BUSETA": 378000, "BUS": 458000}
    assert (rutas["costo_total"] == rutas["buses"] * rutas["tipo_bus"].map(tarifa_de)).all()
    assert (rutas["finca"] == 86).all()


@pytest.mark.skipif(not (settings.processed_dir / "empleados.csv").exists(),
                    reason="falta data/processed (correr run_etl.py)")
def test_simulador_datos_reales_cubre_a_todos_con_destino():
    e = pd.read_csv(settings.processed_dir / "empleados.csv")
    p = pd.read_csv(settings.processed_dir / "paradas.csv")
    t = pd.read_csv(settings.processed_dir / "tarifas.csv")
    yarumo = (4.804296, -74.2466673)  # punto "Yarumo" del KML (fincas_sunshine.kml)
    rutas, sin = simular(e, p, t, settings.velocidad_bus_kmh, settings.tiempo_max_viaje_min,
                         {86: yarumo})
    en_yarumo = e[e["cod_nivel2"] == 86]
    assert rutas["personas"].sum() + sin["personas"].sum() == len(en_yarumo)
    max_km = settings.velocidad_bus_kmh * settings.tiempo_max_viaje_min / 60
    assert (rutas["km"] <= max_km + 1e-6).all()


# --- voraz con tope de capacidad -------------------------------------------------
def _dem_voraz():
    # 12 paraderos de 7 personas en abanico cerca de la finca + uno lejano (sin servicio)
    filas = [(i, 7, 4.70 + 0.01 * (i % 3), -74.10 - 0.01 * i) for i in range(1, 13)]
    return _dem(filas + [(99, 5, 5.2, -74.1)])


def test_voraz_respeta_capacidad_maxima_cobertura_y_recorrido():
    dem = _dem_voraz()
    rutas, sin = construir_rutas_voraz(dem, FINCA, 25.0, 60.0, BUSES)
    por = dict(zip(dem["parada_id"], dem["personas"]))
    asignadas = [p for r, _ in rutas for p in r]
    assert sin == [99]
    assert sorted(asignadas + sin) == sorted(dem["parada_id"])
    assert len(asignadas) == len(set(asignadas))
    cap = max(b.capacidad for b in BUSES)
    for ruta, km in rutas:
        carga = sum(por[p] for p in ruta)
        assert carga <= cap
        assert elegir_bus(carga, BUSES)[1] == 1  # un solo bus por ruta
        assert km <= 25.0 + 1e-9
        assert km == pytest.approx(_km_total(dem, ruta, FINCA))


def test_voraz_tope_sale_del_catalogo_no_es_40_fijo():
    dem = _dem([(i, 7, 4.70, -74.10 - i * 0.005) for i in range(1, 7)])
    chico = [Bus("MICRO", 19, 315000.0)]
    rutas, _ = construir_rutas_voraz(dem, FINCA, 25.0, 60.0, chico)
    assert all(sum(7 for _ in r) <= 19 for r, _ in rutas) and len(rutas) == 3


def test_voraz_es_determinista():
    dem = _dem_voraz()
    assert construir_rutas_voraz(dem, FINCA, 25.0, 60.0, BUSES) == \
        construir_rutas_voraz(dem, FINCA, 25.0, 60.0, BUSES)


def test_simular_heuristica_elige_la_de_menor_costo_por_finca():
    empleados = pd.DataFrame({"parada_id": [i for i in range(1, 13) for _ in range(7)],
                              "cod_nivel2": [86] * 84})
    paradas = pd.DataFrame({"parada_id": list(range(1, 13)), "nombre": ["x"] * 12,
                            "lat": [4.70 + 0.01 * (i % 3) for i in range(1, 13)],
                            "lon": [-74.10 - 0.01 * i for i in range(1, 13)]})
    tarifas = pd.DataFrame(
        [("MICRO", 19, 315000, "REGULAR"), ("BUSETA", 25, 378000, "REGULAR"),
         ("BUS", 40, 458000, "REGULAR")],
        columns=["tipo_vehiculo", "capacidad", "tarifa", "tipo_tarifa"])
    rutas, _ = simular(empleados, paradas, tarifas, 25.0, 60.0, {86: FINCA})
    d = demanda_por_paradero(empleados, paradas)
    costo = lambda f: sum(elegir_bus(sum(7 for _ in r), BUSES_T)[2] for r, _ in f(d, FINCA, 25.0, 60.0, BUSES_T)[0])
    BUSES_T = catalogo_buses(tarifas)
    assert rutas["costo_total"].sum() == min(costo(construir_rutas), costo(construir_rutas_voraz))


# --- Caracterización de Clarke-Wright + reubicación (C9a) ---
# Resultados fijados ANTES de cachear km_de/costo_de: la optimización de rendimiento no puede
# cambiar ni las rutas, ni su orden, ni los km.

_BUSES_CW = [Bus("MICRO", 19, 315000.0), Bus("BUSETA", 25, 378000.0), Bus("BUS", 40, 458000.0)]
_FINCA_CW = (4.70, -74.10)

_REFERENCIA_N15 = {
    1: [([1, 2, 3, 6], 22.045115), ([4, 5, 11], 20.732699), ([7, 9], 15.110777),
        ([8, 10], 13.001466), ([13, 14], 20.347054), ([15, 12], 10.776796)],
    2: [([1, 2, 5], 21.566003), ([3, 4, 6], 23.446062), ([10, 11, 15], 18.005887),
        ([13, 7, 8, 9, 12, 14], 22.024991)],
    3: [([1, 2, 5, 7], 22.727891), ([3, 4], 20.459492), ([6, 8], 23.816868),
        ([9, 15], 16.015982), ([10, 11], 11.636475), ([12, 13, 14], 24.838691)],
}


def _instancia_cw(semilla, n):
    import random

    r = random.Random(semilla)
    return pd.DataFrame(
        [(i, r.randint(2, 14), 4.70 + r.uniform(-.08, .08), -74.10 + r.uniform(-.08, .08))
         for i in range(1, n + 1)], columns=["parada_id", "personas", "lat", "lon"])


def _optimo_fijo(ruta, dem, destino):
    """Fuerza bruta: km del mejor orden de ``ruta`` que termina en la finca (solo para rutas chicas)."""
    import itertools as it

    from app.services.distancia import haversine_km

    coords = {r.parada_id: (r.lat, r.lon) for r in dem.itertuples()}
    def largo(orden):
        pts = [coords[p] for p in orden] + [destino]
        return sum(haversine_km(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
    return min(largo(o) for o in it.permutations(ruta))


@pytest.mark.parametrize("semilla", [1, 2, 3])
def test_clarke_wright_n15_mismas_rutas_y_cada_orden_es_el_exacto(semilla):
    # El orden de cada ruta es el exacto hacia la finca (las construcciones decidían factibilidad con el
    # orden de concatenación, que es una cota superior). Partición y costo no cambian; el km sí puede bajar.
    dem = _instancia_cw(semilla, 15)
    rutas, sin = construir_rutas(dem, _FINCA_CW, 25.0, 60.0, _BUSES_CW)
    assert sin == []
    ref = _REFERENCIA_N15[semilla]
    assert sorted(sorted(r) for r, _ in rutas) == sorted(sorted(r) for r, _ in ref)
    km_ref = {tuple(sorted(r)): km for r, km in ref}
    for r, km in rutas:
        assert km <= km_ref[tuple(sorted(r))] + 1e-5  # la referencia está redondeada a 6 decimales
        assert km == pytest.approx(_optimo_fijo(r, dem, _FINCA_CW), abs=1e-9)


def test_clarke_wright_n40_conserva_particion_y_costo_y_baja_el_km():
    dem = _instancia_cw(1, 40)
    rutas, _ = construir_rutas(dem, _FINCA_CW, 25.0, 60.0, _BUSES_CW)
    por = dict(zip(dem["parada_id"], dem["personas"]))
    assert len(rutas) == 16
    assert sum(elegir_bus(sum(por[p] for p in r), _BUSES_CW)[2] for r, _ in rutas) == 5435000.0
    # Antes (orden de concatenación): 286,61465 km. Con el orden exacto por ruta: 267,38629 km.
    assert sum(km for _, km in rutas) == pytest.approx(267.3862872, abs=1e-6)
    assert sorted(len(r) for r, _ in rutas) == [2] * 11 + [3, 3, 4, 4, 4]


# --- Variante con tiempo de viaje en el costo (costo_minuto_persona, simulador_rutas._Evaluador) ---

def test_minutos_persona_cuentan_desde_cada_paradero_en_el_orden_exacto():
    from app.services.distancia import haversine_km, metrica
    from app.services.simulador_rutas import _Evaluador

    # Finca al sur; parada 1 a ~1 km, parada 2 a ~2 km: el orden exacto es 2 -> 1 -> finca.
    coords = {1: (4.709, -74.10), 2: (4.718, -74.10)}
    destino = (4.70, -74.10)
    m = metrica(25.0)
    ev = _Evaluador(coords, destino, m, {1: 3, 2: 5}, _BUSES_CW, 0.0)
    tramo_2_1 = haversine_km(coords[2], coords[1]) / 25 * 60
    tramo_1_fin = haversine_km(coords[1], destino) / 25 * 60
    assert ev.secuencia([1, 2]) == (2, 1)
    assert ev.minutos_persona([1, 2]) == pytest.approx(5 * (tramo_2_1 + tramo_1_fin) + 3 * tramo_1_fin, rel=1e-9)


def test_con_lambda_cero_el_costo_es_el_de_buses_y_con_lambda_suma_minutos_persona():
    from app.services.distancia import metrica
    from app.services.simulador_rutas import _Evaluador

    coords = {1: (4.709, -74.10), 2: (4.718, -74.10)}
    destino = (4.70, -74.10)
    m = metrica(25.0)
    carga = {1: 3, 2: 5}
    bus = elegir_bus(8, _BUSES_CW)[2]
    assert _Evaluador(coords, destino, m, carga, _BUSES_CW, 0.0).costo([1, 2]) == bus
    ev = _Evaluador(coords, destino, m, carga, _BUSES_CW, 10.0)
    assert ev.costo([1, 2]) == pytest.approx(bus + 10.0 * ev.minutos_persona([1, 2]), rel=1e-12)


def test_costo_objetivo_con_lambda_cero_es_la_suma_de_buses(monkeypatch):
    from app.services.simulador_rutas import costo_objetivo

    dem = _instancia_cw(1, 15)
    rutas, _ = construir_rutas(dem, _FINCA_CW, 25.0, 60.0, _BUSES_CW)
    por = dict(zip(dem["parada_id"], dem["personas"]))
    monkeypatch.setattr(settings, "costo_minuto_persona", 0.0)
    esperado = sum(elegir_bus(sum(por[p] for p in r), _BUSES_CW)[2] for r, _ in rutas)
    assert costo_objetivo(rutas, dem, _FINCA_CW, 25.0, _BUSES_CW) == pytest.approx(esperado)
