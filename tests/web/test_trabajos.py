"""Simulación en segundo plano (C9b): el POST responde al instante y el estado se consulta aparte."""

from __future__ import annotations

import threading
import time

import pytest

from app.db.modelos import Corrida, Evento, Trabajo
from app.services import simulacion


def _esperar(cliente, id_, final=("terminado", "error"), limite_s=20):
    fin = time.monotonic() + limite_s
    while time.monotonic() < fin:
        t = cliente.get(f"/api/simulador/trabajos/{id_}").json()
        if t["estado"] in final:
            return t
        time.sleep(0.05)
    raise AssertionError("el trabajo no terminó a tiempo")


def _datos_minimos(admin):
    f = admin.post("/api/fincas", json={"nombre": "F", "lat": 4.80, "lon": -74.24}).json()["id"]
    p = admin.post("/api/paraderos", json={"nombre": "P", "lat": 4.81, "lon": -74.25}).json()["id"]
    admin.post("/api/tipos-bus", json={"tipo": "BUS", "capacidad": 2, "costo": 100})
    for i in range(3):
        admin.post("/api/personas", json={"identificacion": str(i), "nombre": "x", "finca_id": f, "paradero_id": p})


@pytest.fixture
def lenta(monkeypatch):
    """Cálculo que espera una señal: permite ver el estado intermedio."""
    soltar, empezo = threading.Event(), threading.Event()
    real = simulacion.calcular

    def calcular(*a, **k):
        empezo.set()
        assert soltar.wait(20)
        return real(*a, **k)

    monkeypatch.setattr(simulacion, "calcular", calcular)
    yield soltar, empezo
    soltar.set()


def test_el_post_responde_202_con_el_trabajo_y_termina_con_la_corrida(admin):
    _datos_minimos(admin)
    r = admin.post("/api/simulador/trabajos", json={"velocidad_kmh": 30})
    assert r.status_code == 202
    t = r.json()
    assert t["estado"] in ("pendiente", "ejecutando", "terminado")
    assert t["parametros"] == {"velocidad_kmh": 30.0, "tiempo_max_min": None, "escenario_id": None,
                               "agrupar_fincas": False, "sentido": "ida", "jornadas": False}
    fin = _esperar(admin, t["id"])
    assert fin["estado"] == "terminado" and fin["error"] is None
    assert fin["iniciado"] and fin["terminado"]
    corrida = admin.get(f"/api/corridas/{fin['corrida_id']}").json()
    assert corrida["resumen"]["personas"] == 3 and corrida["parametros"]["velocidad_kmh"] == 30


def test_estado_intermedio_y_un_solo_trabajo_activo(admin, lenta):
    soltar, empezo = lenta
    _datos_minimos(admin)
    t = admin.post("/api/simulador/trabajos").json()
    assert empezo.wait(10)
    assert admin.get(f"/api/simulador/trabajos/{t['id']}").json()["estado"] == "ejecutando"
    r = admin.post("/api/simulador/trabajos")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "CONFLICTO"
    soltar.set()
    assert _esperar(admin, t["id"])["estado"] == "terminado"
    # liberado el candado lógico, se puede lanzar otro
    assert admin.post("/api/simulador/trabajos").status_code == 202


def test_un_error_de_validacion_queda_en_el_trabajo_con_su_mensaje(admin):
    t = admin.post("/api/simulador/trabajos").json()  # sin tipos de bus
    fin = _esperar(admin, t["id"])
    assert fin["estado"] == "error" and "tipos de bus" in fin["error"] and fin["corrida_id"] is None


def test_un_fallo_inesperado_no_filtra_detalles_y_libera_el_candado(admin, monkeypatch):
    def roto(*a, **k):
        raise ZeroDivisionError("secreto interno")

    monkeypatch.setattr(simulacion, "calcular", roto)
    t = admin.post("/api/simulador/trabajos").json()
    fin = _esperar(admin, t["id"])
    assert fin["estado"] == "error" and "secreto" not in fin["error"] and "registro" in fin["error"]
    assert admin.post("/api/simulador/trabajos").status_code == 202


def test_parametros_invalidos_422_y_no_crea_trabajo(admin, api):
    assert admin.post("/api/simulador/trabajos", json={"velocidad_kmh": 0}).status_code == 422
    with api.db() as db:
        assert db.query(Trabajo).count() == 0


def test_requiere_sesion_y_un_lector_puede_lanzar_y_consultar(admin, lector, anon):
    assert anon.post("/api/simulador/trabajos").status_code == 401
    assert anon.get("/api/simulador/trabajos/1").status_code == 401
    t = lector.post("/api/simulador/trabajos").json()
    _esperar(lector, t["id"])
    assert admin.get(f"/api/simulador/trabajos/{t['id']}").status_code == 200
    assert lector.get("/api/simulador/trabajos/9999").status_code == 404


def test_la_corrida_queda_auditada_con_el_usuario_que_la_pidio(admin, api):
    _datos_minimos(admin)
    t = admin.post("/api/simulador/trabajos").json()
    fin = _esperar(admin, t["id"])
    with api.db() as db:
        ev = db.query(Evento).filter_by(accion="simular", entidad="corrida", entidad_id=fin["corrida_id"]).one()
        assert ev.usuario == "ana" and db.query(Corrida).count() == 1


def test_al_arrancar_los_trabajos_que_quedaron_activos_se_marcan_interrumpidos(admin, api):
    from app.services import trabajos

    with api.db() as db:
        uid = 1  # ana, creada por la fixture admin
        db.add_all([Trabajo(usuario_id=uid, estado="ejecutando", parametros={}),
                    Trabajo(usuario_id=uid, estado="pendiente", parametros={}),
                    Trabajo(usuario_id=uid, estado="terminado", parametros={})])
        db.commit()
    assert trabajos.marcar_interrumpidos(api.app.state.sessionmaker) == 2
    with api.db() as db:
        estados = sorted((t.estado, t.error is not None) for t in db.query(Trabajo))
    assert estados == [("error", True), ("error", True), ("terminado", False)]
