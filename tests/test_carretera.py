"""Distancia por carretera: caché, simetría, métrica del optimizador y respaldo a línea recta."""

from __future__ import annotations

import itertools

import pandas as pd
import pytest

from app.core.config import settings
from app.services import carretera, distancia
from app.services.distancia import haversine_km
from app.services.simulador_rutas import Bus, construir_rutas, simular

A, B, C = (4.80, -74.30), (4.81, -74.30), (4.80, -74.31)
FINCA = (4.82, -74.30)


class MotorFalso:
    """Calles ficticias: km = factor × línea recta, 30 km/h; B→A cuesta 20 % más (sentido único)."""

    def __init__(self, factor: float = 1.5, huella: str = "falso:1", sin_ruta=()):
        self.factor, self.huella, self.sin_ruta, self.llamadas = factor, huella, set(sin_ruta), []

    def matriz(self, origenes, destinos):
        self.llamadas.append((len(origenes), len(destinos)))
        filas = []
        for o in origenes:
            fila = []
            for d in destinos:
                if o == d:
                    fila.append((0.0, 0.0))
                elif o in self.sin_ruta or d in self.sin_ruta:
                    fila.append(None)
                else:
                    km = haversine_km(o, d) * self.factor * (1.2 if (o, d) == (B, A) else 1.0)
                    fila.append((km, km / 30 * 3600))
            filas.append(fila)
        return filas

    def ruta(self, coords):
        return list(coords)


@pytest.fixture
def motor(tmp_path, monkeypatch):
    m = MotorFalso()
    monkeypatch.setattr(settings, "modo_distancia", "carretera")
    monkeypatch.setattr(settings, "carretera_cache", tmp_path / "cache.db")
    carretera.fijar_motor(m)
    yield m
    carretera.fijar_motor(None)


def test_decodifica_polilinea_de_precision_6():
    # [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]] codificado con precisión 6
    texto = "_izlhA~rlgdF_{geC~ywl@_kwzCn`{nI"
    puntos = carretera.decodificar_polilinea(texto)
    assert puntos == pytest.approx([(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)])


def test_una_sola_llamada_al_motor_y_el_resto_sale_de_memoria_y_de_la_cache(motor, tmp_path):
    c = carretera.obtener()
    c.precargar([A, B, C])
    assert motor.llamadas == [(3, 3)]
    c.precargar([A, B])  # ya está todo
    assert len(motor.llamadas) == 1
    carretera.fijar_motor(motor)  # proceso nuevo: memoria vacía, la cache en disco responde
    carretera.obtener().precargar([A, B, C])
    assert len(motor.llamadas) == 1


def test_un_par_nuevo_pide_solo_lo_que_falta_y_se_guarda(motor):
    c = carretera.obtener()
    c.precargar([A, B])
    c.precargar([A, B, C])
    assert motor.llamadas[0] == (2, 2) and sum(o * d for o, d in motor.llamadas[1:]) <= 9


def test_cambiar_los_datos_del_motor_invalida_la_cache(motor):
    carretera.obtener().precargar([A, B])
    carretera.fijar_motor(MotorFalso(factor=2.0, huella="falso:2"))
    nuevo = carretera.obtener()
    assert nuevo.km(A, C) == pytest.approx(haversine_km(A, C) * 2.0)


def test_el_costo_del_optimizador_es_simetrico_y_el_km_real_tambien(motor):
    c = carretera.obtener()
    ab, ba = c.dirigido(A, B), c.dirigido(B, A)
    assert ba[0] == pytest.approx(ab[0] * 1.2)
    assert c.km(A, B) == c.km(B, A) == pytest.approx((ab[0] + ba[0]) / 2)
    assert c.minutos(A, B) == pytest.approx((ab[1] + ba[1]) / 2)


def test_factor_de_tiempo_se_aplica_a_los_minutos_no_a_los_km(motor, monkeypatch):
    base = carretera.obtener().minutos(A, C)
    monkeypatch.setattr(settings, "carretera_factor_tiempo", 1.5)
    assert carretera.obtener().minutos(A, C) == pytest.approx(base * 1.5)
    assert carretera.obtener().km(A, C) == pytest.approx(haversine_km(A, C) * 1.5)


def test_par_sin_ruta_es_inalcanzable(motor):
    carretera.fijar_motor(MotorFalso(sin_ruta=[C]))
    c = carretera.obtener()
    assert c.km(A, C) >= carretera.INALCANZABLE_KM and c.minutos(A, C) >= carretera.INALCANZABLE_MIN


def test_metrica_de_carretera_expresa_los_minutos_en_km_a_la_velocidad_configurada(motor):
    m = distancia.metrica(30.0)
    assert m.d(A, C) == pytest.approx(carretera.obtener().minutos(A, C) * 30.0 / 60)
    assert m.km(A, C) == pytest.approx(carretera.obtener().km(A, C))
    # con otra velocidad el costo cambia de escala pero los minutos que implica son los mismos
    m2 = distancia.metrica(60.0)
    assert m2.d(A, C) / 60.0 * 60 == pytest.approx(m.d(A, C) / 30.0 * 60)


def test_metrica_haversine_no_cambia(monkeypatch):
    monkeypatch.setattr(settings, "modo_distancia", "haversine")
    m = distancia.metrica(25.0)
    assert m.d(A, C) == m.km(A, C) == haversine_km(A, C)


def test_sin_motor_cae_a_linea_recta_y_lo_avisa(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(settings, "modo_distancia", "carretera")
    monkeypatch.setattr(settings, "valhalla_config", tmp_path / "no_existe.json")
    carretera.fijar_motor(None)
    m = distancia.metrica(25.0)
    assert m.d(A, C) == haversine_km(A, C)
    assert m.aviso and "línea recta" in m.aviso


def test_matriz_y_total_siguen_el_modo_activo(motor):
    coords = [A, B, C]
    m = distancia.matriz_km(coords)
    assert m[0][1] == m[1][0] == pytest.approx(carretera.obtener().km(A, B))
    assert distancia.distancia_total_km(coords) == pytest.approx(m[0][1] + m[1][2])


def _dem(puntos):
    return pd.DataFrame({"parada_id": range(1, len(puntos) + 1), "personas": [5] * len(puntos),
                         "lat": [p[0] for p in puntos], "lon": [p[1] for p in puntos]})


def test_un_paradero_cercano_en_linea_recta_pero_lejos_por_calle_queda_sin_servicio(motor):
    # 40 km/h × 30 min = 20 km. A 12 km en línea recta, por calle 12 × 1,8 = 21,6 km: no cabe.
    motor.factor = 1.8
    lejos = (FINCA[0] + 12 / 111.19, FINCA[1])
    dem = _dem([lejos, (FINCA[0] + 0.01, FINCA[1])])
    buses = [Bus("BUS", 40, 100.0)]
    rutas, sin = construir_rutas(dem, FINCA, 40.0, 30.0, buses)
    assert sin == [1] and [r for r, _ in rutas] == [[2]]


def test_el_simulador_reporta_km_reales_de_calle_y_minutos_del_motor(motor):
    emp = pd.DataFrame({"identificacion": ["1", "2"], "parada_id": [1, 2], "cod_nivel2": [9, 9]})
    par = pd.DataFrame({"parada_id": [1, 2], "nombre": ["a", "b"], "lat": [A[0], B[0]], "lon": [A[1], B[1]]})
    tar = pd.DataFrame({"tipo_tarifa": "REGULAR", "tipo_vehiculo": ["BUS"], "capacidad": [40], "tarifa": [100.0]})
    rutas, sin = simular(emp, par, tar, 25.0, 60.0, {9: FINCA})
    assert sin.empty and len(rutas) == 1
    r = rutas.iloc[0]
    c = carretera.obtener()
    orden = [int(x) for x in r.parada_ids.split()]
    pts = [(A if i == 1 else B) for i in orden] + [FINCA]
    km_esperado = sum(c.km(a, b) for a, b in itertools.pairwise(pts))
    min_esperado = sum(c.minutos(a, b) for a, b in itertools.pairwise(pts))
    assert r.km == pytest.approx(km_esperado, abs=0.01)
    assert r.minutos_max == pytest.approx(min_esperado, abs=0.1)


def test_geometria_de_la_ruta_pide_la_polilinea_al_motor(motor):
    assert carretera.obtener().geometria([A, B, FINCA]) == [A, B, FINCA]
