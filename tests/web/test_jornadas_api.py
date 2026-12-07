"""Jornadas y regreso en la API: CRUD, jornada de la persona y simulación por sentido."""

from __future__ import annotations

import time


def _jornada(admin, entrada="06:00", salida="14:00", nombre=None):
    return admin.post("/api/jornadas", json={"nombre": nombre or f"{entrada}-{salida}", "hora_entrada": entrada,
                                              "hora_salida": salida})


def _datos(admin):
    """10 personas con salida 14:00 y 10 con 16:45 (misma entrada), todas en paraderos cercanos."""
    f = admin.post("/api/fincas", json={"nombre": "F", "lat": 4.800, "lon": -74.200}).json()["id"]
    p1 = admin.post("/api/paraderos", json={"nombre": "P1", "lat": 4.790, "lon": -74.200}).json()["id"]
    p2 = admin.post("/api/paraderos", json={"nombre": "P2", "lat": 4.792, "lon": -74.201}).json()["id"]
    admin.post("/api/tipos-bus", json={"tipo": "BUS", "capacidad": 40, "costo": 100})
    j1 = _jornada(admin).json()["id"]
    j2 = _jornada(admin, "06:00", "16:45").json()["id"]
    for k in range(10):
        admin.post("/api/personas", json={"identificacion": f"a{k}", "nombre": "x", "finca_id": f, "paradero_id": p1,
                                          "jornada_id": j1})
        admin.post("/api/personas", json={"identificacion": f"b{k}", "nombre": "x", "finca_id": f, "paradero_id": p2,
                                          "jornada_id": j2})
    return f, j1, j2


def test_crud_de_jornadas_y_permisos(admin, lector):
    r = _jornada(admin)
    assert r.status_code == 201
    j = r.json()
    assert j["hora_entrada"] == "06:00" and j["hora_salida"] == "14:00" and j["activo"] is True
    assert _jornada(lector, "07:00", "15:00").status_code == 403
    assert lector.get("/api/jornadas").json()["total"] == 1
    assert _jornada(admin, nombre="otra").status_code == 409  # mismas horas
    assert admin.patch(f"/api/jornadas/{j['id']}", json={"hora_salida": "15:30"}).json()["hora_salida"] == "15:30"
    assert admin.delete(f"/api/jornadas/{j['id']}").status_code == 204


def test_las_horas_deben_ser_hh_mm(admin):
    for malo in ("25:00", "6:00", "06:60", "abc", ""):
        assert _jornada(admin, malo, "14:00").status_code == 422, malo
    assert _jornada(admin, "06:00", "14:00").status_code == 201


def test_la_persona_guarda_su_jornada_y_esta_debe_existir(admin):
    f = admin.post("/api/fincas", json={"nombre": "F", "lat": 4.8, "lon": -74.2}).json()["id"]
    j = _jornada(admin).json()["id"]
    p = admin.post("/api/personas", json={"identificacion": "1", "nombre": "x", "finca_id": f, "jornada_id": j}).json()
    assert p["jornada_id"] == j
    assert admin.post("/api/personas", json={"identificacion": "2", "nombre": "x", "finca_id": f,
                                             "jornada_id": 999}).status_code == 422
    assert admin.patch(f"/api/personas/{p['id']}", json={"jornada_id": None}).json()["jornada_id"] is None
    admin.patch(f"/api/personas/{p['id']}", json={"jornada_id": j})
    assert admin.delete(f"/api/jornadas/{j}").status_code == 409  # tiene personas


def test_por_defecto_la_simulacion_es_la_ida_de_siempre(admin):
    _datos(admin)
    c = admin.post("/api/simulador/ejecutar").json()
    assert c["resumen"]["buses"] == 1 and c["resumen"]["costo_total"] == 100
    assert "sentido" not in c["parametros"] and "costo_regreso" not in c["resumen"]
    assert all(r["sentido"] == "ida" for r in c["rutas"])


def test_el_regreso_separa_por_hora_de_salida(admin):
    _datos(admin)
    ida = admin.post("/api/simulador/ejecutar", json={"jornadas": True}).json()
    reg = admin.post("/api/simulador/ejecutar", json={"sentido": "regreso", "jornadas": True}).json()
    assert ida["resumen"]["buses"] == 1 and reg["resumen"]["buses"] == 2 and reg["resumen"]["costo_total"] == 200
    assert sorted(r["hora"] for r in reg["rutas"]) == ["14:00", "16:45"]
    assert all(r["sentido"] == "regreso" for r in reg["rutas"])
    assert reg["parametros"]["sentido"] == "regreso" and reg["parametros"]["jornadas"] is True
    # el mapa debe recorrer del trazado de la finca a los paraderos: el regreso sale de la finca
    assert reg["resumen"]["costo_regreso"] == 200 and reg["resumen"]["costo_ida"] == 0


def test_ambos_cuenta_cada_persona_una_vez_y_no_se_compara_con_la_red(admin):
    _datos(admin)
    c = admin.post("/api/simulador/ejecutar", json={"sentido": "ambos", "jornadas": True}).json()
    r = c["resumen"]
    assert r["personas"] == 20 and r["costo_ida"] == 100 and r["costo_regreso"] == 200 and r["costo_total"] == 300
    assert r["diferencia_pct"] is None and any("ida y regreso" in a for a in r["advertencias"])
    assert {x["sentido"] for x in c["rutas"]} == {"ida", "regreso"}
    assert r["costo_por_persona"] == 15


def test_horas_extra_se_reportan_sin_inventar_recargo(admin):
    _datos(admin)
    r = admin.post("/api/simulador/ejecutar", json={"sentido": "regreso", "jornadas": True}).json()["resumen"]
    # 10 personas con 06:00-16:45 (2,75 h sobre 8 h normales); las de 06:00-14:00 no pasan
    assert r["personas_hora_extra"] == 10 and r["horas_extra_personas"] == 27.5
    assert r["costo_regreso_hora_extra"] == 100  # el regreso de las 16:45


def test_sentido_invalido_es_422(admin):
    assert admin.post("/api/simulador/ejecutar", json={"sentido": "x"}).status_code == 422


def test_trabajo_en_segundo_plano_con_regreso(admin):
    _datos(admin)
    t = admin.post("/api/simulador/trabajos", json={"sentido": "regreso", "jornadas": True}).json()
    fin = t
    for _ in range(200):
        fin = admin.get(f"/api/simulador/trabajos/{t['id']}").json()
        if fin["estado"] in ("terminado", "error"):
            break
        time.sleep(0.05)
    assert fin["estado"] == "terminado", fin
    assert admin.get(f"/api/corridas/{fin['corrida_id']}").json()["resumen"]["buses"] == 2


def test_un_escenario_alto_reparte_las_sinteticas_entre_las_jornadas_de_la_celda(admin):
    _datos(admin)
    e = admin.post("/api/escenarios", json={"nombre": "Alto", "factor_global": 1.5}).json()
    c = admin.post("/api/simulador/ejecutar", json={"escenario_id": e["id"], "sentido": "regreso",
                                                    "jornadas": True}).json()
    assert c["resumen"]["personas_sinteticas"] == 10 and c["resumen"]["personas"] == 30
    assert sorted({r["hora"] for r in c["rutas"]}) == ["14:00", "16:45"]  # ninguna cae en "sin jornada"
