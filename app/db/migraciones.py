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

from app.db.base import Base
from app.db.esquema import verificar_esquema

log = logging.getLogger("app.migraciones")

VERSION_BASE = 1  # esquema vigente al introducir este sistema


@dataclass(frozen=True)
class Migracion:
    version: int
    descripcion: str
    aplicar: Callable[[Connection], None]


MIGRACIONES: list[Migracion] = []  # la siguiente a registrar es la versión 2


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
    if actual == 0:  # base anterior a este sistema: debe coincidir con los modelos actuales
        Base.metadata.create_all(engine)  # tablas que se hayan añadido después de la base
        verificar_esquema(engine)
        _fijar_version(engine, VERSION_BASE)
        actual = VERSION_BASE
    pendientes = sorted((m for m in MIGRACIONES if m.version > actual), key=lambda m: m.version)
    if pendientes:
        _respaldar(engine, actual)
        for m in pendientes:
            _aplicar(engine, m)
    Base.metadata.create_all(engine)  # tablas nuevas que ninguna migración creó
    verificar_esquema(engine)  # red de seguridad: que los modelos y la base coincidan
