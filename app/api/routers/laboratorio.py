# ruff: noqa: B008  (idioma de FastAPI: Depends/Body en los valores por defecto)
"""Laboratorio de simulación (POST /api/laboratorio/ejecutar): escenario sintético, solo lectura."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends

from app.api.deps import usuario_actual
from app.core.errores import TiempoAgotado, Validacion
from app.schemas.laboratorio import LaboratorioIn, LaboratorioOut
from app.services.laboratorio import TiempoExcedido, ejecutar_escenario

router = APIRouter(prefix="/laboratorio", tags=["laboratorio"])
log = logging.getLogger("transporte")


@router.post("/ejecutar", response_model=LaboratorioOut)
def ejecutar(params: LaboratorioIn | None = Body(default=None), _=Depends(usuario_actual)):
    """Simula un escenario sintético con la semilla dada. Cualquier sesión; no guarda nada ni audita."""
    cuerpo = (params or LaboratorioIn()).model_dump()
    try:
        return ejecutar_escenario(cuerpo)
    except TiempoExcedido as e:
        log.warning("laboratorio: %s", e)
        raise TiempoAgotado(str(e)) from e
    except ValueError as e:
        # Validación interna del módulo (tamaños, parámetro de barrido). El detalle va al log, no al cliente.
        log.warning("laboratorio: parámetros rechazados: %s", e, exc_info=True)
        raise Validacion("Parámetros no válidos para el laboratorio; revise los rangos del contrato") from e
