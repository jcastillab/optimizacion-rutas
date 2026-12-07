"""Clusters de fincas en la API: consulta de clusters y simulación con rutas de varias fincas."""

from __future__ import annotations

import time


def _datos(admin):
    f1 = admin.post("/api/fincas", json={"nombre": "F1", "lat": 4.800, "lon": -74.200}).json()["id"]
    f2 = admin.post("/api/fincas", json={"nombre": "F2", "lat": 4.805, "lon": -74.205}).json()["id"]
    admin.post("/api/fincas", json={"nombre": "LEJOS", "lat": 5.500, "lon": -74.200})
    p1 = admin.post("/api/paraderos", json={"nombre": "P1", "lat": 4.790, "lon": -74.200}).json()["id"]
    p2 = admin.post("/api/paraderos", json={"nombre": "P2", "lat": 4.792, "lon": -74.201}).json()["id"]
    admin.post("/api/tipos-bus", json={"tipo": "BUS", "capacidad": 40, "costo": 100})
    for k in range(10):
        admin.post("/api/personas", json={"identificacion": f"a{k}", "nombre": "x", "finca_id": f1, "paradero_id": p1})
        admin.post("/api/personas", json={"identificacion": f"b{k}", "nombre": "x", "finca_id": f2, "paradero_id": p2})
    return f1, f2


def test_clusters_agrupa_las_fincas_cercanas_y_cuenta_personas(admin, lector):
    f1, f2 = _datos(admin)
    r = lector.get("/api/clusters")  # cualquier usuario con sesión
    assert r.status_code == 200
    c = r.json()
    ids = [[f["id"] for f in g["fincas"]] for g in c["clusters"]]
    assert [f1, f2] in ids and len(ids) == 2
    assert c["clusters"][0]["personas"] == 20 and c["max_fincas"] == 4
    solas = admin.get("/api/clusters", params={"radio_km": 0.1}).json()
    assert len(solas["clusters"]) == 3
    assert admin.get("/api/clusters", params={"radio_km": 0}).status_code == 422


def test_sin_agrupar_cada_ruta_tiene_una_finca(admin):
    _datos(admin)
    c = admin.post("/api/simulador/ejecutar").json()
    assert c["resumen"]["buses"] == 2 and "rutas_multifinca" not in c["resumen"]
    assert all(len(r["fincas"]) == 1 for r in c["rutas"]) and "agrupar_fincas" not in c["parametros"]


def test_agrupar_fincas_comparte_bus_y_guarda_las_fincas_por_ruta(admin):
    f1, f2 = _datos(admin)
    c = admin.post("/api/simulador/ejecutar", json={"agrupar_fincas": True}).json()
    assert c["resumen"]["buses"] == 1 and c["resumen"]["costo_total"] == 100
    assert c["resumen"]["rutas_multifinca"] == 1 and c["parametros"]["agrupar_fincas"] is True
    assert c["parametros"]["clusters"] == [[f1, f2]]
    r = c["rutas"][0]
    assert sorted(f["id"] for f in r["fincas"]) == [f1, f2] and sum(f["personas"] for f in r["fincas"]) == 20
    assert r["finca_id"] in (f1, f2) and r["personas"] == 20
    again = admin.get(f"/api/corridas/{c['id']}").json()
    assert again["rutas"][0]["fincas"] == r["fincas"]
    assert any("varias fincas" in a for a in c["resumen"]["advertencias"])


def test_trabajo_en_segundo_plano_con_agrupar_fincas(admin):
    _datos(admin)
    t = admin.post("/api/simulador/trabajos", json={"agrupar_fincas": True}).json()
    fin = t
    for _ in range(200):
        fin = admin.get(f"/api/simulador/trabajos/{t['id']}").json()
        if fin["estado"] in ("terminado", "error"):
            break
        time.sleep(0.05)
    assert fin["estado"] == "terminado", fin
    assert admin.get(f"/api/corridas/{fin['corrida_id']}").json()["resumen"]["buses"] == 1
