"""API de escenarios: CRUD, simulación escalada, línea base escalada, comparación y trabajos."""

from __future__ import annotations

import json
import time

from app.core.config import settings
from app.db.modelos import Parametro


def _datos(admin, por_paradero=10):
    f = admin.post("/api/fincas", json={"nombre": "F", "lat": 4.80, "lon": -74.24}).json()["id"]
    ps = [admin.post("/api/paraderos", json={"nombre": n, "lat": 4.81 + i * 0.001, "lon": -74.25}).json()["id"]
          for i, n in enumerate(("P1", "P2"))]
    admin.post("/api/tipos-bus", json={"tipo": "BUS", "capacidad": 40, "costo": 100})
    k = 0
    for p in ps:
        for _ in range(por_paradero):
            admin.post("/api/personas", json={"identificacion": str(k), "nombre": "x", "finca_id": f, "paradero_id": p})
            k += 1
    return f


def _esc(admin, nombre="Bajo", **cuerpo):
    return admin.post("/api/escenarios", json={"nombre": nombre, "factor_global": 0.5, **cuerpo})


def test_crud_y_permisos(admin, lector):
    r = _esc(admin)
    assert r.status_code == 201
    e = r.json()
    assert e["nombre"] == "Bajo" and e["factor_global"] == 0.5 and e["factor_por_finca"] == {} and e["semilla"] == 0
    assert _esc(lector, "Otro").status_code == 403
    assert lector.get("/api/escenarios").json()["total"] == 1
    assert lector.get(f"/api/escenarios/{e['id']}").json()["nombre"] == "Bajo"
    assert _esc(admin).status_code == 409  # nombre repetido
    r = admin.patch(f"/api/escenarios/{e['id']}", json={"factor_global": 0.8, "semilla": 5})
    assert r.status_code == 200 and r.json()["factor_global"] == 0.8 and r.json()["semilla"] == 5
    assert lector.delete(f"/api/escenarios/{e['id']}").status_code == 403
    assert admin.delete(f"/api/escenarios/{e['id']}").status_code == 204
    assert admin.get(f"/api/escenarios/{e['id']}").status_code == 404


def test_validaciones(admin):
    f = admin.post("/api/fincas", json={"nombre": "F", "lat": 4.8, "lon": -74.2}).json()["id"]
    assert _esc(admin, factor_global=0).status_code == 422
    assert _esc(admin, factor_global=settings.escenario_factor_max + 0.1).status_code == 422
    assert _esc(admin, factor_por_finca={"999": 1.1}).status_code == 422  # finca que no existe
    assert _esc(admin, factor_por_finca={str(f): 0}).status_code == 422
    assert _esc(admin, factor_por_finca={"abc": 1.1}).status_code == 422
    assert _esc(admin, factor_por_finca={str(f): 1.2}).status_code == 201
    assert _esc(admin, "x", semilla=-1).status_code == 422


def test_ejecutar_con_escenario_escala_la_demanda_y_guarda_el_snapshot(admin):
    f = _datos(admin)
    e = _esc(admin, semilla=4).json()
    c = admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"]}).json()
    assert c["resumen"]["personas"] == 10 and c["resumen"]["personas_sinteticas"] == 0
    assert c["parametros"]["escenario"] == {"id": e["id"], "nombre": "Bajo", "factor_global": 0.5,
                                            "factor_por_finca": {}, "semilla": 4}
    assert admin.get(f"/api/corridas/{c['id']}").json()["parametros"]["escenario"]["nombre"] == "Bajo"
    # la corrida es un histórico: borrar o editar el escenario no la cambia
    admin.patch(f"/api/escenarios/{e['id']}", json={"factor_global": 2.0})
    assert admin.get(f"/api/corridas/{c['id']}").json()["parametros"]["escenario"]["factor_global"] == 0.5
    admin.delete(f"/api/escenarios/{e['id']}")
    assert admin.get(f"/api/corridas/{c['id']}").json()["resumen"]["personas"] == 10
    assert f  # la finca se creó


def test_factor_alto_agrega_sinteticas_y_lo_avisa(admin):
    _datos(admin)
    e = _esc(admin, "Alto", factor_global=1.5).json()
    c = admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"]}).json()
    assert c["resumen"]["personas"] == 30 and c["resumen"]["personas_sinteticas"] == 10
    assert any("sintéticas" in a for a in c["resumen"]["advertencias"])


def test_el_mismo_escenario_da_el_mismo_resultado(admin):
    _datos(admin, por_paradero=7)
    e = _esc(admin, factor_global=0.6, semilla=9).json()
    a = admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"]}).json()["resumen"]
    b = admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"]}).json()["resumen"]
    assert a == b


def test_escenario_inexistente_404_y_sin_escenario_no_cambia_nada(admin):
    _datos(admin)
    assert admin.post("/api/simulador/ejecutar", json={"escenario_id": 999}).status_code == 404
    c = admin.post("/api/simulador/ejecutar").json()
    assert "escenario" not in c["parametros"] and c["resumen"]["personas"] == 20


def test_la_linea_base_se_escala_con_las_filas_importadas(admin, api):
    _datos(admin)
    with api.db() as db:
        db.add(Parametro(clave="costo_red_actual", valor="600"))
        db.add(Parametro(clave="red_actual_filas", valor=json.dumps([
            {"finca_cod": None, "personas": 10, "capacidad": 25, "tarifa": 100.0},
            {"finca_cod": None, "personas": 32, "capacidad": 25, "tarifa": 200.0},
            {"finca_cod": None, "personas": 20, "capacidad": 25, "tarifa": 300.0}])))
        db.commit()
    base = admin.post("/api/simulador/ejecutar").json()["resumen"]["costo_red_actual"]
    e = _esc(admin, "Alto", factor_global=1.2).json()
    esc = admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"]}).json()["resumen"]
    assert base == 600 and esc["costo_red_actual"] == 100 + 2 * 200 + 300


def test_sin_filas_importadas_el_escenario_no_compara_con_la_red_actual(admin, api):
    _datos(admin)
    with api.db() as db:
        db.add(Parametro(clave="costo_red_actual", valor="600"))
        db.commit()
    e = _esc(admin, "Alto", factor_global=1.2).json()
    r = admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"]}).json()["resumen"]
    assert r["costo_red_actual"] is None and r["diferencia_pct"] is None
    assert any("red actual" in a for a in r["advertencias"])


def test_comparar_contra_la_corrida_base(admin):
    _datos(admin)
    e = _esc(admin).json()
    vacio = admin.get(f"/api/escenarios/{e['id']}/comparar").json()
    assert vacio["escenario"] is None and vacio["base"] is None and vacio["diferencias"] is None
    base = admin.post("/api/simulador/ejecutar").json()
    esc = admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"]}).json()
    cmp = admin.get(f"/api/escenarios/{e['id']}/comparar").json()
    assert cmp["escenario"]["corrida_id"] == esc["id"] and cmp["base"]["corrida_id"] == base["id"]
    d = cmp["diferencias"]
    assert d["personas"] == 10 - 20 and d["buses"] == esc["resumen"]["buses"] - base["resumen"]["buses"]
    assert d["costo_total"] == esc["resumen"]["costo_total"] - base["resumen"]["costo_total"]
    assert cmp["avisos"] == []


def test_comparar_avisa_si_los_parametros_de_las_corridas_difieren(admin):
    _datos(admin)
    e = _esc(admin).json()
    admin.post("/api/simulador/ejecutar", json={"velocidad_kmh": 30})
    admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"]})
    avisos = admin.get(f"/api/escenarios/{e['id']}/comparar").json()["avisos"]
    assert avisos and "velocidad" in avisos[0]


def test_trabajo_en_segundo_plano_con_escenario(admin):
    _datos(admin)
    e = _esc(admin).json()
    t = admin.post("/api/simulador/trabajos", json={"escenario_id": e["id"]}).json()
    fin = t
    for _ in range(200):
        fin = admin.get(f"/api/simulador/trabajos/{t['id']}").json()
        if fin["estado"] in ("terminado", "error"):
            break
        time.sleep(0.05)
    assert fin["estado"] == "terminado", fin
    c = admin.get(f"/api/corridas/{fin['corrida_id']}").json()
    assert c["parametros"]["escenario"]["nombre"] == "Bajo" and c["resumen"]["personas"] == 10
    assert admin.post("/api/simulador/trabajos", json={"escenario_id": 999}).status_code == 404
