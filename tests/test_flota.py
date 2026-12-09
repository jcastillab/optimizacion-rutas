"""Límite de flota: cuántos buses de cada tipo hay disponibles (``None`` = sin límite)."""

from __future__ import annotations

import pandas as pd
import pytest

from app.services.flota import asignar, uso_flota
from app.services.simulador_rutas import Bus, elegir_bus, simular

BUS, MICRO = Bus("BUS", 40, 100.0), Bus("MICRO", 19, 60.0)
CATALOGO = [BUS, MICRO]


def _contar(resultado):
    cuenta: dict[str, int] = {}
    for bus, n, _ in resultado:
        cuenta[bus.tipo] = cuenta.get(bus.tipo, 0) + n
    return cuenta


def test_sin_limite_es_la_eleccion_de_siempre():
    personas = [40, 15, 25]
    assert asignar(personas, CATALOGO, {}) == [elegir_bus(p, CATALOGO) for p in personas]


def test_un_limite_que_no_se_alcanza_no_cambia_nada():
    personas = [40, 15, 25]
    assert asignar(personas, CATALOGO, {"BUS": 10, "MICRO": 10}) == [elegir_bus(p, CATALOGO) for p in personas]


def test_respeta_el_limite_pasando_rutas_a_otro_tipo():
    r = asignar([40, 40, 40], CATALOGO, {"BUS": 2})
    assert _contar(r)["BUS"] <= 2
    assert sum(p for p in (40, 40, 40)) <= sum(b.capacidad * n for b, n, _ in r)  # todas las personas caben
    assert sum(c for _, _, c in r) > 300  # la restricción cuesta


def test_el_costo_total_es_el_menor_posible_con_el_limite():
    # 2 rutas de 40: una en BUS (100) y la otra en 3 MICRO (180) = 280; dos BUS están prohibidos.
    r = asignar([40, 40], CATALOGO, {"BUS": 1})
    assert sum(c for _, _, c in r) == 280.0


def test_si_la_flota_no_alcanza_devuelve_la_solucion_con_menos_excedente():
    r = asignar([40, 40], CATALOGO, {"BUS": 0, "MICRO": 3})
    assert len(r) == 2 and all(n >= 1 for _, n, _ in r)
    filas = [{"tipo_bus": b.tipo, "buses": n} for b, n, _ in r]
    uso = uso_flota(filas, {"BUS": 0, "MICRO": 3})
    assert sum(u["excedidos"] for u in uso) == 1  # una ruta en 3 micros (caben) y la otra en 1 bus que no hay


def test_uso_flota_cuenta_por_grupo_y_toma_el_mayor():
    filas = [{"tipo_bus": "BUS", "buses": 2, "sentido": "ida", "hora": "06:00"},
             {"tipo_bus": "BUS", "buses": 3, "sentido": "ida", "hora": "14:00"},
             {"tipo_bus": "BUS", "buses": 1, "sentido": "ida", "hora": "14:00"}]
    (u,) = uso_flota(filas, {"BUS": 3})
    assert (u["usados"], u["disponibles"], u["excedidos"]) == (4, 3, 1)  # el grupo de las 14:00 usa 4 a la vez


def test_uso_flota_sin_limite_no_excede():
    (u,) = uso_flota([{"tipo_bus": "BUS", "buses": 9}], {})
    assert (u["disponibles"], u["excedidos"]) == (None, 0)


def test_el_simulador_respeta_la_flota():
    paradas = pd.DataFrame({"parada_id": range(1, 7), "nombre": list("abcdef"),
                            "lat": [4.80 + 0.002 * i for i in range(6)], "lon": [-74.3] * 6})
    emp = pd.DataFrame({"identificacion": range(80), "parada_id": [1 + i % 6 for i in range(80)], "cod_nivel2": [9] * 80})
    tar = pd.DataFrame({"tipo_tarifa": "REGULAR", "tipo_vehiculo": ["BUS", "MICRO"], "capacidad": [40, 19],
                        "tarifa": [100.0, 60.0]})
    destinos = {9: (4.84, -74.3)}
    libre, _ = simular(emp, paradas, tar, 25.0, 60.0, destinos)
    limitada, _ = simular(emp, paradas, tar, 25.0, 60.0, destinos, flota={"BUS": 1})
    assert libre.loc[libre["tipo_bus"] == "BUS", "buses"].sum() >= 2
    assert limitada.loc[limitada["tipo_bus"] == "BUS", "buses"].sum() <= 1
    assert limitada["personas"].sum() == libre["personas"].sum() == 80
    assert limitada["costo_total"].sum() >= libre["costo_total"].sum() - 1e-9


@pytest.mark.parametrize("flota", [None, {}])
def test_sin_flota_el_simulador_no_cambia(flota):
    paradas = pd.DataFrame({"parada_id": [1, 2], "nombre": ["a", "b"], "lat": [4.80, 4.81], "lon": [-74.3] * 2})
    emp = pd.DataFrame({"identificacion": range(3), "parada_id": [1, 2, 2], "cod_nivel2": [9] * 3})
    tar = pd.DataFrame({"tipo_tarifa": "REGULAR", "tipo_vehiculo": ["BUS"], "capacidad": [40], "tarifa": [100.0]})
    a, _ = simular(emp, paradas, tar, 25.0, 60.0, {9: (4.84, -74.3)})
    b, _ = simular(emp, paradas, tar, 25.0, 60.0, {9: (4.84, -74.3)}, flota=flota)
    pd.testing.assert_frame_equal(a, b)
