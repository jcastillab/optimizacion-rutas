"""Laboratorio de simulación (app/services/laboratorio.py): funciones puras sobre escenarios sintéticos.

Cubre: escenario determinista por semilla, curva de costo de bus escalonada, agrupar nunca cuesta más,
fusión de paraderos (solo dentro de la finca, el ancla no se absorbe), cobertura greedy con residencias
(la cota (1 - 1/e) solo se comprueba en una semilla fija; no está garantizada por construcción), barridos
(solo velocidad_kmh, tiempo_max_min, radio_cluster_km) con tendencia y saltos sobre valores ordenados,
aviso de costo_minuto_persona, invariantes de personas y minutos, línea recta aunque la app mida por
carretera, y ninguna escritura en la base.

Si el módulo aún no existe, cada prueba falla con un mensaje explícito (no con ImportError).
"""

from __future__ import annotations

import itertools
import math

import pandas as pd
import pytest

from app.core.config import settings
from app.services.distancia import haversine_km
from app.services.simulador_rutas import catalogo_buses, elegir_bus


def _lab():
    try:
        from app.services import laboratorio
    except ImportError as e:  # módulo pendiente de implementar (no es un error de sintaxis)
        pytest.fail(f"falta el módulo app/services/laboratorio.py: {e}", pytrace=False)
    return laboratorio


def _params(**cambios):
    """Parámetros con la forma del cuerpo de POST /api/laboratorio/ejecutar, pequeños y fijos."""
    base = {"semilla": 7, "n_fincas": 3, "n_paraderos": 8, "n_personas": 60,
            "velocidad_kmh": 25.0, "tiempo_max_min": 60.0,
            "agrupar": False, "radio_cluster_km": 3.0, "max_fincas": 4,
            "radio_fusion_m": 300, "k_nuevos": 2, "radio_cobertura_m": 400, "barrido": None}
    base.update(cambios)
    return base


# --- escenario sintético ----------------------------------------------------------------------

def test_escenario_sintetico_es_determinista_con_la_misma_semilla():
    lab = _lab()
    a = lab.escenario_sintetico(11, 3, 8, 50)
    b = lab.escenario_sintetico(11, 3, 8, 50)
    for x, y in zip(a[:3], b[:3]):
        pd.testing.assert_frame_equal(x, y)
    assert a[3] == b[3]


def test_escenario_sintetico_cambia_con_otra_semilla():
    lab = _lab()
    a = lab.escenario_sintetico(11, 3, 8, 50)
    b = lab.escenario_sintetico(12, 3, 8, 50)
    assert not a[1].equals(b[1])  # paraderos distintos
    assert a[3] != b[3]           # fincas distintas


def test_escenario_sintetico_tiene_los_tamanos_pedidos_y_ningun_dato_personal():
    empleados, paradas, tarifas, destinos = _lab().escenario_sintetico(5, 3, 8, 50)
    assert len(empleados) == 50  # una fila por persona
    assert len(paradas) == 8 and paradas["parada_id"].is_unique
    assert len(destinos) == 3
    assert set(empleados["parada_id"]) <= set(paradas["parada_id"])
    assert set(empleados["cod_nivel2"]) <= set(destinos)
    assert empleados["parada_id"].notna().all()
    assert {"residencia_lat", "residencia_lon"} <= set(empleados.columns)
    assert not {"identificacion", "nombre", "cedula"} & set(empleados.columns)
    assert {"tipo_vehiculo", "capacidad", "tarifa", "tipo_tarifa"} <= set(tarifas.columns)
    assert len(tarifas) >= 1 and (tarifas["tipo_tarifa"] == "REGULAR").all()


# --- curvas de costo de bus ----------------------------------------------------------------------

def test_curva_de_costo_de_bus_es_escalonada_y_no_decrece():
    curva = _lab().ejecutar_escenario(_params())["curvas"]["costo_bus_por_personas"]
    personas = [p["personas"] for p in curva]
    costos = [p["costo"] for p in curva]
    assert personas == list(range(1, len(curva) + 1)) and len(curva) >= 2
    assert all(a <= b for a, b in zip(costos, costos[1:]))
    assert len(set(costos)) >= 2  # hay escalones: no es una constante


def test_curva_de_costo_usa_elegir_bus_de_flota_de_un_solo_tipo_y_costo_por_persona():
    lab = _lab()
    _, _, tarifas, _ = lab.escenario_sintetico(7, 3, 8, 60)
    buses = catalogo_buses(tarifas)
    curvas = lab.ejecutar_escenario(_params())["curvas"]
    for p in curvas["costo_bus_por_personas"]:
        bus, _, costo = elegir_bus(p["personas"], buses)
        assert p["costo"] == pytest.approx(costo) and p["tipo_bus"] == bus.tipo
    for p in curvas["costo_por_persona"]:
        costo = next(q["costo"] for q in curvas["costo_bus_por_personas"] if q["personas"] == p["personas"])
        assert p["costo_por_persona"] == pytest.approx(costo / p["personas"])


def test_tiempo_vs_distancia_es_lineal_a_la_velocidad_elegida():
    curva = _lab().ejecutar_escenario(_params(velocidad_kmh=40.0))["curvas"]["tiempo_vs_distancia"]
    por_km = {round(p["km"], 6): p["minutos"] for p in curva}
    assert min(por_km) == 0 and max(por_km) == 20
    assert por_km[0] == pytest.approx(0.0)
    assert por_km[10] == pytest.approx(15.0)  # 10 km a 40 km/h
    assert por_km[20] == pytest.approx(30.0)  # 20 km a 40 km/h (tiempo de parada = 0 en pruebas)


# --- agrupamiento de fincas (enlace completo) -----------------------------------------------------

@pytest.mark.parametrize("semilla", [1, 2, 3, 4, 5])
def test_agrupar_nunca_cuesta_mas_que_no_agrupar(semilla):
    lab = _lab()
    sin = lab.ejecutar_escenario(_params(semilla=semilla, n_fincas=4, n_personas=80, agrupar=False))
    con = lab.ejecutar_escenario(_params(semilla=semilla, n_fincas=4, n_personas=80, agrupar=True))
    assert con["solucion"]["costo_total"] <= sin["solucion"]["costo_total"]


def test_agrupamiento_reporta_costos_con_sin_clusters_y_ahorro():
    lab = _lab()
    sin = lab.ejecutar_escenario(_params(semilla=2, n_fincas=4, n_personas=80, agrupar=False))
    con = lab.ejecutar_escenario(_params(semilla=2, n_fincas=4, n_personas=80, agrupar=True))
    ag = con["agrupamiento"]
    assert ag["costo_con_clusters"] <= ag["costo_sin_clusters"]
    assert ag["ahorro"] == pytest.approx(ag["costo_sin_clusters"] - ag["costo_con_clusters"])
    assert con["solucion"]["costo_total"] == pytest.approx(ag["costo_con_clusters"])
    assert sin["solucion"]["costo_total"] == pytest.approx(ag["costo_sin_clusters"])
    fincas = [f for grupo in ag["clusters"] for f in grupo]
    assert len(fincas) == len(set(fincas)) == 4  # cada finca en un solo cluster


# --- fusión de paraderos (solo dentro de la misma finca) ------------------------------------------

PARADAS_FUSION = pd.DataFrame({"parada_id": [1, 2, 3], "nombre": ["P1", "P2", "P3"],
                               "lat": [4.8000, 4.8003, 4.9000], "lon": [-74.2000, -74.2000, -74.2000]})


def test_fusion_solo_dentro_de_la_misma_finca():
    lab = _lab()
    # P2 (5 personas, ~33 m de P1) es de otra finca: no se absorbe aunque esté cerca
    empleados = pd.DataFrame({"cod_nivel2": [1] * 10 + [2] * 5 + [1] * 4,
                              "parada_id": [1] * 10 + [2] * 5 + [3] * 4})
    f = lab.fusionar_paraderos(empleados, PARADAS_FUSION, 300)
    assert f["paraderos_antes"] == 3 and f["paraderos_despues"] == 3
    assert f["personas_que_caminan"] == 0


def test_fusion_absorbe_en_el_ancla_sin_que_el_ancla_camine():
    lab = _lab()
    empleados = pd.DataFrame({"cod_nivel2": [1] * 10 + [1] * 5 + [1] * 4,
                              "parada_id": [1] * 10 + [2] * 5 + [3] * 4})
    f = lab.fusionar_paraderos(empleados, PARADAS_FUSION, 300)
    assert f["paraderos_antes"] == 3 and f["paraderos_despues"] == 2  # P2 absorbido en P1
    assert f["personas_que_caminan"] == 5  # solo las de P2; las 10 del ancla no caminan
    assert 25 <= f["caminata_max_m"] <= 40  # P2 está a ~33 m de P1
    assert f["caminata_media_m"] <= f["caminata_max_m"]
    assert {"costo_antes", "costo_despues"} <= set(f)  # costo de re-simular con la demanda fusionada


def test_fusion_nunca_hace_caminar_mas_que_el_radio_y_no_aumenta_paraderos():
    lab = _lab()
    empleados, paradas, _, _ = lab.escenario_sintetico(3, 2, 10, 60)
    for radio in (0, 150, 500, 2000):
        f = lab.fusionar_paraderos(empleados, paradas, radio)
        assert f["paraderos_despues"] <= f["paraderos_antes"]
        assert f["caminata_max_m"] <= radio + 1e-6
    cero = lab.fusionar_paraderos(empleados, paradas, 0)
    assert cero["paraderos_despues"] == cero["paraderos_antes"] and cero["personas_que_caminan"] == 0


# --- nuevos paraderos: cobertura por residencia (greedy) -------------------------------------------

def _residencias(filas):
    """filas = [(lat, lon, n)]: n personas que viven en ese punto."""
    lat, lon = [], []
    for la, lo, n in filas:
        lat += [la] * n
        lon += [lo] * n
    return pd.DataFrame({"cod_nivel2": [1] * len(lat), "parada_id": [1] * len(lat),
                         "residencia_lat": lat, "residencia_lon": lon})


def test_cobertura_no_decrece_al_subir_k_y_k_cero_no_cubre_nada():
    lab = _lab()
    empleados, _, _, _ = lab.escenario_sintetico(4, 3, 10, 80)
    cub = [lab.proponer_paraderos(empleados, k, 400)["cubierto_pct"] for k in range(0, 5)]
    assert cub[0] == 0
    assert all(a <= b for a, b in zip(cub, cub[1:]))
    assert all(0 <= c <= 100 for c in cub)
    cero = lab.proponer_paraderos(empleados, 0, 400)
    assert cero["propuestas"] == [] and cero["cubierto_pct"] == 0


def test_greedy_elige_primero_la_residencia_con_mas_personas_cubiertas():
    lab = _lab()
    empleados = _residencias([(4.80, -74.20, 10), (4.85, -74.20, 3)])  # 13 personas, dos puntos lejanos
    r1 = lab.proponer_paraderos(empleados, 1, 400)
    assert len(r1["propuestas"]) == 1
    p = r1["propuestas"][0]
    assert p["lat"] == pytest.approx(4.80) and p["personas_nuevas"] == 10
    assert r1["cubierto_pct"] == pytest.approx(100 * 10 / 13, abs=0.01)
    r2 = lab.proponer_paraderos(empleados, 2, 400)
    assert r2["cubierto_pct"] == pytest.approx(100.0)
    assert r2["propuestas"][1]["personas_nuevas"] == 3


def test_greedy_en_semilla_fija_cubre_al_menos_1_menos_1_sobre_e_del_optimo():
    # Comprobación empírica en una semilla fija, NO una garantía: el greedy restringe las candidatas a residencias
    # de personas no cubiertas, así que la cota (1 - 1/e) no está asegurada por construcción.
    lab = _lab()
    empleados, _, _, _ = lab.escenario_sintetico(4, 2, 6, 14)
    radio_m = 800
    puntos = list(zip(empleados["residencia_lat"], empleados["residencia_lon"]))
    n = len(puntos)
    # cubre[j] = personas a <= radio de la residencia j (candidatas = residencias)
    cubre = [{i for i, p in enumerate(puntos) if haversine_km(c, p) * 1000 <= radio_m} for c in puntos]
    for k in (1, 2):
        optimo = max(len(set().union(*(cubre[j] for j in combo))) for combo in itertools.combinations(range(n), k))
        obtenido = lab.proponer_paraderos(empleados, k, radio_m)["cubierto_pct"] / 100 * n
        assert obtenido >= (1 - 1 / math.e) * optimo - 1e-9


# --- barridos: tendencia y saltos sobre valores ordenados ---------------------------------------------

@pytest.mark.parametrize("parametro, valores", [
    ("velocidad_kmh", [15.0, 25.0, 40.0]),
    ("tiempo_max_min", [10, 30, 60]),
    ("radio_cluster_km", [0.0, 1.0, 3.0]),
])
def test_barrido_devuelve_una_fila_por_valor_con_tendencia_y_saltos_coherentes(parametro, valores):
    b = _lab().ejecutar_escenario(_params(barrido={"parametro": parametro, "valores": valores}))["barrido"]
    assert b["parametro"] == parametro
    assert [f["valor"] for f in b["filas"]] == valores  # filas en el orden pedido
    for f in b["filas"]:
        assert {"costo_total", "buses", "personas_sin_servicio", "rutas"} <= set(f)
    assert "monotono" not in b
    assert b["tendencia"] in {"baja", "sube", "mixta", "constante"}
    # Los saltos son exactamente los pares consecutivos (en orden ascendente) donde el costo sube.
    pares = sorted((f["valor"], f["costo_total"]) for f in b["filas"])
    esperados = [(v1, v2) for (v1, c1), (v2, c2) in zip(pares, pares[1:])
                 if c2 - c1 > settings.laboratorio_tolerancia_costo_cop]
    assert [(s["desde"], s["hasta"]) for s in b["saltos"]] == esperados
    for s in b["saltos"]:
        assert s["subida"] == pytest.approx(s["costo_hasta"] - s["costo_desde"])
        assert s["subida"] > 0


@pytest.mark.parametrize("pares, esperada, n_saltos", [
    ([(1, 10), (2, 20), (3, 30)], "sube", 2),
    ([(1, 30), (2, 20), (3, 10)], "baja", 0),       # el orden de entrada no importa: se ordena por valor
    ([(3, 10), (1, 30), (2, 20)], "baja", 0),
    ([(1, 10), (2, 10), (3, 10)], "constante", 0),
    ([(1, 10), (2, 20), (3, 5)], "mixta", 1),
    ([(1, 10), (2, 10), (3, 20)], "sube", 1),       # un paso plano no cuenta como bajada
    ([(7, 99)], "constante", 0),                   # un solo valor: sin pares que comparar
    ([(1, 10), (1, 50), (2, 30)], "baja", 0),       # valores repetidos: el empate 1→1 no cuenta; 50→30 baja
])
def test_tendencia_ordena_por_valor_y_separa_subidas_de_bajadas(pares, esperada, n_saltos):
    tendencia, saltos = _lab()._tendencia(pares, tolerancia=0.01)
    assert tendencia == esperada
    assert len(saltos) == n_saltos


def test_tendencia_ignora_cambios_dentro_de_la_tolerancia():
    tendencia, saltos = _lab()._tendencia([(1, 100.0), (2, 100.004)], tolerancia=0.01)
    assert tendencia == "constante" and saltos == []


def test_barrido_de_un_solo_valor_es_constante():
    b = _lab().ejecutar_escenario(_params(barrido={"parametro": "tiempo_max_min", "valores": [30]}))["barrido"]
    assert b["tendencia"] == "constante" and b["saltos"] == []


def test_barrer_rechaza_parametros_fuera_de_los_permitidos():
    lab = _lab()
    for parametro in ("parametro_inventado", "costo_minuto_persona"):
        with pytest.raises(ValueError):
            lab.barrer(_params(), parametro, [1])


def test_ejecutar_sin_barrido_no_trae_barrido():
    assert _lab().ejecutar_escenario(_params())["barrido"] is None


# --- invariantes de todo escenario ------------------------------------------------------------------

def test_personas_servidas_mas_sin_servicio_es_el_total():
    lab = _lab()
    for tiempo in (10.0, 60.0):
        res = lab.ejecutar_escenario(_params(tiempo_max_min=tiempo, n_personas=80))
        servidas = sum(r["personas"] for r in res["solucion"]["rutas"])
        sin = sum(s["personas"] for s in res["solucion"]["sin_servicio"])
        assert servidas + sin == 80


@pytest.mark.parametrize("agrupar", [False, True])
def test_ningun_minuto_de_viaje_pasa_del_tiempo_maximo(agrupar):
    res = _lab().ejecutar_escenario(_params(tiempo_max_min=20.0, agrupar=agrupar, n_fincas=4, n_personas=80))
    assert res["solucion"]["rutas"]
    for r in res["solucion"]["rutas"]:
        assert r["minutos_max"] <= 20.0 + 1e-6


# --- línea recta y sin base de datos ----------------------------------------------------------------

def test_el_laboratorio_no_consulta_el_mapa_vial_y_da_lo_mismo_que_en_recta(monkeypatch):
    lab = _lab()
    from app.services import carretera

    monkeypatch.setattr(settings, "modo_distancia", "haversine")
    recta = lab.ejecutar_escenario(_params(agrupar=True))

    monkeypatch.setattr(settings, "modo_distancia", "carretera")

    def _motor_caido(*_a, **_k):
        raise RuntimeError("motor vial caído: el laboratorio no debe llamarlo")

    monkeypatch.setattr(carretera, "obtener", _motor_caido)
    monkeypatch.setattr(carretera, "motor_disponible", lambda: None)
    carretera_res = lab.ejecutar_escenario(_params(agrupar=True))
    assert carretera_res["solucion"] == recta["solucion"]
    assert carretera_res["agrupamiento"] == recta["agrupamiento"]
    assert carretera_res["curvas"] == recta["curvas"]


def test_avisos_siempre_incluyen_sintetico_y_linea_recta():
    avisos = _lab().ejecutar_escenario(_params())["avisos"]
    assert "Escenario sintético generado con semilla; no representa datos reales" in avisos
    assert any("Distancias en línea recta" in a for a in avisos)


def test_avisos_no_dependen_de_la_config_del_servidor(monkeypatch):
    # El laboratorio fija su propio costo por minuto-persona (por petición): la config del servidor no se avisa.
    monkeypatch.setattr(settings, "costo_minuto_persona", 5.0)
    avisos = _lab().ejecutar_escenario(_params())["avisos"]
    assert len(avisos) == 4
    assert not any("costo_minuto_persona" in a for a in avisos)


# --- costo por minuto-persona por petición (override por contexto, no config) ----------------------

def _params_grandes(**cambios):
    """Escenario fijo (n_fincas 4, 20 paraderos, 120 personas). Los costos de abajo son los del código anterior al
    override (HEAD) medidos en este entorno de pruebas (línea recta, tiempo de parada 0, según el conftest). Con la
    app real (tiempo de parada 1,5 min) los costos son otros: data/baseline_laboratorio_costo_minuto_antes.json."""
    return _params(**{"n_fincas": 4, "n_paraderos": 20, "n_personas": 120, **cambios})


@pytest.mark.parametrize("semilla, agrupar, costo_antes", [
    (1, False, 615000.0), (1, True, 615000.0), (2, False, 570000.0),
    (2, True, 570000.0), (7, False, 585000.0), (11, False, 525000.0), (11, True, 465000.0),
])
def test_costo_minuto_cero_reproduce_el_costo_de_antes(semilla, agrupar, costo_antes):
    lab = _lab()
    por_defecto = lab.ejecutar_escenario(_params_grandes(semilla=semilla, agrupar=agrupar))
    explicito = lab.ejecutar_escenario(_params_grandes(semilla=semilla, agrupar=agrupar, costo_minuto_persona=0.0))
    assert por_defecto["solucion"]["costo_total"] == pytest.approx(costo_antes)
    assert explicito["solucion"] == por_defecto["solucion"]
    assert explicito["solucion"]["costo_minutos_total"] == 0.0


@pytest.mark.parametrize("agrupar", [False, True])
def test_costo_minutos_es_el_valor_por_la_suma_de_minutos_persona(agrupar):
    sol = _lab().ejecutar_escenario(_params_grandes(agrupar=agrupar, costo_minuto_persona=50.0))["solucion"]
    minutos = sum(r["minutos_persona"] for r in sol["rutas"])
    assert minutos > 0
    assert sol["costo_minutos_total"] == pytest.approx(50.0 * minutos)
    for r in sol["rutas"]:
        assert r["costo_minutos"] == pytest.approx(50.0 * r["minutos_persona"])
    # costo_total sigue siendo solo buses; el total con minutos suma el término aparte.
    assert sol["costo_total"] == pytest.approx(sum(r["costo_total"] for r in sol["rutas"]))
    assert sol["costo_total_con_minutos"] == pytest.approx(sol["costo_total"] + sol["costo_minutos_total"])


def test_minutos_persona_de_cada_ruta_son_los_del_evaluador_del_simulador():
    from app.services.distancia import Metrica
    from app.services.simulador_rutas import _Evaluador, catalogo_buses, demanda_por_paradero

    lab = _lab()
    empleados, paradas, tarifas, destinos = lab.escenario_sintetico(7, 4, 20, 120)
    buses = catalogo_buses(tarifas)
    dem = demanda_por_paradero(empleados, paradas)
    sol = lab.ejecutar_escenario(_params_grandes(semilla=7))["solucion"]
    assert sol["rutas"]
    for r in sol["rutas"]:
        assert len(r["fincas"]) == 1  # sin clusters, cada ruta sirve a una finca
        d = dem[dem["cod_nivel2"] == r["fincas"][0]]
        coords = {int(p.parada_id): (p.lat, p.lon) for p in d.itertuples()}
        destino = destinos[r["fincas"][0]]
        ev = _Evaluador(coords, destino, Metrica(25.0), dict(zip(d["parada_id"], d["personas"])), buses, 0.0)
        assert r["minutos_persona"] == pytest.approx(ev.minutos_persona(r["paraderos"]), rel=1e-9)


def test_override_se_aplica_y_se_restaura_con_contexto(monkeypatch):
    from app.services import simulador_rutas as sim

    monkeypatch.setattr(settings, "costo_minuto_persona", 7.0)
    assert sim.costo_minuto_persona_efectivo() == 7.0
    with sim.costo_minuto_forzado(0.0):  # 0 es un override válido: no cae a la config
        assert sim.costo_minuto_persona_efectivo() == 0.0
        with sim.costo_minuto_forzado(3.0):
            assert sim.costo_minuto_persona_efectivo() == 3.0
        assert sim.costo_minuto_persona_efectivo() == 0.0
    assert sim.costo_minuto_persona_efectivo() == 7.0
    with pytest.raises(RuntimeError):
        with sim.costo_minuto_forzado(3.0):
            raise RuntimeError("falla dentro del bloque")
    assert sim.costo_minuto_persona_efectivo() == 7.0


def test_override_no_se_filtra_y_el_laboratorio_no_depende_de_la_config(monkeypatch):
    from app.services import simulador_rutas as sim

    lab = _lab()
    monkeypatch.setattr(settings, "costo_minuto_persona", 0.0)
    limpio = lab.ejecutar_escenario(_params_grandes(agrupar=True))
    con_override = lab.ejecutar_escenario(_params_grandes(agrupar=True, costo_minuto_persona=80.0))
    assert con_override["solucion"]["costo_minutos_total"] > 0
    assert settings.costo_minuto_persona == 0.0
    assert sim.costo_minuto_persona_efectivo() == 0.0
    assert lab.ejecutar_escenario(_params_grandes(agrupar=True))["solucion"] == limpio["solucion"]

    monkeypatch.setattr(settings, "costo_minuto_persona", 25.0)  # la config del servidor no cambia el laboratorio
    assert lab.ejecutar_escenario(_params_grandes(agrupar=True))["solucion"] == limpio["solucion"]
    assert sim.costo_minuto_persona_efectivo() == 25.0  # y fuera del laboratorio el simulador sigue usando la config


def test_el_laboratorio_no_toca_la_base_de_datos(monkeypatch, tmp_path):
    lab = _lab()
    ruta = tmp_path / "app_laboratorio.db"
    monkeypatch.setattr(settings, "db_url", f"sqlite:///{ruta.as_posix()}")
    empleados, paradas, _, _ = lab.escenario_sintetico(1, 2, 4, 10)
    lab.ejecutar_escenario(_params(agrupar=True, barrido={"parametro": "tiempo_max_min", "valores": [30, 60]}))
    lab.proponer_paraderos(empleados, 1, 400)
    lab.fusionar_paraderos(empleados, paradas, 300)
    assert not ruta.exists()
    assert list(tmp_path.iterdir()) == []
