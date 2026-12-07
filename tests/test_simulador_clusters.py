"""Rutas de varios paraderos a varias fincas (cluster): cada persona baja en su finca."""

from __future__ import annotations

import pandas as pd

from app.services.simulador_rutas import simular

BUSES = pd.DataFrame({"tipo_tarifa": "REGULAR", "tipo_vehiculo": ["BUS"], "capacidad": [40], "tarifa": [100.0]})
F1, F2 = (4.800, -74.200), (4.805, -74.205)  # ~0,8 km entre fincas
DESTINOS = {1: F1, 2: F2}
PARADAS = pd.DataFrame({"parada_id": [10, 11, 12], "nombre": ["A", "B", "C"],
                        "lat": [4.790, 4.792, 4.794], "lon": [-74.200, -74.201, -74.202]})


def _emp(celdas):
    """celdas: [(finca, paradero, personas)]"""
    filas = [{"identificacion": f"{f}-{p}-{i}", "parada_id": p, "cod_nivel2": f}
             for f, p, n in celdas for i in range(n)]
    return pd.DataFrame(filas)


def _simular(emp, clusters=None, tiempo=60.0):
    return simular(emp, PARADAS, BUSES, 25.0, tiempo, DESTINOS, clusters=clusters)


def test_dos_fincas_cercanas_comparten_bus_y_ahorran():
    emp = _emp([(1, 10, 10), (2, 11, 10)])
    aparte, _ = _simular(emp)
    junto, _ = _simular(emp, clusters=[[1, 2]])
    assert aparte["costo_total"].sum() == 200 and len(aparte) == 2
    assert len(junto) == 1 and junto["costo_total"].sum() == 100
    r = junto.iloc[0]
    assert r["personas"] == 20 and sorted(r["finca_ids"].split()) == ["1", "2"]
    assert r["personas_por_finca"] in ("1:10 2:10", "2:10 1:10")


def test_cada_persona_baja_en_su_finca_y_no_se_pierde_ninguna():
    emp = _emp([(1, 10, 7), (1, 11, 3), (2, 11, 5), (2, 12, 4)])
    junto, sin = _simular(emp, clusters=[[1, 2]])
    por_finca = {1: 0, 2: 0}
    for r in junto.itertuples():
        for par in r.personas_por_finca.split():
            f, n = par.split(":")
            por_finca[int(f)] += int(n)
    assert por_finca == {1: 10, 2: 9} and sin.empty


def test_nunca_cuesta_mas_que_las_rutas_separadas():
    emp = _emp([(1, 10, 30), (2, 11, 30), (1, 12, 4), (2, 12, 6)])
    aparte, _ = _simular(emp)
    junto, _ = _simular(emp, clusters=[[1, 2]])
    assert junto["costo_total"].sum() <= aparte["costo_total"].sum()


def test_no_fusiona_si_no_baja_el_costo():
    emp = _emp([(1, 10, 30), (2, 11, 30)])  # 60 personas: 2 buses juntos o separados
    junto, _ = _simular(emp, clusters=[[1, 2]])
    assert len(junto) == 2 and junto["costo_total"].sum() == 200


def test_no_fusiona_si_alguna_persona_pasaria_del_tiempo_maximo():
    emp = _emp([(1, 10, 10), (2, 12, 10)])
    junto, _ = _simular(emp, clusters=[[1, 2]], tiempo=1.0)  # 1 minuto: ni un solo paradero llega
    assert junto.empty or len(junto) == 2


def test_la_capacidad_es_el_total_que_sube_antes_de_bajar_nadie():
    emp = _emp([(1, 10, 25), (2, 11, 25)])  # 50 > 40: no cabe en un bus aunque bajen en fincas distintas
    junto, _ = _simular(emp, clusters=[[1, 2]])
    assert all(r.personas <= r.capacidad * r.buses for r in junto.itertuples())
    assert junto["costo_total"].sum() == 200


def test_un_cluster_de_una_sola_finca_es_identico_a_no_agrupar():
    emp = _emp([(1, 10, 10), (1, 11, 10), (2, 12, 5)])
    base, sb = _simular(emp)
    uno, su = _simular(emp, clusters=[[1], [2]])
    columnas = ["ruta_simulada", "finca", "parada_ids", "personas", "km", "minutos_max", "tipo_bus", "buses", "costo_total"]
    pd.testing.assert_frame_equal(base[columnas], uno[columnas])
    pd.testing.assert_frame_equal(sb, su)


def test_las_fincas_del_cluster_sin_demanda_no_rompen():
    emp = _emp([(1, 10, 10)])
    junto, _ = _simular(emp, clusters=[[1, 2]])
    assert len(junto) == 1 and junto.iloc[0]["finca_ids"] == "1"
