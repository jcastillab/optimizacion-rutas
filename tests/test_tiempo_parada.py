"""Tiempo de parada (``tiempo_parada_min``): cada tramo entre puntos distintos suma ese tiempo.

Una ruta de n paraderos tiene n tramos (n-1 entre paraderos + el último hacia la finca), así que
suma n × tiempo_parada: un minuto por cada vez que el bus se detiene a recoger.
"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.services.distancia import metrica

A, B, FINCA = (4.80, -74.30), (4.82, -74.30), (4.84, -74.30)


def test_en_cero_no_suma_nada():
    m = metrica(25.0)
    assert m.min(A, B) == pytest.approx(m.km(A, B) / 25.0 * 60)


def test_cada_tramo_suma_el_tiempo_de_parada(monkeypatch):
    base = metrica(25.0).min(A, B)
    monkeypatch.setattr(settings, "tiempo_parada_min", 2.0)
    assert metrica(25.0).min(A, B) == pytest.approx(base + 2.0)


def test_el_costo_del_optimizador_crece_en_km_equivalentes(monkeypatch):
    base = metrica(30.0).d(A, B)
    monkeypatch.setattr(settings, "tiempo_parada_min", 2.0)
    assert metrica(30.0).d(A, B) == pytest.approx(base + 2.0 * 30.0 / 60)


def test_los_km_reales_no_cambian(monkeypatch):
    base = metrica(25.0).km(A, B)
    monkeypatch.setattr(settings, "tiempo_parada_min", 5.0)
    assert metrica(25.0).km(A, B) == base


def test_un_punto_consigo_mismo_no_suma(monkeypatch):
    monkeypatch.setattr(settings, "tiempo_parada_min", 3.0)
    assert metrica(25.0).min(A, A) == 0.0
    assert metrica(25.0).d(A, A) == 0.0


def test_el_recorrido_suma_una_parada_por_paradero(monkeypatch):
    km, base = metrica(25.0).recorrido([A, B, FINCA])
    monkeypatch.setattr(settings, "tiempo_parada_min", 1.5)
    km2, con = metrica(25.0).recorrido([A, B, FINCA])
    assert km2 == km and con == pytest.approx(base + 2 * 1.5)  # A y B se detienen; FINCA es el destino


def test_es_simetrico(monkeypatch):
    monkeypatch.setattr(settings, "tiempo_parada_min", 2.0)
    m = metrica(25.0)
    assert m.d(A, B) == m.d(B, A) and m.min(A, B) == m.min(B, A)


def test_en_el_simulador_ruta_mas_lenta_puede_no_caber(monkeypatch):
    """Con parada, el mismo tiempo máximo deja menos paraderos por bus: nunca baja el número de buses."""
    import pandas as pd

    from app.services.simulador_rutas import simular

    paradas = pd.DataFrame({"parada_id": [1, 2, 3, 4], "nombre": list("abcd"),
                            "lat": [4.80, 4.81, 4.82, 4.83], "lon": [-74.3] * 4})
    emp = pd.DataFrame({"identificacion": range(4), "parada_id": [1, 2, 3, 4], "cod_nivel2": [9] * 4})
    tar = pd.DataFrame({"tipo_tarifa": "REGULAR", "tipo_vehiculo": ["B"], "capacidad": [10], "tarifa": [100.0]})
    destinos = {9: (4.84, -74.3)}
    sin_parada, _ = simular(emp, paradas, tar, 25.0, 12.0, destinos)
    monkeypatch.setattr(settings, "tiempo_parada_min", 3.0)
    con_parada, _ = simular(emp, paradas, tar, 25.0, 12.0, destinos)
    assert con_parada["buses"].sum() >= sin_parada["buses"].sum()
    assert (con_parada["minutos_max"] <= 12.0 + 1e-6).all()
