"""Límite de flota en la API: ``disponibles`` del tipo de bus y ``resumen.flota`` de la corrida."""

from __future__ import annotations


def _escenario(admin, personas=80):
    f = admin.post("/api/fincas", json={"nombre": "F", "lat": 4.84, "lon": -74.3}).json()["id"]
    admin.post("/api/tipos-bus", json={"tipo": "BUS", "capacidad": 40, "costo": 100})
    admin.post("/api/tipos-bus", json={"tipo": "MICRO", "capacidad": 19, "costo": 60})
    par = [admin.post("/api/paraderos", json={"nombre": f"P{i}", "lat": 4.80 + 0.002 * i, "lon": -74.3}).json()["id"]
           for i in range(6)]
    for i in range(personas):
        admin.post("/api/personas", json={"identificacion": f"x{i}", "nombre": "n", "finca_id": f, "paradero_id": par[i % 6]})


def _tipo(admin, nombre):
    return next(t for t in admin.get("/api/tipos-bus").json()["items"] if t["tipo"] == nombre)


def test_disponibles_es_opcional_y_se_edita(admin):
    r = admin.post("/api/tipos-bus", json={"tipo": "BUS", "capacidad": 40, "costo": 100})
    assert r.json()["disponibles"] is None
    r = admin.patch(f"/api/tipos-bus/{r.json()['id']}", json={"disponibles": 3})
    assert r.json()["disponibles"] == 3
    assert admin.patch(f"/api/tipos-bus/{r.json()['id']}", json={"disponibles": None}).json()["disponibles"] is None


def test_disponibles_no_puede_ser_negativo(admin):
    r = admin.post("/api/tipos-bus", json={"tipo": "BUS", "capacidad": 40, "costo": 100, "disponibles": -1})
    assert r.status_code == 422


def test_sin_limite_la_corrida_informa_el_uso_por_tipo(admin):
    _escenario(admin)
    flota = admin.post("/api/simulador/ejecutar").json()["resumen"]["flota"]
    bus = next(x for x in flota if x["tipo"] == "BUS")
    assert bus["disponibles"] is None and bus["usados"] >= 2 and bus["excedidos"] == 0


def test_con_limite_la_corrida_lo_respeta_y_cuesta_mas(admin):
    _escenario(admin)
    libre = admin.post("/api/simulador/ejecutar").json()
    admin.patch(f"/api/tipos-bus/{_tipo(admin, 'BUS')['id']}", json={"disponibles": 1})
    c = admin.post("/api/simulador/ejecutar").json()
    bus = next(x for x in c["resumen"]["flota"] if x["tipo"] == "BUS")
    assert bus["usados"] <= 1 and bus["excedidos"] == 0 and bus["disponibles"] == 1
    assert c["resumen"]["costo_total"] >= libre["resumen"]["costo_total"]
    assert c["resumen"]["personas"] == libre["resumen"]["personas"]


def test_si_la_flota_no_alcanza_avisa_cuantos_faltan(admin):
    _escenario(admin)
    admin.patch(f"/api/tipos-bus/{_tipo(admin, 'BUS')['id']}", json={"disponibles": 0})
    admin.patch(f"/api/tipos-bus/{_tipo(admin, 'MICRO')['id']}", json={"disponibles": 1})
    r = admin.post("/api/simulador/ejecutar").json()["resumen"]
    assert sum(x["excedidos"] for x in r["flota"]) > 0
    assert any("flota" in a.lower() and "faltan" in a.lower() for a in r["advertencias"])
