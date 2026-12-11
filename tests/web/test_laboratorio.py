"""API del laboratorio: POST /api/laboratorio/ejecutar (cualquier usuario con sesión, sin escribir en la base)."""

from __future__ import annotations

import pytest

from app.db.modelos import Corrida, Evento

RUTA = "/api/laboratorio/ejecutar"


def _conteos(api):
    with api.db() as db:
        return db.query(Corrida).count(), db.query(Evento).count()


def test_sin_sesion_responde_401(anon):
    r = anon.post(RUTA, json={})
    assert r.status_code == 401
    assert r.json()["error"]["codigo"] == "NO_AUTENTICADO"


def test_admin_y_lector_ejecutan_con_valores_por_defecto(admin, lector):
    for cliente in (admin, lector):
        r = cliente.post(RUTA, json={})
        assert r.status_code == 200, r.text


def test_valores_minimos_validos_se_aceptan(lector):
    r = lector.post(RUTA, json={"n_fincas": 1, "n_paraderos": 2, "n_personas": 1, "velocidad_kmh": 1,
                                "tiempo_max_min": 1, "radio_fusion_m": 0,
                                "k_nuevos": 0, "radio_cobertura_m": 50, "max_fincas": 1, "radio_cluster_km": 0})
    assert r.status_code == 200, r.text


def test_respuesta_trae_las_secciones_de_la_especificacion(lector):
    r = lector.post(RUTA, json={}).json()
    assert set(r) >= {"escenario", "solucion", "curvas", "barrido", "agrupamiento",
                      "fusion_paraderos", "nuevos_paraderos", "avisos"}
    assert r["barrido"] is None
    assert set(r["escenario"]) >= {"paraderos", "fincas"}
    assert set(r["solucion"]) >= {"costo_total", "rutas", "sin_servicio"}
    assert set(r["curvas"]) >= {"costo_bus_por_personas", "costo_por_persona", "tiempo_vs_distancia"}
    assert set(r["agrupamiento"]) >= {"clusters", "costo_sin_clusters", "costo_con_clusters", "ahorro"}
    assert set(r["fusion_paraderos"]) >= {"paraderos_antes", "paraderos_despues", "personas_que_caminan",
                                          "caminata_media_m", "caminata_max_m"}
    assert set(r["nuevos_paraderos"]) >= {"propuestas", "cubierto_pct"}
    assert "Escenario sintético generado con semilla; no representa datos reales" in r["avisos"]
    assert any("Distancias en línea recta" in a for a in r["avisos"])
    for ruta in r["solucion"]["rutas"]:
        assert set(ruta) >= {"paraderos", "finca", "personas", "tipo_bus", "buses", "costo_total",
                             "minutos_max", "km"}


def test_con_la_misma_semilla_la_solucion_es_la_misma(lector):
    a = lector.post(RUTA, json={"semilla": 3}).json()
    b = lector.post(RUTA, json={"semilla": 3}).json()
    assert a["solucion"] == b["solucion"] and a["escenario"] == b["escenario"]


def test_con_barrido_devuelve_una_fila_por_valor(admin):
    r = admin.post(RUTA, json={"barrido": {"parametro": "radio_cluster_km", "valores": [0, 1, 3]}})
    assert r.status_code == 200, r.text
    assert len(r.json()["barrido"]["filas"]) == 3


@pytest.mark.parametrize("cuerpo", [
    {"n_personas": 10**9},
    {"n_personas": 401},
    {"n_fincas": 5},
    {"n_fincas": 10**6},
    {"n_paraderos": 61},
    {"n_paraderos": 10**6},
    {"n_paraderos": 1},
    {"n_personas": 0},
    {"semilla": -1},
    {"semilla": 1_000_000},
    {"velocidad_kmh": 0},
    {"velocidad_kmh": 10_000},
    {"tiempo_max_min": 0},
    {"tiempo_max_min": 10**6},
    {"radio_cluster_km": 1000},
    {"max_fincas": 7},
    {"max_fincas": 0},
    {"radio_fusion_m": 2001},
    {"k_nuevos": 1000},
    {"radio_cobertura_m": 49},
    {"barrido": {"parametro": "parametro_inventado", "valores": [1]}},
    {"barrido": {"parametro": "costo_minuto_persona", "valores": [1]}},
    {"barrido": {"parametro": "tiempo_max_min", "valores": list(range(13))}},
])
def test_rangos_fuera_de_limite_responden_422(lector, cuerpo):
    r = lector.post(RUTA, json=cuerpo)
    assert r.status_code == 422, r.text
    assert r.json()["error"]["codigo"] == "VALIDACION"


def test_no_crea_corridas_ni_eventos(admin, lector, api):
    antes = _conteos(api)
    assert lector.post(RUTA, json={}).status_code == 200
    assert admin.post(RUTA, json={"agrupar": True, "k_nuevos": 3,
                                  "barrido": {"parametro": "tiempo_max_min", "valores": [30, 60]}}).status_code == 200
    assert _conteos(api) == antes


def test_no_usa_ni_muestra_datos_reales_de_la_base(admin, lector):
    f = admin.post("/api/fincas", json={"nombre": "FINCA-REAL-XQ", "lat": 4.80, "lon": -74.20}).json()["id"]
    p = admin.post("/api/paraderos", json={"nombre": "PARADERO-REAL-XQ", "lat": 4.81, "lon": -74.25}).json()["id"]
    admin.post("/api/personas", json={"identificacion": "1234567890", "nombre": "PERSONA-REAL-XQ",
                                      "finca_id": f, "paradero_id": p})
    r = lector.post(RUTA, json={"agrupar": True})
    assert r.status_code == 200, r.text  # sin esto la prueba pasaría en vacío
    assert "REAL-XQ" not in r.text and "1234567890" not in r.text


# --- costo por minuto-persona por petición -----------------------------------------------------------

def test_costo_minuto_persona_por_defecto_es_cero_y_no_suma_minutos(lector):
    sol = lector.post(RUTA, json={}).json()["solucion"]
    assert sol["costo_minutos_total"] == 0
    assert sol["costo_total_con_minutos"] == sol["costo_total"]
    assert all(r["costo_minutos"] == 0 for r in sol["rutas"])


def test_costo_minuto_persona_del_cuerpo_suma_los_minutos_de_cada_ruta(lector):
    sol = lector.post(RUTA, json={"costo_minuto_persona": 20, "agrupar": True}).json()["solucion"]
    minutos = sum(r["minutos_persona"] for r in sol["rutas"])
    assert minutos > 0
    assert sol["costo_minutos_total"] == pytest.approx(20 * minutos)
    assert sol["costo_total_con_minutos"] == pytest.approx(sol["costo_total"] + sol["costo_minutos_total"])
    assert sol["costo_total"] == pytest.approx(sum(r["costo_total"] for r in sol["rutas"]))


def test_costo_minuto_persona_no_se_filtra_a_la_siguiente_peticion(lector, monkeypatch):
    from app.core.config import settings

    base = lector.post(RUTA, json={"semilla": 3}).json()["solucion"]
    monkeypatch.setattr(settings, "costo_minuto_persona", 0.0)
    assert lector.post(RUTA, json={"semilla": 3, "costo_minuto_persona": 500}).status_code == 200
    assert lector.post(RUTA, json={"semilla": 3}).json()["solucion"] == base
    assert settings.costo_minuto_persona == 0.0


def test_costo_minuto_persona_en_el_limite_superior_se_acepta(lector):
    r = lector.post(RUTA, json={"costo_minuto_persona": 10000})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("valor", [-1, -0.01, 10000.01, 10001])
def test_costo_minuto_persona_fuera_de_rango_responde_422(lector, valor):
    r = lector.post(RUTA, json={"costo_minuto_persona": valor})
    assert r.status_code == 422, r.text
    assert r.json()["error"]["codigo"] == "VALIDACION"
