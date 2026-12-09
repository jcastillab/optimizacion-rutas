"""Adapta la base de datos al simulador y guarda la corrida.

``calcular`` solo lee (puede correr en una sesión de lectura, sin retener el candado de escritura
durante el cálculo) y ``guardar`` escribe la corrida con sus snapshots.
"""

from __future__ import annotations

import json

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errores import NoEncontrado, Validacion
from app.db.modelos import (
    Corrida,
    Escenario,
    Finca,
    Jornada,
    Paradero,
    Parametro,
    Persona,
    TipoBus,
)
from app.repository import corridas as repo
from app.services import escenarios as esc
from app.services.clusters import agrupar_fincas as agrupar
from app.services.distancia import metrica
from app.services.flota import uso_flota
from app.services.jornadas import horas_extra, simular_por_jornada

ADVERTENCIAS_FIJAS = [
    ("Comparación orientativa: la red actual se calcula como la suma de las tarifas REGULAR suponiendo un bus "
     "por fila de tarifa; no está confirmado con el proveedor."),
]
AVISO_RECTA = "Distancias en línea recta (haversine); el recorrido real por carretera es mayor."
AVISO_CARRETERA = ("Distancias y tiempos por carretera (OpenStreetMap, perfil de bus, sin tráfico): son "
                   "estimaciones del mapa, no tiempos medidos de los buses.")


def _inactivos(db: Session) -> dict[str, int]:
    return {nombre: db.scalar(select(func.count()).select_from(m).where(m.activo.is_(False)))
            for nombre, m in (("personas", Persona), ("fincas", Finca), ("tipos de bus", TipoBus),
                              ("paraderos", Paradero))}


def _advertencias_del_import(p: dict[str, str]) -> list[str]:
    avisos = []
    if "maestro_personas_total" in p:
        total, sim = int(p["maestro_personas_total"]), int(p["maestro_personas_simuladas"])
        pct = f"{sim / total * 100:.1f}".replace(".", ",") if total else "0,0"
        avisos.append(f"Solo {sim} de {total} personas del maestro se simularon ({pct} %): las demás no cruzan con "
                      "ningún paradero con coordenadas.")
    if int(p.get("duplicados_paraderos_distintos", 0)) > 0:
        avisos.append(f"{p['duplicados_paraderos_distintos']} personas tienen identificación repetida con "
                      f"paraderos distintos; se usó la regla {p.get('regla_duplicados', settings.regla_duplicados)}.")
    return avisos


def _personas_por_finca(r) -> list[tuple[str, str]]:
    """(finca, personas) en el orden de descarga de la ruta."""
    por = dict(par.split(":") for par in r.personas_por_finca.split())
    return [(f, por[f]) for f in r.finca_ids.split()]


def _indicadores_jornada(filas: list[dict], empleados: pd.DataFrame, horarios: dict) -> dict:
    """Costo de ida y de regreso y horas extra (lo que pasa de ``jornada_horas_normales``), sin inventar recargo.

    ``costo_regreso_hora_extra``: regresos de las horas de salida en que alguna jornada tiene horas extra.
    """
    extra = {j: horas_extra(e, s, settings.jornada_horas_normales) for j, (e, s) in horarios.items()}
    de_personas = [extra[int(j)] for j in empleados["jornada_id"].dropna() if int(j) in extra]
    salidas_extra = {horarios[j][1] for j, h in extra.items() if h > 0}
    return {
        "costo_ida": sum(f["costo_total"] for f in filas if f["sentido"] == "ida"),
        "costo_regreso": sum(f["costo_total"] for f in filas if f["sentido"] == "regreso"),
        "personas_hora_extra": sum(h > 0 for h in de_personas),
        "horas_extra_personas": round(sum(de_personas), 2),
        "costo_regreso_hora_extra": sum(f["costo_total"] for f in filas
                                        if f["sentido"] == "regreso" and f["hora"] in salidas_extra),
        "personas_sin_jornada": int(empleados["jornada_id"].isna().sum()),
    }


def calcular(db: Session, velocidad_kmh: float | None, tiempo_max_min: float | None,
             escenario_id: int | None = None, agrupar_fincas: bool = False, *, sentido: str = "ida",
             jornadas: bool = False) -> dict:
    velocidad = velocidad_kmh or settings.velocidad_bus_kmh
    tiempo = tiempo_max_min or settings.tiempo_max_viaje_min

    escenario = None
    if escenario_id is not None:
        escenario = db.get(Escenario, escenario_id)
        if escenario is None:
            raise NoEncontrado(f"El escenario {escenario_id} no existe.")

    buses = db.scalars(select(TipoBus).where(TipoBus.activo.is_(True))).all()
    if not buses:
        raise Validacion("No hay tipos de bus activos: crea o activa al menos uno.")
    fincas = {f.id: f for f in db.scalars(select(Finca).where(Finca.activo.is_(True)))}
    paraderos = {p.id: p for p in db.scalars(select(Paradero).where(Paradero.activo.is_(True)))}
    personas = [p for p in db.scalars(select(Persona).where(Persona.activo.is_(True)))
                if p.finca_id in fincas]
    if not personas:
        raise Validacion("No hay personas activas con finca activa para simular.")
    con_paradero = [p for p in personas if p.paradero_id in paraderos]
    if not con_paradero:
        raise Validacion("Ninguna persona activa tiene un paradero activo asignado.")

    empleados = pd.DataFrame({"identificacion": [p.identificacion for p in con_paradero],
                              "parada_id": [p.paradero_id for p in con_paradero],
                              "cod_nivel2": [p.finca_id for p in con_paradero],
                              "jornada_id": [p.jornada_id for p in con_paradero]})
    sinteticas = 0
    if escenario is not None:  # 2.3: demanda escalada (determinista por semilla)
        empleados, sinteticas = esc.escalar_empleados(empleados, escenario.factor_global,
                                                      escenario.factor_por_finca, escenario.semilla)
        if empleados.empty:
            raise Validacion("El escenario deja la simulación sin personas: sube el factor.")
    paradas = pd.DataFrame([{"parada_id": p.id, "nombre": p.nombre, "lat": p.lat, "lon": p.lon}
                            for p in paraderos.values()])
    tarifas = pd.DataFrame({"tipo_tarifa": "REGULAR", "tipo_vehiculo": [b.tipo for b in buses],
                            "capacidad": [b.capacidad for b in buses], "tarifa": [b.costo for b in buses]})
    destinos = {i: (fincas[i].lat, fincas[i].lon) for i in sorted(set(empleados["cod_nivel2"]))}

    medida = metrica(velocidad)
    clusters = None
    if agrupar_fincas:  # 2.2: solo las fincas con demanda; las de un mismo cluster pueden compartir ruta
        clusters = agrupar(destinos, settings.cluster_radio_km, settings.cluster_max_fincas)
    horarios = {j.id: (j.hora_entrada, j.hora_salida) for j in db.scalars(select(Jornada))}
    por_jornada = jornadas or sentido != "ida"  # 2.4: la ida de siempre no mira jornadas
    flota = {b.tipo: b.disponibles for b in buses if b.disponibles is not None}
    rutas, sin = simular_por_jornada(empleados, paradas, tarifas, velocidad, tiempo, destinos, horarios, sentido,
                                     jornadas, clusters, flota=flota)

    def snap(i: int) -> dict:
        return {"id": i, "nombre": paraderos[i].nombre, "lat": paraderos[i].lat, "lon": paraderos[i].lon}

    def geometria(r) -> list[list[float]] | None:
        if medida.modo != "carretera":
            return None
        puntos = [(paraderos[int(x)].lat, paraderos[int(x)].lon) for x in r.parada_ids.split()]
        fin = [destinos[int(f)] for f in r.finca_ids.split()]
        puntos = [*fin, *puntos] if r.sentido == "regreso" else [*puntos, *fin]  # el regreso sale de la finca
        return [[lat, lon] for lat, lon in medida.geometria(puntos)]

    filas = [{"ruta_simulada": int(r.ruta_simulada), "finca_id": int(r.finca),
              "finca_nombre": fincas[int(r.finca)].nombre,
              "paraderos": [snap(int(x)) for x in r.parada_ids.split()], "geometria": geometria(r),
              "personas": int(r.personas), "sentido": r.sentido, "hora": None if pd.isna(r.hora) else r.hora,
              "fincas": [{"id": int(f), "nombre": fincas[int(f)].nombre, "personas": int(n)}
                         for f, n in _personas_por_finca(r)],
              "km": float(r.km), "minutos_max": float(r.minutos_max), "tipo_bus": r.tipo_bus,
              "capacidad": int(r.capacidad), "buses": int(r.buses), "costo_total": float(r.costo_total)}
             for r in rutas.itertuples()]
    filas_sin = [{"finca_id": int(s.finca), "finca_nombre": fincas[int(s.finca)].nombre,
                  "paradero_id": int(s.parada_id), "paradero_nombre": paraderos[int(s.parada_id)].nombre,
                  "lat": paraderos[int(s.parada_id)].lat, "lon": paraderos[int(s.parada_id)].lon,
                  "personas": int(s.personas)} for s in sin.itertuples()]

    costo = sum(f["costo_total"] for f in filas)
    parametros = {p.clave: p.valor for p in db.scalars(select(Parametro))}
    red = float(parametros["costo_red_actual"]) if "costo_red_actual" in parametros else None
    advertencias = [*ADVERTENCIAS_FIJAS, medida.aviso or (AVISO_CARRETERA if medida.modo == "carretera" else AVISO_RECTA),
                    *_advertencias_del_import(parametros)]
    if por_jornada:
        sin_jornada = int(empleados["jornada_id"].isna().sum())
        advertencias.append("La ida se agrupa por hora de entrada y el regreso por hora de salida; la jornada de cada "
                            "persona es la más frecuente de la hoja de asistencia. "
                            + (f"{sin_jornada} personas no tienen jornada y forman su propio grupo. " if sin_jornada else "")
                            + "El regreso es la ida invertida: cambia quién comparte bus, no el trazado.")
    if agrupar_fincas:
        advertencias.append("Rutas con varias fincas: todas las personas suben primero y cada una baja en su "
                            "finca; el tiempo máximo cuenta por persona, de su paradero a su finca.")
    if escenario is not None:
        advertencias.append(f"Escenario {escenario.nombre!r}: personal x{escenario.factor_global:g} "
                            f"(por finca: {len(escenario.factor_por_finca)} con factor propio).")
        if sinteticas:
            advertencias.append(f"El escenario agregó {sinteticas} personas sintéticas (demanda hipotética en los "
                                "paraderos existentes, no personas reales).")
        if red is not None:  # la red actual también se escala (C8); sin detalle no hay con qué compararla
            if "red_actual_filas" in parametros:
                red = esc.costo_red_escalada(
                    json.loads(parametros["red_actual_filas"]),
                    lambda finca: (escenario.factor_global if finca is None else
                                   esc.factor_de(finca, escenario.factor_global, escenario.factor_por_finca)))
            else:
                red = None
                advertencias.append("El escenario necesita el detalle de la red actual para escalarla: "
                                    "vuelve a importar los datos locales.")
    inactivos = _inactivos(db)
    diferencia = None
    if not filas:
        advertencias.append("No se calcula la diferencia con la red actual: no hay rutas simuladas.")
    elif len(con_paradero) > int(parametros.get("red_actual_personas", len(con_paradero))):
        advertencias.append(f"No se calcula la diferencia con la red actual: sus tarifas solo cubren "
                            f"{parametros['red_actual_personas']} de las {len(con_paradero)} personas simuladas "
                            "(las demás van en rutas del maestro sin tarifa en el catálogo).")
    elif sentido == "ambos":
        advertencias.append("No se calcula la diferencia con la red actual: la corrida suma ida y regreso y la red "
                            "actual es de un solo sentido.")
    elif not red:
        advertencias.append("No se calcula la diferencia con la red actual: no hay costo de la red actual "
                            "(importa los datos locales).")
    elif any(inactivos.values()):
        detalle = ", ".join(f"{n} {k}" for k, n in inactivos.items() if n)
        advertencias.append("No se calcula la diferencia con la red actual: hay registros inactivos "
                            f"({detalle}), así que el conjunto simulado no es comparable con el importado.")
    else:
        diferencia = round((costo - red) / red * 100, 1)
    primero = "regreso" if sentido == "regreso" else "ida"
    personas_ok = sum(f["personas"] for f in filas if f["sentido"] == primero)  # cada persona una vez
    viajes = sum(f["personas"] for f in filas)  # una persona que va y vuelve hace dos viajes
    asientos = sum(f["buses"] * f["capacidad"] for f in filas)
    sin_servicio_n = sum(s["personas"] for s in filas_sin)
    candidatas = personas_ok + sin_servicio_n + (len(personas) - len(con_paradero))
    indicadores = {
        "ocupacion_pct": round(viajes / asientos * 100, 1) if asientos else None,
        "costo_por_persona": round(costo / personas_ok) if personas_ok else None,
        "km_total": round(sum(f["km"] * f["buses"] for f in filas), 1),
        "minutos_prom": round(sum(f["minutos_max"] * f["personas"] for f in filas) / viajes, 1) if viajes else None,
        "minutos_max": max((f["minutos_max"] for f in filas), default=None),
        "cobertura_pct": round(personas_ok / candidatas * 100, 1) if candidatas else None,
    }
    resumen = {
        **indicadores,
        "rutas": len(filas), "buses": sum(f["buses"] for f in filas),
        "personas": personas_ok, "costo_total": costo,
        "costo_red_actual": red, "diferencia_pct": diferencia,
        "personas_sin_servicio": sum(s["personas"] for s in filas_sin),
        "personas_sin_paradero": len(personas) - len(con_paradero),
        "advertencias": advertencias,
        **({"personas_sinteticas": sinteticas} if escenario is not None else {}),
    }
    resumen["flota"] = uso_flota(filas, flota)
    faltan = [u for u in resumen["flota"] if u["excedidos"]]
    if faltan:
        resumen["advertencias"].append(
            "La flota disponible no alcanza: faltan " + ", ".join(f"{u['excedidos']} bus(es) de {u['tipo']}" for u in faltan)
            + " (la corrida los usa igual, con el menor excedente posible).")
    if por_jornada:
        resumen.update(_indicadores_jornada(filas, empleados, horarios))
    parametros_corrida = {"velocidad_kmh": velocidad, "tiempo_max_min": tiempo, "modo_distancia": medida.modo,
                         "tiempo_parada_min": settings.tiempo_parada_min}
    if medida.modo == "carretera":
        parametros_corrida["factor_tiempo"] = settings.carretera_factor_tiempo
    if sentido != "ida":
        parametros_corrida["sentido"] = sentido
    if jornadas:
        parametros_corrida["jornadas"] = True
    if agrupar_fincas:
        parametros_corrida["agrupar_fincas"] = True
        parametros_corrida["clusters"] = [c for c in clusters if len(c) > 1]
        resumen["rutas_multifinca"] = sum(len(f["fincas"]) > 1 for f in filas)
    if escenario is not None:
        parametros_corrida["escenario"] = {
            "id": escenario.id, "nombre": escenario.nombre, "factor_global": escenario.factor_global,
            "factor_por_finca": dict(escenario.factor_por_finca), "semilla": escenario.semilla}
    return {"parametros": parametros_corrida, "escenario_id": escenario_id,
            "resumen": resumen,
            "rutas": filas, "sin_servicio": filas_sin}


def guardar(db: Session, usuario_id: int, calculo: dict) -> Corrida:
    return repo.guardar(db, usuario_id, calculo["parametros"], calculo["resumen"], calculo["rutas"],
                        calculo["sin_servicio"], calculo.get("escenario_id"))
