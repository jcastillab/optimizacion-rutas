"""Jornadas y regreso (2.4): horas extra, jornada típica por persona y simulación por jornada/sentido."""

from __future__ import annotations

import pandas as pd
import pytest

from app.services.jornadas import horas_extra, jornada_por_persona, simular_por_jornada
from app.services.simulador_rutas import simular

BUSES = pd.DataFrame({"tipo_tarifa": "REGULAR", "tipo_vehiculo": ["BUS"], "capacidad": [40], "tarifa": [100.0]})
DESTINOS = {1: (4.800, -74.200)}
PARADAS = pd.DataFrame({"parada_id": [10, 11, 12], "nombre": ["A", "B", "C"],
                        "lat": [4.790, 4.792, 4.794], "lon": [-74.200, -74.201, -74.202]})
# jornada_id -> (entrada, salida)
JORNADAS = {1: ("06:00", "14:00"), 2: ("06:00", "16:45"), 3: ("02:00", "11:30")}


def _emp(celdas):
    """celdas: [(finca, paradero, jornada_id | None, personas)]"""
    filas = [{"identificacion": f"{f}-{p}-{j}-{i}", "parada_id": p, "cod_nivel2": f, "jornada_id": j}
             for f, p, j, n in celdas for i in range(n)]
    return pd.DataFrame(filas)


def _sim(emp, sentido="ida", jornadas=False, clusters=None):
    return simular_por_jornada(emp, PARADAS, BUSES, 25.0, 60.0, DESTINOS, JORNADAS, sentido, jornadas, clusters)


# --- horas extra ---------------------------------------------------------------------------------

@pytest.mark.parametrize("entrada, salida, esperado", [
    ("06:00", "14:00", 0.0), ("06:00", "13:30", 0.0), ("06:00", "15:30", 1.5), ("06:00", "16:45", 2.75),
    ("02:00", "12:00", 2.0), ("22:00", "06:00", 0.0),  # cruza la medianoche: 8 h
])
def test_horas_extra_es_lo_que_pasa_de_las_horas_normales(entrada, salida, esperado):
    assert horas_extra(entrada, salida, 8.0) == pytest.approx(esperado)


# --- jornada típica por persona ------------------------------------------------------------------

def _asis(filas):
    return pd.DataFrame(filas, columns=["identificacion_empleado", "hora_inicio", "hora_fin", "asistencia_confirmada"])


def test_la_jornada_de_una_persona_es_la_que_mas_veces_marco():
    a = _asis([("1", "06:00:00", "14:00:00", 1)] * 3 + [("1", "06:00:00", "16:45:00", 1)] * 2)
    assert jornada_por_persona(a) == {"1": ("06:00", "14:00")}


def test_solo_cuentan_las_asistencias_confirmadas_y_si_no_hay_ninguna_se_usan_todas():
    a = _asis([("1", "06:00:00", "14:00:00", 0)] * 4 + [("1", "06:00:00", "16:45:00", 1)]
              + [("2", "02:00:00", "11:30:00", 0)])
    assert jornada_por_persona(a) == {"1": ("06:00", "16:45"), "2": ("02:00", "11:30")}


def test_el_empate_se_resuelve_siempre_igual():
    a = _asis([("1", "06:00:00", "16:45:00", 1), ("1", "06:00:00", "14:00:00", 1)])
    assert jornada_por_persona(a) == {"1": ("06:00", "14:00")}


def test_las_identificaciones_se_normalizan_y_las_filas_sin_hora_se_ignoran():
    a = _asis([(" 7 ", "06:00:00", "14:00:00", 1), ("8", None, None, 1)])
    assert jornada_por_persona(a) == {"7": ("06:00", "14:00")}


# --- simulación por jornada y sentido -------------------------------------------------------------

def test_por_defecto_es_la_ida_de_siempre():
    emp = _emp([(1, 10, 1, 10), (1, 11, 2, 10)])
    base, sb = simular(emp, PARADAS, BUSES, 25.0, 60.0, DESTINOS)
    r, s = _sim(emp)
    columnas = ["ruta_simulada", "finca", "parada_ids", "personas", "km", "minutos_max", "buses", "costo_total"]
    pd.testing.assert_frame_equal(base[columnas], r[columnas])
    pd.testing.assert_frame_equal(sb, s)
    assert set(r["sentido"]) == {"ida"} and r["hora"].isna().all()


def test_la_ida_se_separa_por_hora_de_entrada():
    emp = _emp([(1, 10, 1, 10), (1, 11, 3, 10)])  # entran a las 06:00 y a las 02:00
    r, _ = _sim(emp, jornadas=True)
    assert sorted(r["hora"]) == ["02:00", "06:00"] and len(r) == 2 and r["costo_total"].sum() == 200


def test_el_regreso_se_separa_por_hora_de_salida_y_forma_rutas_aparte():
    # misma hora de entrada (06:00) y distinta de salida: una ida compartida, dos regresos
    emp = _emp([(1, 10, 1, 10), (1, 11, 2, 10)])
    ida, _ = _sim(emp, "ida", True)
    regreso, _ = _sim(emp, "regreso", True)
    assert len(ida) == 1 and ida["costo_total"].sum() == 100
    assert len(regreso) == 2 and regreso["costo_total"].sum() == 200
    assert sorted(regreso["hora"]) == ["14:00", "16:45"] and set(regreso["sentido"]) == {"regreso"}


def test_el_regreso_recorre_la_ruta_al_reves():
    emp = _emp([(1, 10, 1, 5), (1, 11, 1, 5), (1, 12, 1, 5)])
    ida, _ = _sim(emp, "ida")
    regreso, _ = _sim(emp, "regreso")
    assert regreso.iloc[0]["parada_ids"].split() == ida.iloc[0]["parada_ids"].split()[::-1]
    assert regreso.iloc[0]["costo_total"] == ida.iloc[0]["costo_total"]


def test_ambos_trae_ida_y_regreso_y_los_sin_servicio_una_sola_vez():
    lejos = pd.concat([PARADAS, pd.DataFrame({"parada_id": [99], "nombre": ["LEJOS"], "lat": [5.9], "lon": [-74.2]})])
    emp = _emp([(1, 10, 1, 5), (1, 99, 1, 2)])
    r, sin = simular_por_jornada(emp, lejos, BUSES, 25.0, 60.0, DESTINOS, JORNADAS, "ambos", True)
    assert sorted(set(r["sentido"])) == ["ida", "regreso"]
    assert len(sin) == 1 and sin.iloc[0]["parada_id"] == 99


def test_las_personas_sin_jornada_forman_su_propio_grupo():
    emp = _emp([(1, 10, 1, 5), (1, 11, None, 5)])
    r, _ = _sim(emp, "regreso", True)
    assert len(r) == 2 and r["hora"].isna().sum() == 1 and r["personas"].sum() == 10


def test_las_rutas_se_numeran_seguidas_aunque_vengan_de_grupos_distintos():
    emp = _emp([(1, 10, 1, 10), (1, 11, 2, 10), (1, 12, 3, 10)])
    r, _ = _sim(emp, "ambos", True)
    assert list(r["ruta_simulada"]) == list(range(1, len(r) + 1))


def test_con_clusters_cada_grupo_de_jornada_se_agrupa_por_su_lado():
    destinos = {1: (4.800, -74.200), 2: (4.805, -74.205)}
    emp = pd.concat([_emp([(1, 10, 1, 10)]), _emp([(2, 11, 1, 10)]).assign(cod_nivel2=2)], ignore_index=True)
    r, _ = simular_por_jornada(emp, PARADAS, BUSES, 25.0, 60.0, destinos, JORNADAS, "regreso", True, [[1, 2]])
    assert len(r) == 1 and r.iloc[0]["costo_total"] == 100


def test_con_espera_se_juntan_las_horas_cercanas(monkeypatch):
    from app.core.config import settings
    jornadas = {1: ("06:00", "13:30"), 2: ("06:00", "14:00"), 3: ("06:00", "16:45")}
    emp = _emp([(1, 10, 1, 5), (1, 11, 2, 5), (1, 12, 3, 5)])
    sep, _ = simular_por_jornada(emp, PARADAS, BUSES, 25.0, 60.0, DESTINOS, jornadas, "regreso", True)
    monkeypatch.setattr(settings, "jornada_espera_max_min", 30)
    junto, _ = simular_por_jornada(emp, PARADAS, BUSES, 25.0, 60.0, DESTINOS, jornadas, "regreso", True)
    assert sorted(sep["hora"]) == ["13:30", "14:00", "16:45"]
    assert sorted(junto["hora"]) == ["14:00", "16:45"]  # el regreso sale a la hora más tardía del grupo
    assert junto["costo_total"].sum() < sep["costo_total"].sum()


def test_en_la_ida_el_grupo_llega_a_la_primera_hora(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "jornada_espera_max_min", 60)
    jornadas = {1: ("05:30", "14:00"), 2: ("06:00", "14:00")}
    emp = _emp([(1, 10, 1, 5), (1, 11, 2, 5)])
    r, _ = simular_por_jornada(emp, PARADAS, BUSES, 25.0, 60.0, DESTINOS, jornadas, "ida", True)
    assert list(r["hora"]) == ["05:30"]
