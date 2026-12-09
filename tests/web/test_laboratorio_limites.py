"""Laboratorio: tope de cómputo (503 TIEMPO_EXCEDIDO) y rangos de los valores de barrido (422)."""

from __future__ import annotations

import pytest

from app.core.config import settings

RUTA = "/api/laboratorio/ejecutar"


def test_exceder_el_tiempo_responde_503_sin_traza(lector, monkeypatch):
    # Un tope negativo hace que la primera comprobación de tiempo ya lo supere (no depende del reloj).
    monkeypatch.setattr(settings, "laboratorio_tiempo_max_s", -1.0)
    r = lector.post(RUTA, json={})
    assert r.status_code == 503, r.text
    error = r.json()["error"]
    assert error["codigo"] == "TIEMPO_EXCEDIDO"
    assert error["request_id"]
    assert "Traceback" not in r.text and "laboratorio_tiempo_max_s" not in r.text


@pytest.mark.parametrize("barrido", [
    {"parametro": "velocidad_kmh", "valores": [0]},
    {"parametro": "velocidad_kmh", "valores": [1000]},
    {"parametro": "tiempo_max_min", "valores": [0]},
    {"parametro": "radio_cluster_km", "valores": [-1]},
    {"parametro": "radio_cluster_km", "valores": [1000]},
])
def test_valores_de_barrido_fuera_de_su_rango_responden_422(lector, barrido):
    r = lector.post(RUTA, json={"barrido": barrido})
    assert r.status_code == 422, r.text
    assert r.json()["error"]["codigo"] == "VALIDACION"


def test_barrido_valido_devuelve_una_fila_por_valor_con_tendencia_y_saltos(lector):
    r = lector.post(RUTA, json={"barrido": {"parametro": "velocidad_kmh", "valores": [20, 40]}})
    assert r.status_code == 200, r.text
    barrido = r.json()["barrido"]
    assert barrido["parametro"] == "velocidad_kmh"
    assert [f["valor"] for f in barrido["filas"]] == [20.0, 40.0]
    assert barrido["tendencia"] in {"baja", "sube", "mixta", "constante"}
    assert "monotono" not in barrido
    assert isinstance(barrido["saltos"], list)
    for salto in barrido["saltos"]:
        assert set(salto) == {"desde", "hasta", "costo_desde", "costo_hasta", "subida"}


def test_error_interno_de_validacion_responde_422_sin_detalle(lector, monkeypatch):
    from app.api.routers import laboratorio as router_lab

    def _falla(_params):
        raise ValueError("secreto_interno_del_modulo")

    monkeypatch.setattr(router_lab, "ejecutar_escenario", _falla)
    r = lector.post(RUTA, json={})
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["codigo"] == "VALIDACION" and error["request_id"]
    assert error["detalle"] is None
    assert "secreto_interno_del_modulo" not in r.text and "Traceback" not in r.text


def test_nan_en_un_numero_responde_422(lector):
    r = lector.post(RUTA, content=b'{"velocidad_kmh": NaN}', headers={"content-type": "application/json"})
    assert r.status_code == 422, r.text
    assert r.json()["error"]["codigo"] == "VALIDACION"
