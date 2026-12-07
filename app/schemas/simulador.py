"""Esquemas del simulador y las corridas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.core.config import settings
from app.schemas.comun import FechaUTC, IdRef


class ParametrosIn(BaseModel):
    velocidad_kmh: float | None = Field(default=None, gt=0, le=settings.velocidad_max_kmh)
    tiempo_max_min: float | None = Field(default=None, gt=0, le=settings.tiempo_max_limite_min)
    agrupar_fincas: bool = False  # rutas que bajan personas en varias fincas cercanas (2.2)
    escenario_id: IdRef | None = None  # escala la demanda y la línea base (2.3)


class ParaderoRuta(BaseModel):
    id: int
    nombre: str | None
    lat: float | None
    lon: float | None


class FincaRuta(BaseModel):
    id: int
    nombre: str | None = None
    personas: int


class RutaOut(BaseModel):
    ruta_simulada: int
    finca_id: int
    finca_nombre: str | None = None
    paraderos: list[ParaderoRuta]
    personas: int
    km: float
    minutos_max: float
    tipo_bus: str
    capacidad: int
    buses: int
    costo_total: float
    # Recorrido por calles [[lat, lon], ...]; null si se calculó en línea recta (o corrida anterior).
    geometria: list[tuple[float, float]] | None = None
    # Fincas en orden de descarga; null en corridas anteriores (una sola finca: finca_id).
    fincas: list[FincaRuta] | None = None


class SinServicioOut(BaseModel):
    finca_id: int
    paradero_id: int
    personas: int
    paradero_nombre: str | None = None
    lat: float | None = None
    lon: float | None = None
    finca_nombre: str | None = None


class TrabajoOut(BaseModel):
    id: int
    estado: str
    parametros: dict
    creado: FechaUTC
    iniciado: FechaUTC | None
    terminado: FechaUTC | None
    corrida_id: int | None
    error: str | None


class CorridaResumenOut(BaseModel):
    id: int
    creada: FechaUTC
    usuario: str
    resumen: dict


class CorridaOut(CorridaResumenOut):
    parametros: dict
    rutas: list[RutaOut]
    sin_servicio: list[SinServicioOut]
