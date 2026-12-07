"""Esquemas de escenarios de personal alto/bajo."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.core.config import settings
from app.schemas.comun import FechaUTC, Parcial, Salida

Factor = Annotated[float, Field(gt=0, le=settings.escenario_factor_max)]
Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Semilla = Annotated[int, Field(ge=0, le=2**31 - 1)]


def _claves_de_finca(v: dict[str, float] | None) -> dict[str, float] | None:
    if v is None:
        return None
    for k in v:
        if not k.isdigit() or int(k) < 1:
            raise ValueError(f"la clave {k!r} no es un id de finca")
    return {str(int(k)): f for k, f in v.items()}


class EscenarioIn(BaseModel):
    nombre: Nombre
    factor_global: Factor = 1.0
    factor_por_finca: dict[str, Factor] = {}
    semilla: Semilla = 0

    _claves = field_validator("factor_por_finca")(_claves_de_finca)


class EscenarioEdit(Parcial):
    nombre: Nombre | None = None
    factor_global: Factor | None = None
    factor_por_finca: dict[str, Factor] | None = None
    semilla: Semilla | None = None

    _claves = field_validator("factor_por_finca")(_claves_de_finca)


class EscenarioOut(Salida):
    id: int
    nombre: str
    factor_global: float
    factor_por_finca: dict[str, float]
    semilla: int
    creado: FechaUTC


class CorridaRef(BaseModel):
    corrida_id: int
    creada: FechaUTC
    parametros: dict
    resumen: dict


class ComparacionOut(BaseModel):
    escenario: CorridaRef | None
    base: CorridaRef | None
    diferencias: dict[str, float | None] | None
    avisos: list[str]
