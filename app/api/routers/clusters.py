# ruff: noqa: B008  (idioma de FastAPI: Depends/Query en los valores por defecto)
"""Clusters de fincas activas (2.2): qué fincas pueden compartir ruta."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import get_db, usuario_actual
from app.core.config import settings
from app.db.modelos import Finca, Persona
from app.services.clusters import agrupar_fincas

router = APIRouter(prefix="/clusters", tags=["clusters"])


class FincaCluster(BaseModel):
    id: int
    nombre: str
    lat: float
    lon: float
    personas: int


class ClusterOut(BaseModel):
    cluster: int
    fincas: list[FincaCluster]
    personas: int


class ClustersOut(BaseModel):
    radio_km: float
    max_fincas: int
    clusters: list[ClusterOut]


@router.get("", response_model=ClustersOut)
def clusters(radio_km: Annotated[float | None, Query(gt=0, le=100)] = None,
             max_fincas: Annotated[int | None, Query(ge=1, le=50)] = None, db=Depends(get_db),
             _=Depends(usuario_actual)):
    """Agrupa las fincas activas por distancia (por defecto con la configuración); no guarda nada."""
    radio = radio_km or settings.cluster_radio_km
    tope = max_fincas or settings.cluster_max_fincas
    fincas = {f.id: f for f in db.scalars(select(Finca).where(Finca.activo.is_(True)))}
    personas = dict(db.execute(select(Persona.finca_id, func.count()).where(Persona.activo.is_(True))
                               .group_by(Persona.finca_id)).all())
    grupos = agrupar_fincas({i: (f.lat, f.lon) for i, f in fincas.items()}, radio, tope)
    salida = [{"cluster": n, "personas": sum(personas.get(i, 0) for i in g),
               "fincas": [{"id": i, "nombre": fincas[i].nombre, "lat": fincas[i].lat, "lon": fincas[i].lon,
                           "personas": personas.get(i, 0)} for i in g]}
              for n, g in enumerate(grupos, start=1)]
    return {"radio_km": radio, "max_fincas": tope, "clusters": salida}
