"""Migraciones de esquema de SQLite, sin dependencias externas.

``create_all`` crea las tablas que faltan pero no altera las existentes, así que cada cambio de
columnas necesita una migración. La versión del esquema vive en el ``PRAGMA user_version`` del
propio archivo SQLite:

- Base nueva (sin tablas): ``create_all`` y se sella con la última versión.
- Base existente sin versión (0): es la de antes de este sistema. Si coincide con los modelos
  (``verificar_esquema``) se sella como ``VERSION_BASE``; si no, se rechaza con un mensaje claro.
- Base con versión menor que la de la app: se hace una copia (API de respaldo de SQLite, segura
  con WAL) y se aplican en orden las migraciones pendientes. Cada una corre en su propia
  transacción ``BEGIN IMMEDIATE`` junto con el cambio de versión: o se aplica entera o se revierte.
- Base con versión mayor (creada por una app más nueva): se rechaza; no hay migraciones hacia atrás.

Cómo añadir un cambio de esquema (regla 9 de AGENTS.md):

1. Cambiar ``modelos.py`` y ``docs/CONTRATO_API.md``.
2. Escribir la función ``def _v2(con): con.exec_driver_sql("ALTER TABLE ...")`` (SQL explícito, no
   los modelos: la migración debe seguir significando lo mismo aunque los modelos cambien después).
3. Registrar ``Migracion(2, "descripción", _v2)`` en ``MIGRACIONES`` (versiones consecutivas).
4. Una prueba que parta de una base en la versión anterior con datos.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import inspect
from sqlalchemy.engine import Connection, Engine

from app.db import modelos  # noqa: F401  (registra las tablas en Base.metadata: sin esto create_all no haría nada)
from app.db.base import Base
from app.db.esquema import verificar_esquema

log = logging.getLogger("app.migraciones")

VERSION_BASE = 1  # esquema vigente al introducir este sistema


@dataclass(frozen=True)
class Migracion:
    version: int
    descripcion: str
    aplicar: Callable[[Connection], None]
    # Columnas ("tabla.columna") que agrega: una base sin versión se acepta aunque aún no las tenga.
    agrega: tuple[str, ...] = ()


def _v2(con: Connection) -> None:
    """C9b: trabajos de simulación en segundo plano.

    ``IF NOT EXISTS`` porque una base sin versión (0) pasa antes por ``create_all``, que ya crea las tablas
    nuevas: toda migración que crea una tabla debe tolerar que exista.
    """
    con.exec_driver_sql("""
        CREATE TABLE IF NOT EXISTS trabajos (
            id INTEGER NOT NULL PRIMARY KEY,
            usuario_id INTEGER NOT NULL REFERENCES usuarios (id),
            tipo VARCHAR(30) NOT NULL,
            estado VARCHAR(15) NOT NULL,
            parametros JSON NOT NULL,
            creado DATETIME NOT NULL,
            iniciado DATETIME,
            terminado DATETIME,
            corrida_id INTEGER,
            error TEXT
        )""")


def _v3(con: Connection) -> None:
    """Carretera: recorrido por calles de cada ruta de una corrida (NULL en las anteriores)."""
    columnas = [f[1] for f in con.exec_driver_sql("PRAGMA table_info(corrida_rutas)").fetchall()]
    if "geometria" not in columnas:  # idempotente, como _v2
        con.exec_driver_sql("ALTER TABLE corrida_rutas ADD COLUMN geometria JSON")


def _v4(con: Connection) -> None:
    """2.3 Escenarios: tabla escenarios y corridas.escenario_id (NULL en las anteriores). Idempotente."""
    con.exec_driver_sql("""
        CREATE TABLE IF NOT EXISTS escenarios (
            id INTEGER NOT NULL PRIMARY KEY,
            nombre VARCHAR(100) NOT NULL UNIQUE,
            factor_global FLOAT NOT NULL,
            factor_por_finca JSON NOT NULL,
            semilla INTEGER NOT NULL,
            creado DATETIME NOT NULL,
            usuario_id INTEGER REFERENCES usuarios (id)
        )""")
    columnas = [f[1] for f in con.exec_driver_sql("PRAGMA table_info(corridas)").fetchall()]
    if "escenario_id" not in columnas:
        con.exec_driver_sql("ALTER TABLE corridas ADD COLUMN escenario_id INTEGER")


def _v5(con: Connection) -> None:
    """2.2 Clusters: fincas en orden de descarga de cada ruta (NULL en las anteriores). Idempotente."""
    columnas = [f[1] for f in con.exec_driver_sql("PRAGMA table_info(corrida_rutas)").fetchall()]
    if "fincas" not in columnas:
        con.exec_driver_sql("ALTER TABLE corrida_rutas ADD COLUMN fincas JSON")


def _v6(con: Connection) -> None:
    """2.4 Jornadas y regreso: tabla jornadas, personas.jornada_id y sentido/hora de cada ruta. Idempotente."""
    con.exec_driver_sql("""
        CREATE TABLE IF NOT EXISTS jornadas (
            id INTEGER NOT NULL PRIMARY KEY,
            nombre VARCHAR(100) NOT NULL,
            hora_entrada VARCHAR(5) NOT NULL,
            hora_salida VARCHAR(5) NOT NULL,
            activo BOOLEAN NOT NULL,
            UNIQUE (hora_entrada, hora_salida)
        )""")
    for tabla, columna, tipo in (("personas", "jornada_id", "INTEGER REFERENCES jornadas (id)"),
                                 ("corrida_rutas", "sentido", "VARCHAR(10)"), ("corrida_rutas", "hora", "VARCHAR(5)")):
        columnas = [f[1] for f in con.exec_driver_sql(f"PRAGMA table_info({tabla})").fetchall()]
        if columna not in columnas:
            con.exec_driver_sql(f"ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}")


def _v7(con: Connection) -> None:
    """Límite de flota: tipos_bus.disponibles (NULL = sin límite). Idempotente."""
    columnas = [f[1] for f in con.exec_driver_sql("PRAGMA table_info(tipos_bus)").fetchall()]
    if "disponibles" not in columnas:
        con.exec_driver_sql("ALTER TABLE tipos_bus ADD COLUMN disponibles INTEGER")


MIGRACIONES: list[Migracion] = [
    Migracion(2, "tabla trabajos (simulación en segundo plano)", _v2),
    Migracion(3, "corrida_rutas.geometria (recorrido por calles)", _v3, agrega=("corrida_rutas.geometria",)),
    Migracion(4, "tabla escenarios y corridas.escenario_id", _v4, agrega=("corridas.escenario_id",)),
    Migracion(5, "corrida_rutas.fincas (rutas de varias fincas)", _v5, agrega=("corrida_rutas.fincas",)),
    Migracion(6, "jornadas, personas.jornada_id y sentido/hora de las rutas", _v6,
              agrega=("personas.jornada_id", "corrida_rutas.sentido", "corrida_rutas.hora")),
    Migracion(7, "tipos_bus.disponibles (límite de flota)", _v7, agrega=("tipos_bus.disponibles",)),
]


def version_esperada() -> int:
    return max([VERSION_BASE, *(m.version for m in MIGRACIONES)])


def _leer_version(engine: Engine) -> int:
    with engine.connect() as con:
        return con.exec_driver_sql("PRAGMA user_version").scalar()


def _fijar_version(engine: Engine, version: int) -> None:
    with engine.connect() as con:
        con.exec_driver_sql(f"PRAGMA user_version={int(version)}")
        con.commit()


def _respaldar(engine: Engine, version: int) -> Path | None:
    """Copia consistente del archivo antes de migrar (``<base>.v<N>.<fecha>.bak``); None en memoria."""
    ruta = engine.url.database
    if not ruta or ruta == ":memory:":
        return None
    sello = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    destino = Path(f"{ruta}.v{version}.{sello}.bak")
    origen_con, destino_con = sqlite3.connect(ruta), sqlite3.connect(destino)
    try:
        origen_con.backup(destino_con)
    finally:
        destino_con.close()
        origen_con.close()
    log.info("copia previa a la migración: %s", destino)
    return destino


def _aplicar(engine: Engine, m: Migracion) -> None:
    """Una migración en su propia transacción; relee la versión bajo candado (otro proceso pudo aplicarla)."""
    with engine.connect() as con:
        con.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            if _leer_version(engine) >= m.version:  # otro proceso llegó primero
                con.exec_driver_sql("ROLLBACK")
                return
            m.aplicar(con)
            con.exec_driver_sql(f"PRAGMA user_version={int(m.version)}")
            con.exec_driver_sql("COMMIT")
        except Exception as e:
            con.exec_driver_sql("ROLLBACK")
            raise RuntimeError(
                f"La migración {m.version} ({m.descripcion}) falló y se revirtió; la base sigue en la "
                f"versión {m.version - 1}. Hay una copia previa junto al archivo de la base. Causa: {e}") from e
    log.info("migración %s aplicada: %s", m.version, m.descripcion)


def preparar_base(engine: Engine) -> None:
    """Deja la base lista y en la versión vigente: crear, sellar o migrar (ver el módulo)."""
    if engine.dialect.name != "sqlite":
        Base.metadata.create_all(engine)
        return
    esperada = version_esperada()
    if not set(inspect(engine).get_table_names()) & set(Base.metadata.tables):
        Base.metadata.create_all(engine)
        _fijar_version(engine, esperada)
        return

    actual = _leer_version(engine)
    if actual > esperada:
        raise RuntimeError(
            f"La base de datos es de una versión más nueva ({actual}) que esta aplicación ({esperada}). "
            "Actualiza la aplicación; no hay migraciones hacia atrás.")
    if actual == 0:  # base anterior a este sistema: debe coincidir con los modelos, salvo lo que las migraciones agregan
        Base.metadata.create_all(engine)  # tablas que se hayan añadido después de la base
        verificar_esquema(engine, frozenset(c for m in MIGRACIONES for c in m.agrega))
        _fijar_version(engine, VERSION_BASE)
        actual = VERSION_BASE
    pendientes = sorted((m for m in MIGRACIONES if m.version > actual), key=lambda m: m.version)
    if pendientes:
        _respaldar(engine, actual)
        for m in pendientes:
            _aplicar(engine, m)
    Base.metadata.create_all(engine)  # tablas nuevas que ninguna migración creó
    verificar_esquema(engine)  # red de seguridad: que los modelos y la base coincidan
