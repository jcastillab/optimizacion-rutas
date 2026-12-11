"""Esquemas del laboratorio de simulación: entrada (límites de config) y salida (forma de cada sección)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from app.core.config import settings

# Números finitos: NaN e infinitos no tienen sentido como tamaño, radio ni tiempo.
Finito = Annotated[float, Field(allow_inf_nan=False)]

PARAMETROS_BARRIDO = Literal["velocidad_kmh", "tiempo_max_min", "radio_cluster_km"]


class BarridoIn(BaseModel):
    parametro: PARAMETROS_BARRIDO
    valores: list[Finito] = Field(min_length=1, max_length=settings.laboratorio_max_valores_barrido)

    @model_validator(mode="after")
    def _rango_del_parametro(self):
        if self.parametro == "radio_cluster_km":
            ok = all(0 <= v <= settings.laboratorio_radio_cluster_max_km for v in self.valores)
            rango = f"entre 0 y {settings.laboratorio_radio_cluster_max_km:g}"
        else:
            maximo = settings.velocidad_max_kmh if self.parametro == "velocidad_kmh" else settings.tiempo_max_limite_min
            ok = all(0 < v <= maximo for v in self.valores)
            rango = f"mayores que 0 y como máximo {maximo:g}"
        if not ok:
            raise ValueError(f"los valores de {self.parametro} deben estar {rango}")
        return self


class LaboratorioIn(BaseModel):
    """Cuerpo de POST /api/laboratorio/ejecutar. Todo tiene valor por defecto (config) y rango (422 si se excede)."""

    semilla: int = Field(default=settings.laboratorio_semilla_defecto, ge=0, le=settings.laboratorio_semilla_max)
    n_fincas: int = Field(default=settings.laboratorio_n_fincas_defecto, ge=1, le=settings.laboratorio_max_fincas)
    n_paraderos: int = Field(default=settings.laboratorio_n_paraderos_defecto, ge=2,
                             le=settings.laboratorio_max_paraderos)
    n_personas: int = Field(default=settings.laboratorio_n_personas_defecto, ge=1,
                            le=settings.laboratorio_max_personas)
    velocidad_kmh: Finito = Field(default=settings.velocidad_bus_kmh, gt=0, le=settings.velocidad_max_kmh)
    tiempo_max_min: Finito = Field(default=settings.tiempo_max_viaje_min, gt=0,
                                   le=settings.tiempo_max_limite_min)
    agrupar: bool = False
    radio_cluster_km: Finito = Field(default=settings.cluster_radio_km, ge=0,
                                     le=settings.laboratorio_radio_cluster_max_km)
    max_fincas: int = Field(default=min(settings.cluster_max_fincas, settings.laboratorio_max_fincas), ge=1,
                            le=settings.laboratorio_max_fincas)
    radio_fusion_m: Finito = Field(default=settings.laboratorio_radio_fusion_defecto_m, ge=0,
                                   le=settings.laboratorio_radio_max_m)
    k_nuevos: int = Field(default=settings.laboratorio_k_nuevos_defecto, ge=0, le=settings.laboratorio_k_nuevos_max)
    radio_cobertura_m: Finito = Field(default=settings.laboratorio_radio_cobertura_defecto_m,
                                      ge=settings.laboratorio_radio_cobertura_min_m,
                                      le=settings.laboratorio_radio_max_m)
    # COP por minuto-persona de viaje, solo para esta petición (la config del servidor no se usa aquí).
    costo_minuto_persona: Finito = Field(default=settings.laboratorio_costo_minuto_persona_defecto, ge=0,
                                         le=settings.laboratorio_costo_minuto_persona_max)
    barrido: BarridoIn | None = None


# --- salida ----------------------------------------------------------------------------------------------------

class ParaderoEscenario(BaseModel):
    parada_id: int
    nombre: str
    lat: float
    lon: float
    personas: int


class FincaEscenario(BaseModel):
    cod_nivel2: int
    lat: float
    lon: float


class EscenarioOut(BaseModel):
    paraderos: list[ParaderoEscenario]
    fincas: list[FincaEscenario]


class RutaLab(BaseModel):
    ruta: int
    finca: int
    fincas: list[int]
    paraderos: list[int]
    personas: int
    personas_por_finca: str
    tipo_bus: str
    capacidad: int
    buses: int
    costo_total: float
    minutos_max: float
    minutos_persona: float  # suma de minutos de viaje de cada persona hasta su finca
    costo_minutos: float  # costo_minuto_persona × minutos_persona (COP)
    km: float


class SinServicioLab(BaseModel):
    finca: int
    parada_id: int
    personas: int


class SolucionOut(BaseModel):
    costo_total: float  # solo buses
    costo_minutos_total: float  # suma de rutas[].costo_minutos
    costo_total_con_minutos: float  # costo_total + costo_minutos_total
    buses: int
    personas_servidas: int
    personas_sin_servicio: int
    rutas: list[RutaLab]
    sin_servicio: list[SinServicioLab]


class CostoBusOut(BaseModel):
    personas: int
    tipo_bus: str
    buses: int
    costo: float


class CostoPersonaOut(BaseModel):
    personas: int
    costo_por_persona: float


class TiempoDistanciaOut(BaseModel):
    km: float
    minutos: float


class CurvasOut(BaseModel):
    costo_bus_por_personas: list[CostoBusOut]
    costo_por_persona: list[CostoPersonaOut]
    tiempo_vs_distancia: list[TiempoDistanciaOut]


class FilaBarridoOut(BaseModel):
    valor: float
    costo_total: float
    buses: int
    personas_sin_servicio: int
    rutas: int


class SaltoOut(BaseModel):
    desde: float
    hasta: float
    costo_desde: float
    costo_hasta: float
    subida: float


class BarridoOut(BaseModel):
    parametro: PARAMETROS_BARRIDO
    filas: list[FilaBarridoOut]
    tendencia: Literal["baja", "sube", "mixta", "constante"]
    saltos: list[SaltoOut]


class FincaAgrupada(BaseModel):
    cod_nivel2: int
    lat: float
    lon: float
    cluster: int


class AgrupamientoOut(BaseModel):
    radio_km: float
    max_fincas: int
    clusters: list[list[int]]
    fincas: list[FincaAgrupada]
    costo_sin_clusters: float
    costo_con_clusters: float
    ahorro: float


class ParaderoAbsorbido(BaseModel):
    finca: int
    parada_id: int
    ancla: int
    personas: int
    metros: float


class FusionOut(BaseModel):
    paraderos_antes: int
    paraderos_despues: int
    personas_que_caminan: int
    caminata_media_m: float
    caminata_max_m: float
    absorbidos: list[ParaderoAbsorbido]
    costo_antes: float | None
    costo_despues: float | None


class PropuestaParadero(BaseModel):
    lat: float
    lon: float
    personas_nuevas: int
    cubierto_pct_acum: float


class NuevosOut(BaseModel):
    propuestas: list[PropuestaParadero]
    cubierto_pct: float
    personas: int


class LaboratorioOut(BaseModel):
    escenario: EscenarioOut
    solucion: SolucionOut
    curvas: CurvasOut
    barrido: BarridoOut | None
    agrupamiento: AgrupamientoOut
    fusion_paraderos: FusionOut
    nuevos_paraderos: NuevosOut
    avisos: list[str]
