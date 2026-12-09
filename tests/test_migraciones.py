"""Migraciones de esquema (C1): versión en PRAGMA user_version, copia previa y reversión si falla."""

import sqlite3

import pytest
from sqlalchemy import inspect

from app.db import migraciones as mig
from app.db.base import Base, crear_engine
from app.db.migraciones import Migracion, preparar_base, version_esperada

USAN_LAS_REALES = {"test_las_migraciones_registradas_son_consecutivas_desde_la_version_base",
                   "test_migracion_2_crea_trabajos_sobre_una_base_anterior_con_datos",
                   "test_migracion_3_agrega_geometria_a_las_rutas_conservando_las_filas",
                   "test_migracion_4_crea_escenarios_y_corridas_escenario_id_conservando_corridas",
                   "test_migracion_5_agrega_fincas_a_las_rutas_conservando_las_filas",
                   "test_migracion_6_agrega_jornadas_y_columnas_conservando_las_filas",
                   "test_migracion_7_agrega_disponibles_a_los_tipos_de_bus_conservando_las_filas"}


@pytest.fixture(autouse=True)
def _sin_migraciones_reales(request, monkeypatch):
    """Las pruebas del mecanismo parten de la lista vacía (base = versión 1) y registran las suyas."""
    if request.node.originalname not in USAN_LAS_REALES:
        monkeypatch.setattr(mig, "MIGRACIONES", [])


def _engine(tmp_path):
    return crear_engine(f"sqlite:///{(tmp_path / 't.db').as_posix()}")


def _version(engine) -> int:
    with engine.connect() as con:
        return con.exec_driver_sql("PRAGMA user_version").scalar()


def _columnas(engine, tabla) -> list[str]:
    with engine.connect() as con:
        return [f[1] for f in con.exec_driver_sql(f'PRAGMA table_info("{tabla}")').fetchall()]


def _finca(engine, nombre="A"):
    with engine.connect() as con:
        con.exec_driver_sql("INSERT INTO fincas (nombre, lat, lon, activo) VALUES (?, 4.7, -74.1, 1)", (nombre,))
        con.commit()


def _respaldos(tmp_path):
    return sorted(tmp_path.glob("t.db.v*.bak"))


def _add(sql):
    return lambda con: con.exec_driver_sql(sql)


def test_las_migraciones_registradas_son_consecutivas_desde_la_version_base():
    versiones = [m.version for m in mig.MIGRACIONES]
    assert versiones == list(range(mig.VERSION_BASE + 1, mig.VERSION_BASE + 1 + len(versiones)))
    assert version_esperada() == (versiones[-1] if versiones else mig.VERSION_BASE)


def test_base_nueva_crea_las_tablas_y_queda_en_la_ultima_version(tmp_path):
    e = _engine(tmp_path)
    preparar_base(e)
    assert _columnas(e, "fincas")
    assert _version(e) == version_esperada()
    assert _respaldos(tmp_path) == []


def test_base_sin_version_y_compatible_se_sella_como_base_sin_tocar_datos(tmp_path):
    e = _engine(tmp_path)
    Base.metadata.create_all(e)  # como una base creada por la versión anterior de la app
    _finca(e)
    assert _version(e) == 0
    preparar_base(e)
    assert _version(e) == version_esperada()
    with e.connect() as con:
        assert con.exec_driver_sql("SELECT nombre FROM fincas").scalar() == "A"
    assert _respaldos(tmp_path) == []


def test_base_sin_version_e_incompatible_se_rechaza_con_mensaje_claro(tmp_path):
    e = _engine(tmp_path)
    Base.metadata.create_all(e)
    with e.connect() as con:
        con.exec_driver_sql("ALTER TABLE fincas RENAME COLUMN lat TO latitud")
        con.commit()
    with pytest.raises(RuntimeError, match="versión anterior"):
        preparar_base(e)
    assert _version(e) == 0  # no se sella una base que no coincide


def test_migracion_pendiente_se_aplica_conserva_datos_y_deja_copia_previa(tmp_path, monkeypatch):
    e = _engine(tmp_path)
    preparar_base(e)
    _finca(e)
    monkeypatch.setattr(mig, "MIGRACIONES",
                        [Migracion(2, "notas en fincas", _add("ALTER TABLE fincas ADD COLUMN notas TEXT"))])
    preparar_base(e)
    assert "notas" in _columnas(e, "fincas")
    assert _version(e) == 2
    with e.connect() as con:
        assert con.exec_driver_sql("SELECT nombre FROM fincas").scalar() == "A"
    (copia,) = _respaldos(tmp_path)
    anterior = sqlite3.connect(copia)
    try:
        assert anterior.execute("PRAGMA user_version").fetchone()[0] == 1
        assert "notas" not in [f[1] for f in anterior.execute("PRAGMA table_info(fincas)")]
        assert anterior.execute("SELECT nombre FROM fincas").fetchone()[0] == "A"
    finally:
        anterior.close()


def test_migracion_que_falla_se_revierte_completa_y_la_base_sigue_en_su_version(tmp_path, monkeypatch):
    e = _engine(tmp_path)
    preparar_base(e)
    _finca(e)

    def rota(con):
        con.exec_driver_sql("ALTER TABLE fincas ADD COLUMN a TEXT")
        raise ValueError("boom")

    monkeypatch.setattr(mig, "MIGRACIONES", [Migracion(2, "rota", rota)])
    with pytest.raises(RuntimeError, match="migración 2"):
        preparar_base(e)
    assert "a" not in _columnas(e, "fincas")  # el DDL parcial se deshizo
    assert _version(e) == 1
    assert len(_respaldos(tmp_path)) == 1


def test_varias_migraciones_se_aplican_en_orden_y_solo_una_vez(tmp_path, monkeypatch):
    e = _engine(tmp_path)
    preparar_base(e)
    orden = []

    def paso(n, sql):
        def _f(con):
            orden.append(n)
            con.exec_driver_sql(sql)
        return _f

    monkeypatch.setattr(mig, "MIGRACIONES", [
        Migracion(3, "c", paso(3, "ALTER TABLE fincas ADD COLUMN c TEXT")),
        Migracion(2, "b", paso(2, "ALTER TABLE fincas ADD COLUMN b TEXT")),  # desordenadas a propósito
    ])
    preparar_base(e)
    preparar_base(e)  # reiniciar la app no reaplica nada
    assert orden == [2, 3]
    assert _version(e) == 3


def test_base_de_una_version_mas_nueva_que_la_app_se_rechaza(tmp_path):
    e = _engine(tmp_path)
    preparar_base(e)
    with e.connect() as con:
        con.exec_driver_sql(f"PRAGMA user_version={version_esperada() + 5}")
        con.commit()
    with pytest.raises(RuntimeError, match="más nueva"):
        preparar_base(e)


def test_migracion_ya_aplicada_por_otro_proceso_se_omite(tmp_path, monkeypatch):
    """Dos procesos arrancando a la vez: el segundo relee la versión bajo candado y no reaplica."""
    e = _engine(tmp_path)
    preparar_base(e)
    llamadas = []
    m = Migracion(2, "x", lambda con: llamadas.append(1))
    monkeypatch.setattr(mig, "_leer_version", lambda engine: 2)  # bajo candado ya figura la 2
    mig._aplicar(e, m)
    assert llamadas == []
    assert _version(e) == 1  # no tocó la versión: la otra instancia ya la había subido


@pytest.mark.parametrize("sellada", [0, 1], ids=["sin_version", "version_1"])
def test_migracion_2_crea_trabajos_sobre_una_base_anterior_con_datos(tmp_path, sellada):
    """C9b: una base sin la tabla de trabajos (sin versión o en la 1) se actualiza sin perder datos."""
    e = _engine(tmp_path)
    v1 = [t for n, t in Base.metadata.tables.items() if n != "trabajos"]
    Base.metadata.create_all(e, tables=v1)
    mig._fijar_version(e, sellada)
    _finca(e)
    assert "trabajos" not in inspect(e).get_table_names()
    preparar_base(e)
    assert _version(e) == version_esperada() >= 2
    assert _columnas(e, "trabajos") == ["id", "usuario_id", "tipo", "estado", "parametros", "creado",
                                        "iniciado", "terminado", "corrida_id", "error"]
    with e.connect() as con:
        assert con.exec_driver_sql("SELECT nombre FROM fincas").scalar() == "A"
    (copia,) = _respaldos(tmp_path)
    anterior = sqlite3.connect(copia)
    try:
        assert anterior.execute("PRAGMA user_version").fetchone()[0] == 1
    finally:
        anterior.close()


@pytest.mark.parametrize("sellada", [0, 2], ids=["sin_version", "version_2"])
def test_migracion_3_agrega_geometria_a_las_rutas_conservando_las_filas(tmp_path, sellada):
    """Carretera: ``corrida_rutas.geometria``. Una base vieja (con o sin versión) con corridas la recibe en NULL."""
    e = _engine(tmp_path)
    Base.metadata.create_all(e)
    with e.connect() as con:
        con.exec_driver_sql("ALTER TABLE corrida_rutas DROP COLUMN geometria")  # el esquema de antes
        con.exec_driver_sql("INSERT INTO usuarios (usuario, nombre, clave_hash, rol, activo, creado) "
                            "VALUES ('u', 'U', 'x', 'admin', 1, '2026-01-01')")
        con.exec_driver_sql("INSERT INTO corridas (usuario_id, creada, parametros, resumen) "
                            "VALUES (1, '2026-01-01', '{}', '{}')")
        con.exec_driver_sql("INSERT INTO corrida_rutas (corrida_id, ruta_simulada, finca_id, paraderos, personas, "
                            "km, minutos_max, tipo_bus, capacidad, buses, costo_total) "
                            "VALUES (1, 1, 1, '[]', 5, 2.5, 10, 'BUS', 40, 1, 100)")
        con.commit()
    mig._fijar_version(e, sellada)
    assert "geometria" not in _columnas(e, "corrida_rutas")
    preparar_base(e)
    assert "geometria" in _columnas(e, "corrida_rutas") and _version(e) == version_esperada() >= 3
    with e.connect() as con:
        assert con.exec_driver_sql("SELECT personas, km, geometria FROM corrida_rutas").one() == (5, 2.5, None)
    assert _respaldos(tmp_path)  # hubo copia previa


@pytest.mark.parametrize("sellada", [0, 3], ids=["sin_version", "version_3"])
def test_migracion_4_crea_escenarios_y_corridas_escenario_id_conservando_corridas(tmp_path, sellada):
    e = _engine(tmp_path)
    Base.metadata.create_all(e)
    with e.connect() as con:
        con.exec_driver_sql("DROP TABLE escenarios")
        con.exec_driver_sql("ALTER TABLE corridas DROP COLUMN escenario_id")
        con.exec_driver_sql("INSERT INTO usuarios (usuario, nombre, clave_hash, rol, activo, creado) "
                            "VALUES ('u', 'U', 'x', 'admin', 1, '2026-01-01')")
        con.exec_driver_sql("INSERT INTO corridas (usuario_id, creada, parametros, resumen) "
                            "VALUES (1, '2026-01-01', '{}', '{}')")
        con.commit()
    mig._fijar_version(e, sellada)
    preparar_base(e)
    assert _version(e) == version_esperada() >= 4
    assert _columnas(e, "escenarios") == ["id", "nombre", "factor_global", "factor_por_finca", "semilla",
                                          "creado", "usuario_id"]
    assert "escenario_id" in _columnas(e, "corridas")
    with e.connect() as con:
        assert con.exec_driver_sql("SELECT id, escenario_id FROM corridas").one() == (1, None)
    assert _respaldos(tmp_path)


@pytest.mark.parametrize("sellada", [0, 4], ids=["sin_version", "version_4"])
def test_migracion_5_agrega_fincas_a_las_rutas_conservando_las_filas(tmp_path, sellada):
    e = _engine(tmp_path)
    Base.metadata.create_all(e)
    with e.connect() as con:
        con.exec_driver_sql("ALTER TABLE corrida_rutas DROP COLUMN fincas")
        con.exec_driver_sql("INSERT INTO usuarios (usuario, nombre, clave_hash, rol, activo, creado) "
                            "VALUES ('u', 'U', 'x', 'admin', 1, '2026-01-01')")
        con.exec_driver_sql("INSERT INTO corridas (usuario_id, creada, parametros, resumen) "
                            "VALUES (1, '2026-01-01', '{}', '{}')")
        con.exec_driver_sql("INSERT INTO corrida_rutas (corrida_id, ruta_simulada, finca_id, paraderos, personas, km, "
                            "minutos_max, tipo_bus, capacidad, buses, costo_total) "
                            "VALUES (1, 1, 1, '[]', 5, 1.0, 2.0, 'BUS', 40, 1, 100.0)")
        con.commit()
    mig._fijar_version(e, sellada)
    preparar_base(e)
    assert _version(e) == version_esperada() >= 5
    assert "fincas" in _columnas(e, "corrida_rutas")
    with e.connect() as con:
        assert con.exec_driver_sql("SELECT personas, fincas FROM corrida_rutas").one() == (5, None)


@pytest.mark.parametrize("sellada", [0, 5], ids=["sin_version", "version_5"])
def test_migracion_6_agrega_jornadas_y_columnas_conservando_las_filas(tmp_path, sellada):
    e = _engine(tmp_path)
    Base.metadata.create_all(e)
    with e.connect() as con:
        con.exec_driver_sql("PRAGMA foreign_keys=OFF")
        con.exec_driver_sql("DROP TABLE personas")  # SQLite no borra una columna con clave foránea: se recrea la anterior
        con.exec_driver_sql("CREATE TABLE personas (id INTEGER NOT NULL PRIMARY KEY, identificacion VARCHAR(40) NOT NULL "
                            "UNIQUE, nombre VARCHAR(200) NOT NULL, paradero_id INTEGER REFERENCES paraderos (id), "
                            "finca_id INTEGER NOT NULL REFERENCES fincas (id), activo BOOLEAN NOT NULL)")
        con.exec_driver_sql("ALTER TABLE corrida_rutas DROP COLUMN sentido")
        con.exec_driver_sql("ALTER TABLE corrida_rutas DROP COLUMN hora")
        con.exec_driver_sql("DROP TABLE jornadas")
        con.exec_driver_sql("INSERT INTO fincas (nombre, lat, lon, activo) VALUES ('F', 4.8, -74.2, 1)")
        con.exec_driver_sql("INSERT INTO personas (identificacion, nombre, finca_id, activo) VALUES ('1', 'x', 1, 1)")
        con.exec_driver_sql("INSERT INTO usuarios (usuario, nombre, clave_hash, rol, activo, creado) "
                            "VALUES ('u', 'U', 'x', 'admin', 1, '2026-01-01')")
        con.exec_driver_sql("INSERT INTO corridas (usuario_id, creada, parametros, resumen) "
                            "VALUES (1, '2026-01-01', '{}', '{}')")
        con.exec_driver_sql("INSERT INTO corrida_rutas (corrida_id, ruta_simulada, finca_id, paraderos, personas, km, "
                            "minutos_max, tipo_bus, capacidad, buses, costo_total) "
                            "VALUES (1, 1, 1, '[]', 5, 1.0, 2.0, 'BUS', 40, 1, 100.0)")
        con.commit()
    mig._fijar_version(e, sellada)
    preparar_base(e)
    assert _version(e) == version_esperada() >= 6
    assert _columnas(e, "jornadas") == ["id", "nombre", "hora_entrada", "hora_salida", "activo"]
    with e.connect() as con:
        assert con.exec_driver_sql("SELECT identificacion, jornada_id FROM personas").one() == ("1", None)
        assert con.exec_driver_sql("SELECT personas, sentido, hora FROM corrida_rutas").one() == (5, None, None)


@pytest.mark.parametrize("sellada", [0, 6], ids=["sin_version", "version_6"])
def test_migracion_7_agrega_disponibles_a_los_tipos_de_bus_conservando_las_filas(tmp_path, sellada):
    e = _engine(tmp_path)
    Base.metadata.create_all(e)
    with e.connect() as con:
        con.exec_driver_sql("ALTER TABLE tipos_bus DROP COLUMN disponibles")
        con.exec_driver_sql("INSERT INTO tipos_bus (tipo, capacidad, costo, activo) VALUES ('BUS', 40, 458000.0, 1)")
        con.commit()
    mig._fijar_version(e, sellada)
    preparar_base(e)
    assert _version(e) == version_esperada() >= 7
    assert "disponibles" in _columnas(e, "tipos_bus")
    with e.connect() as con:
        assert con.exec_driver_sql("SELECT tipo, capacidad, disponibles FROM tipos_bus").one() == ("BUS", 40, None)
