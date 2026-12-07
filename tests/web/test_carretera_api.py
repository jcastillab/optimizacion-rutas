"""La simulación guarda y devuelve el recorrido por calles y dice con qué distancia se calculó."""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.services import carretera
from tests.test_carretera import MotorFalso


def _datos(admin):
    f = admin.post("/api/fincas", json={"nombre": "F", "lat": 4.80, "lon": -74.24}).json()["id"]
    p1 = admin.post("/api/paraderos", json={"nombre": "P1", "lat": 4.81, "lon": -74.25}).json()["id"]
    p2 = admin.post("/api/paraderos", json={"nombre": "P2", "lat": 4.82, "lon": -74.26}).json()["id"]
    admin.post("/api/tipos-bus", json={"tipo": "BUS", "capacidad": 40, "costo": 100})
    for i, p in enumerate((p1, p2)):
        admin.post("/api/personas", json={"identificacion": str(i), "nombre": "x", "finca_id": f, "paradero_id": p})


@pytest.fixture
def con_motor(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "modo_distancia", "carretera")
    monkeypatch.setattr(settings, "carretera_cache", tmp_path / "cache.db")
    carretera.fijar_motor(MotorFalso(factor=1.5))


def test_en_carretera_la_corrida_trae_geometria_modo_y_aviso(admin, con_motor):
    _datos(admin)
    c = admin.post("/api/simulador/ejecutar").json()
    assert c["parametros"]["modo_distancia"] == "carretera"
    (ruta,) = c["rutas"]
    assert len(ruta["geometria"]) >= 3 and all(len(p) == 2 for p in ruta["geometria"])
    assert any("carretera" in a.lower() for a in c["resumen"]["advertencias"])
    # se guarda: leerla después devuelve lo mismo
    assert admin.get(f"/api/corridas/{c['id']}").json()["rutas"][0]["geometria"] == ruta["geometria"]


def test_en_linea_recta_no_hay_geometria_y_se_dice(admin):
    _datos(admin)
    c = admin.post("/api/simulador/ejecutar").json()
    assert c["parametros"]["modo_distancia"] == "haversine"
    assert c["rutas"][0]["geometria"] is None
    assert any("línea recta" in a for a in c["resumen"]["advertencias"])


def test_sin_motor_cae_a_linea_recta_y_el_motivo_llega_a_la_corrida(admin, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "modo_distancia", "carretera")
    monkeypatch.setattr(settings, "valhalla_config", tmp_path / "no_existe.json")
    _datos(admin)
    c = admin.post("/api/simulador/ejecutar").json()
    assert c["parametros"]["modo_distancia"] == "haversine" and c["rutas"][0]["geometria"] is None
    assert any("no existe el mapa vial" in a for a in c["resumen"]["advertencias"])


def test_los_km_de_calle_son_mayores_que_en_linea_recta(admin, con_motor, monkeypatch):
    _datos(admin)
    calle = admin.post("/api/simulador/ejecutar").json()["rutas"][0]["km"]
    monkeypatch.setattr(settings, "modo_distancia", "haversine")
    recta = admin.post("/api/simulador/ejecutar").json()["rutas"][0]["km"]
    assert calle == pytest.approx(recta * 1.5, rel=0.02)
