# ruff: noqa: B008  (idioma de FastAPI: Depends/Body en los valores por defecto)
"""Escenarios de personal alto/bajo (2.3): CRUD y comparación con la corrida base."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    IdPath,
    PaginaQ,
    PorPaginaQ,
    get_db,
    requiere_admin,
    usuario_actual,
)
from app.core.config import settings
from app.core.errores import Conflicto, Validacion
from app.db.modelos import Corrida, Escenario, Finca
from app.repository.auditoria import cambios, registrar
from app.repository.base import listar, obtener
from app.schemas.comun import Pagina
from app.schemas.escenarios import (
    ComparacionOut,
    EscenarioEdit,
    EscenarioIn,
    EscenarioOut,
)

router = APIRouter(prefix="/escenarios", tags=["escenarios"])

# Indicadores del resumen que se comparan (escenario - base).
INDICADORES = ("personas", "personas_sinteticas", "rutas", "buses", "costo_total", "costo_por_persona",
               "ocupacion_pct", "km_total", "minutos_prom", "minutos_max", "cobertura_pct",
               "personas_sin_servicio")
PARAMETROS = (("velocidad_kmh", "velocidad"), ("tiempo_max_min", "tiempo máximo de viaje"),
              ("modo_distancia", "modo de distancia"))


def _validar_fincas(db: Session, por_finca: dict[str, float]) -> None:
    ids = {int(k) for k in por_finca}
    if not ids:
        return
    existentes = set(db.scalars(select(Finca.id).where(Finca.id.in_(ids))))
    if faltan := sorted(ids - existentes):
        raise Validacion("Hay fincas que no existen.",
                         [{"campo": f"factor_por_finca.{i}", "mensaje": "No existe."} for i in faltan])


def _confirmar(db: Session) -> None:
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise Conflicto("Ya existe un escenario con ese nombre.",
                        [{"campo": "nombre", "mensaje": "Ya existe."}]) from e


def _ver(e: Escenario) -> dict:
    return EscenarioOut.model_validate(e).model_dump(mode="json")


@router.get("", response_model=Pagina[EscenarioOut])
def lista(pagina: PaginaQ = 1, por_pagina: PorPaginaQ = settings.por_pagina_defecto, db=Depends(get_db),
          _=Depends(usuario_actual)):
    items, total = listar(db, Escenario, pagina, por_pagina)
    return {"items": items, "total": total, "pagina": pagina, "por_pagina": por_pagina}


@router.get("/{id_}", response_model=EscenarioOut)
def uno(id_: IdPath, db=Depends(get_db), _=Depends(usuario_actual)):
    return obtener(db, Escenario, id_, "El escenario")


@router.post("", response_model=EscenarioOut, status_code=201)
def crear(datos: EscenarioIn, request: Request, db=Depends(get_db), usuario=Depends(requiere_admin)):
    _validar_fincas(db, datos.factor_por_finca)
    e = Escenario(**datos.model_dump(), usuario_id=usuario.id)
    db.add(e)
    _confirmar(db)
    registrar(db, request, "crear", "escenario", e.id, {"despues": _ver(e)})
    db.commit()
    return e


@router.patch("/{id_}", response_model=EscenarioOut)
def editar(id_: IdPath, datos: EscenarioEdit, request: Request, db=Depends(get_db), _=Depends(requiere_admin)):
    e = obtener(db, Escenario, id_, "El escenario")
    campos = datos.model_dump(exclude_unset=True)
    if "factor_por_finca" in campos:
        _validar_fincas(db, campos["factor_por_finca"])
    antes = _ver(e)
    for k, v in campos.items():
        setattr(e, k, v)
    _confirmar(db)
    if detalle := cambios(antes, _ver(e)):
        registrar(db, request, "editar", "escenario", e.id, detalle)
    db.commit()
    return e


@router.delete("/{id_}", status_code=204)
def borrar(id_: IdPath, request: Request, db=Depends(get_db), _=Depends(requiere_admin)):
    e = obtener(db, Escenario, id_, "El escenario")
    antes = _ver(e)
    db.delete(e)  # las corridas conservan su snapshot en parametros["escenario"]
    registrar(db, request, "borrar", "escenario", id_, {"antes": antes})
    db.commit()
    return Response(status_code=204)


def _ref(c: Corrida | None) -> dict | None:
    return None if c is None else {"corrida_id": c.id, "creada": c.creada, "parametros": c.parametros,
                                   "resumen": c.resumen}


def _resta(a: dict, b: dict, k: str):
    if k == "personas_sinteticas":  # ausente en corridas sin escenario: cuenta como 0
        return a.get(k, 0) - b.get(k, 0)
    return None if a.get(k) is None or b.get(k) is None else a[k] - b[k]


@router.get("/{id_}/comparar", response_model=ComparacionOut)
def comparar(id_: IdPath, db=Depends(get_db), _=Depends(usuario_actual)):
    """Última corrida del escenario contra la última corrida sin escenario (la base)."""
    obtener(db, Escenario, id_, "El escenario")
    esc = db.scalar(select(Corrida).where(Corrida.escenario_id == id_).order_by(Corrida.id.desc()).limit(1))
    base = db.scalar(select(Corrida).where(Corrida.escenario_id.is_(None)).order_by(Corrida.id.desc()).limit(1))
    diferencias, avisos = None, []
    if esc and base:
        diferencias = {k: _resta(esc.resumen, base.resumen, k) for k in INDICADORES}
        for clave, nombre in PARAMETROS:
            if esc.parametros.get(clave) != base.parametros.get(clave):
                avisos.append(f"La {nombre} difiere entre las corridas ({base.parametros.get(clave)} en la base, "
                              f"{esc.parametros.get(clave)} en el escenario): la comparación mezcla efectos.")
    return {"escenario": _ref(esc), "base": _ref(base), "diferencias": diferencias, "avisos": avisos}
