"""Laboratorio de simulación: escenarios SINTÉTICOS y experimentos sobre el modelo real (puro, sin base de datos).

Todo sale de una semilla (``random.Random``): ningún dato de la base ni de ``datos/``. Las funciones reusan el
código del núcleo (``simular``, ``elegir_bus``, ``catalogo_buses``, ``agrupar_fincas``, ``haversine_km``, ``Metrica``);
no reimplementan matemática. Las distancias son en línea recta: todo lo que simula lo hace dentro de
``forzar_recta()``, así que no consulta el mapa vial aunque la app mida por carretera. El costo por minuto-persona
es el de la petición (``costo_minuto_forzado``): el laboratorio no lee ``settings.costo_minuto_persona``.

Solo lectura: no escribe en la base, no crea corridas ni eventos de auditoría.

Experimental: ``fusionar_paraderos`` y ``proponer_paraderos`` no se aplican a la base.
"""

from __future__ import annotations

import math
import random
import time
from collections import Counter

import pandas as pd

from app.core.config import settings
from app.services.clusters import agrupar_fincas
from app.services.distancia import RADIO_TIERRA_KM, Metrica, forzar_recta, haversine_km
from app.services.simulador_rutas import Bus, catalogo_buses, costo_minuto_forzado, elegir_bus, simular

AVISO_SINTETICO = "Escenario sintético generado con semilla; no representa datos reales"
AVISO_RECTA = "Distancias en línea recta: el laboratorio no usa el mapa vial"
AVISO_COSTOS = "Buses y tarifas de ejemplo (laboratorio_buses), no tarifas reales"
AVISO_EXPERIMENTAL = "Fusión de paraderos y propuesta de paraderos son experimentales y no se aplican a la base"

# Parámetros que el barrido puede variar. ``costo_minuto_persona`` no es uno de ellos: es un valor fijo de la
# petición (``params["costo_minuto_persona"]``, 0 por defecto) que se aplica a todas las simulaciones.
PARAMETROS_BARRIDO = ("velocidad_kmh", "tiempo_max_min", "radio_cluster_km")

KM_POR_GRADO = math.radians(1) * RADIO_TIERRA_KM


class TiempoExcedido(RuntimeError):
    """El cómputo de una petición supera ``laboratorio_tiempo_max_s``."""


# --- utilidades ------------------------------------------------------------------------------------------

def _verificar_tiempo(inicio: float) -> None:
    if time.monotonic() - inicio > settings.laboratorio_tiempo_max_s:
        raise TiempoExcedido(
            f"el laboratorio superó {settings.laboratorio_tiempo_max_s:g} s de cómputo; reduzca el tamaño del escenario"
        )


def _validar_tamanos(n_fincas: int, n_paraderos: int, n_personas: int) -> None:
    limites = (
        ("n_fincas", n_fincas, settings.laboratorio_max_fincas),
        ("n_paraderos", n_paraderos, settings.laboratorio_max_paraderos),
        ("n_personas", n_personas, settings.laboratorio_max_personas),
    )
    for nombre, valor, maximo in limites:
        if not 1 <= valor <= maximo:
            raise ValueError(f"{nombre} debe estar entre 1 y {maximo}")


def _validar_barrido(parametro: str, valores: list) -> None:
    if parametro not in PARAMETROS_BARRIDO:
        raise ValueError(f"parámetro de barrido no permitido: {parametro!r} (use {', '.join(PARAMETROS_BARRIDO)})")
    if not 1 <= len(valores) <= settings.laboratorio_max_valores_barrido:
        raise ValueError(f"el barrido admite de 1 a {settings.laboratorio_max_valores_barrido} valores")


def _costo_minuto(params: dict) -> float:
    """COP por minuto-persona de la petición (0 por defecto). Es el único valor que usa el laboratorio: no lee la
    config del servidor."""
    return float(params.get("costo_minuto_persona", settings.laboratorio_costo_minuto_persona_defecto))


def _metros(a: tuple[float, float], b: tuple[float, float]) -> float:
    return haversine_km(a, b) * 1000


def _punto_en_zona(rng: random.Random, centro: tuple[float, float], radio_km: float) -> tuple[float, float]:
    """Punto uniforme en el disco de radio ``radio_km`` alrededor de ``centro`` (solo para generar datos)."""
    r = radio_km * math.sqrt(rng.random())
    theta = 2 * math.pi * rng.random()
    lat = centro[0] + r * math.cos(theta) / KM_POR_GRADO
    lon = centro[1] + r * math.sin(theta) / (KM_POR_GRADO * math.cos(math.radians(centro[0])))
    return round(lat, 6), round(lon, 6)


def _tarifas_sinteticas() -> pd.DataFrame:
    """Tarifas con la forma de la tabla real, una fila por tipo de bus (``catalogo_buses`` las usa igual)."""
    return pd.DataFrame([
        {"tipo_vehiculo": str(b["tipo"]), "capacidad": int(b["capacidad"]), "tarifa": float(b["costo"]),
         "tipo_tarifa": "REGULAR"}
        for b in settings.laboratorio_buses
    ])


def _suma(df: pd.DataFrame, columna: str) -> float:
    return float(df[columna].sum()) if len(df) else 0.0


def _clusters(destinos: dict[int, tuple[float, float]], radio_km: float, max_fincas: int) -> list[list[int]]:
    return agrupar_fincas(destinos, radio_km, max_fincas)


# --- escenario sintético -----------------------------------------------------------------------------------

def escenario_sintetico(semilla: int, n_fincas: int, n_paraderos: int, n_personas: int):
    """``(empleados, paradas, tarifas, destinos)`` generados con ``random.Random(semilla)``.

    ``empleados``: ``cod_nivel2, parada_id, residencia_lat, residencia_lon``, una fila por persona. La persona
    vive en un punto de la zona y sube en el paradero existente más cercano a su residencia.
    ``destinos``: ``{cod_nivel2: (lat, lon)}`` de las fincas.
    """
    _validar_tamanos(n_fincas, n_paraderos, n_personas)
    rng = random.Random(semilla)
    centro, radio = settings.laboratorio_zona_centro, settings.laboratorio_zona_radio_km

    destinos = {cod: _punto_en_zona(rng, centro, radio) for cod in range(1, n_fincas + 1)}
    puntos = {pid: _punto_en_zona(rng, centro, radio) for pid in range(1, n_paraderos + 1)}
    paradas = pd.DataFrame({
        "parada_id": list(puntos),
        "nombre": [f"Paradero {pid}" for pid in puntos],
        "lat": [c[0] for c in puntos.values()],
        "lon": [c[1] for c in puntos.values()],
    })

    residencias = [_punto_en_zona(rng, centro, radio) for _ in range(n_personas)]
    fincas = [rng.randint(1, n_fincas) for _ in range(n_personas)]
    paradero = [min(puntos, key=lambda pid: (_metros(res, puntos[pid]), pid)) for res in residencias]
    empleados = pd.DataFrame({
        "cod_nivel2": fincas,
        "parada_id": paradero,
        "residencia_lat": [r[0] for r in residencias],
        "residencia_lon": [r[1] for r in residencias],
    })
    return empleados, paradas, _tarifas_sinteticas(), destinos


# --- simulación en línea recta -------------------------------------------------------------------------------

def _correr(empleados, paradas, tarifas, destinos, velocidad_kmh, tiempo_max_min, clusters, inicio) -> dict:
    """Corre ``simular`` en línea recta y resume el resultado. ``inicio`` es el reloj de la petición."""
    _verificar_tiempo(inicio)
    with forzar_recta():
        rutas, sin = simular(empleados, paradas, tarifas, velocidad_kmh, tiempo_max_min, destinos,
                             clusters=clusters)
    _verificar_tiempo(inicio)
    return {
        "rutas": rutas,
        "sin": sin,
        "costo": _suma(rutas, "costo_total"),
        "buses": int(_suma(rutas, "buses")),
        "sin_personas": int(sin["personas"].sum()) if len(sin) else 0,
    }


def _solucion(res: dict, costo_minuto: float) -> dict:
    """``costo_total`` suma solo buses. El término de minutos-persona va aparte: ``costo_minutos`` por ruta
    (``costo_minuto`` × ``minutos_persona``) y ``costo_minutos_total``; ``costo_total_con_minutos`` los suma."""
    rutas = [
        {
            "ruta": int(r["ruta_simulada"]),
            "finca": int(r["finca"]),
            "fincas": [int(f) for f in str(r["finca_ids"]).split()],
            "paraderos": [int(p) for p in str(r["parada_ids"]).split()],
            "personas": int(r["personas"]),
            "personas_por_finca": str(r["personas_por_finca"]),
            "tipo_bus": str(r["tipo_bus"]),
            "capacidad": int(r["capacidad"]),
            "buses": int(r["buses"]),
            "costo_total": float(r["costo_total"]),
            "minutos_max": float(r["minutos_max"]),
            "minutos_persona": float(r["minutos_persona"]),
            "costo_minutos": costo_minuto * float(r["minutos_persona"]),
            "km": float(r["km"]),
        }
        for r in res["rutas"].to_dict("records")
    ]
    sin = [
        {"finca": int(s["finca"]), "parada_id": int(s["parada_id"]), "personas": int(s["personas"])}
        for s in res["sin"].to_dict("records")
    ]
    costo_minutos_total = sum(r["costo_minutos"] for r in rutas)
    return {
        "costo_total": res["costo"],
        "costo_minutos_total": costo_minutos_total,
        "costo_total_con_minutos": res["costo"] + costo_minutos_total,
        "buses": res["buses"],
        "personas_servidas": sum(r["personas"] for r in rutas),
        "personas_sin_servicio": sum(s["personas"] for s in sin),
        "rutas": rutas,
        "sin_servicio": sin,
    }


# --- curvas --------------------------------------------------------------------------------------------------

def _curvas(buses: list[Bus], n_personas: int, velocidad_kmh: float) -> dict:
    """Costo de bus escalonado, costo por persona y minutos de viaje frente a distancia (línea recta)."""
    n_max = max(n_personas, 2 * max(b.capacidad for b in buses))
    costo_bus = []
    for n in range(1, n_max + 1):
        bus, cantidad, costo = elegir_bus(n, buses)
        costo_bus.append({"personas": n, "tipo_bus": bus.tipo, "buses": cantidad, "costo": costo})
    costo_persona = [{"personas": f["personas"], "costo_por_persona": f["costo"] / f["personas"]}
                     for f in costo_bus]

    m = Metrica(velocidad_kmh)  # mismo tiempo de parada y velocidad que el simulador, sin mapa vial
    pasos = round(settings.laboratorio_curva_km_max / settings.laboratorio_curva_paso_km)
    tiempo = []
    for k in range(pasos + 1):
        km = round(k * settings.laboratorio_curva_paso_km, 6)
        # Mismo criterio que Metrica.min: sin parada si no hay desplazamiento.
        minutos = km / m.velocidad_kmh * 60 + (m.parada_min if km > 0 else 0.0)
        tiempo.append({"km": km, "minutos": minutos})
    return {"costo_bus_por_personas": costo_bus, "costo_por_persona": costo_persona,
            "tiempo_vs_distancia": tiempo}


# --- barrido ---------------------------------------------------------------------------------------------------

def _tendencia(pares: list[tuple[float, float]], tolerancia: float) -> tuple[str, list[dict]]:
    """Tendencia del costo al subir el valor, y los saltos donde sube.

    ``pares`` son ``(valor, costo)`` en cualquier orden. Se ordenan por valor ascendente y se comparan los pares
    consecutivos con valores distintos (los empates no cuentan). Un cambio de costo de a lo sumo ``tolerancia``
    no cuenta como subida ni bajada. Devuelve ``("baja" | "sube" | "mixta" | "constante", saltos)``, donde cada
    salto es un par con subida: ``desde``, ``hasta``, ``costo_desde``, ``costo_hasta``, ``subida``.
    Sin ningún par comparable (un solo valor), la tendencia es ``"constante"``.
    """
    ordenados = sorted(pares, key=lambda p: p[0])
    subidas = bajadas = 0
    saltos = []
    for (v1, c1), (v2, c2) in zip(ordenados, ordenados[1:]):
        if v2 == v1:
            continue
        cambio = c2 - c1
        if cambio > tolerancia:
            subidas += 1
            saltos.append({"desde": v1, "hasta": v2, "costo_desde": c1, "costo_hasta": c2, "subida": cambio})
        elif cambio < -tolerancia:
            bajadas += 1
    if subidas and bajadas:
        tendencia = "mixta"
    elif subidas:
        tendencia = "sube"
    elif bajadas:
        tendencia = "baja"
    else:
        tendencia = "constante"
    return tendencia, saltos


def _barrer(params: dict, parametro: str, valores: list, inicio: float, escenario) -> dict:
    empleados, paradas, tarifas, destinos = escenario
    filas = []
    for valor in valores:
        p = {**params, parametro: float(valor)}
        if parametro == "radio_cluster_km":
            clusters = _clusters(destinos, float(valor), p["max_fincas"])
        else:
            clusters = _clusters(destinos, p["radio_cluster_km"], p["max_fincas"]) if p["agrupar"] else None
        res = _correr(empleados, paradas, tarifas, destinos, p["velocidad_kmh"], p["tiempo_max_min"], clusters,
                      inicio)
        filas.append({
            "valor": float(valor),
            "costo_total": res["costo"],
            "buses": res["buses"],
            "personas_sin_servicio": res["sin_personas"],
            "rutas": len(res["rutas"]),
        })
    # ``filas`` sale en el orden pedido; la tendencia y los saltos usan el orden ascendente del valor.
    tendencia, saltos = _tendencia([(f["valor"], f["costo_total"]) for f in filas],
                                   settings.laboratorio_tolerancia_costo_cop)
    return {"parametro": parametro, "filas": filas, "tendencia": tendencia, "saltos": saltos}


def barrer(params: dict, parametro: str, valores: list) -> dict:
    """Costo, buses, personas sin servicio y rutas por cada valor de ``parametro``.

    Solo ``PARAMETROS_BARRIDO``; cualquier otro lanza ``ValueError``.
    """
    _validar_barrido(parametro, valores)
    inicio = time.monotonic()
    escenario = escenario_sintetico(params["semilla"], params["n_fincas"], params["n_paraderos"],
                                    params["n_personas"])
    with costo_minuto_forzado(_costo_minuto(params)):
        return _barrer(params, parametro, valores, inicio, escenario)


# --- agrupamiento --------------------------------------------------------------------------------------------

def _agrupamiento(destinos, clusters, sin_cl: dict, con_cl: dict, radio_km: float, max_fincas: int) -> dict:
    return {
        "radio_km": radio_km,
        "max_fincas": max_fincas,
        "clusters": clusters,
        "fincas": [
            {"cod_nivel2": cod, "lat": destinos[cod][0], "lon": destinos[cod][1],
             "cluster": next(i for i, g in enumerate(clusters) if cod in g)}
            for cod in destinos
        ],
        "costo_sin_clusters": sin_cl["costo"],
        "costo_con_clusters": con_cl["costo"],
        "ahorro": sin_cl["costo"] - con_cl["costo"],
    }


# --- fusión de paraderos (experimental) ----------------------------------------------------------------------

def fusionar_paraderos(empleados: pd.DataFrame, paradas: pd.DataFrame, radio_m: float, *, tarifas=None,
                       destinos=None, velocidad_kmh: float | None = None, tiempo_max_min: float | None = None,
                       costo_minuto_persona: float = settings.laboratorio_costo_minuto_persona_defecto) -> dict:
    """Absorbe paraderos con demanda en el más demandado de su misma finca, si está dentro de ``radio_m``.

    Greedy: por finca, paraderos por personas desc (id para desempatar); cada uno se absorbe en el primer ancla
    dentro del radio o pasa a ser ancla. Un ancla nunca se absorbe. Con ``tarifas``, ``destinos`` y la velocidad
    y tiempo, también re-simula el costo antes y después con la demanda fusionada (si no, ``costo_*`` es None).

    La caminata no suma costo: la re-simulación solo cambia el ``parada_id`` de cada persona. ``costo_despues``
    puede bajar o subir respecto de ``costo_antes`` por la heurística del simulador, no por la caminata.
    """
    emp = empleados.dropna(subset=["parada_id"]).copy()
    coords = {int(r.parada_id): (float(r.lat), float(r.lon)) for r in paradas.itertuples()}
    ancla: dict[tuple[int, int], int] = {}
    for cod in sorted(int(c) for c in emp["cod_nivel2"].unique()):
        cuenta = emp[emp["cod_nivel2"] == cod].groupby("parada_id").size()
        anclas: list[int] = []
        for p in sorted((int(x) for x in cuenta.index), key=lambda x: (-int(cuenta[x]), x)):
            cerca = next((a for a in anclas if _metros(coords[p], coords[a]) <= radio_m), None)
            if cerca is None:
                anclas.append(p)
                cerca = p
            ancla[(cod, p)] = cerca

    cod_f = emp["cod_nivel2"].astype(int).tolist()
    orig = emp["parada_id"].astype(int).tolist()
    nuevo = [ancla[(c, p)] for c, p in zip(cod_f, orig)]
    caminan = [(c, p, a) for c, p, a in zip(cod_f, orig, nuevo) if a != p]
    metros = [_metros(coords[p], coords[a]) for _, p, a in caminan]
    personas_por_salto = Counter(caminan)

    out = {
        "paraderos_antes": len(set(orig)),
        "paraderos_despues": len(set(nuevo)),
        "personas_que_caminan": len(caminan),
        "caminata_media_m": sum(metros) / len(metros) if metros else 0.0,
        "caminata_max_m": max(metros) if metros else 0.0,
        "absorbidos": [
            {"finca": c, "parada_id": p, "ancla": a, "personas": n, "metros": _metros(coords[p], coords[a])}
            for (c, p, a), n in sorted(personas_por_salto.items())
        ],
        "costo_antes": None,
        "costo_despues": None,
    }
    if tarifas is not None:
        inicio = time.monotonic()
        emp_nuevo = emp.assign(parada_id=nuevo)
        with costo_minuto_forzado(costo_minuto_persona):
            out["costo_antes"] = _correr(emp, paradas, tarifas, destinos, velocidad_kmh, tiempo_max_min, None,
                                         inicio)["costo"]
            out["costo_despues"] = _correr(emp_nuevo, paradas, tarifas, destinos, velocidad_kmh, tiempo_max_min,
                                           None, inicio)["costo"]
    return out


# --- propuesta de paraderos nuevos (experimental) ------------------------------------------------------------

def proponer_paraderos(empleados: pd.DataFrame, k: int, radio_m: float) -> dict:
    """Greedy de cobertura por residencia: ``k`` puntos nuevos, cada uno en la residencia de una persona aún no
    cubierta. Cubre a quien vive a ``<= radio_m`` del punto.

    Limitaciones: solo elige entre residencias (no optimiza una ubicación continua). La cota clásica del greedy
    de cobertura máxima, ``(1 - 1/e)`` del óptimo, NO está garantizada aquí: las candidatas se restringen a las
    residencias de personas no cubiertas, y el óptimo puede usar una residencia ya cubierta. Para ``k = 1`` el
    greedy sí es exacto sobre las residencias.
    """
    puntos = [(float(a), float(b)) for a, b in zip(empleados["residencia_lat"], empleados["residencia_lon"])]
    n = len(puntos)
    cubre = {c: frozenset(i for i, p in enumerate(puntos) if _metros(c, p) <= radio_m) for c in set(puntos)}
    cubiertas: set[int] = set()
    propuestas = []
    for _ in range(k):
        pendientes = [i for i in range(n) if i not in cubiertas]
        if not pendientes:
            break
        candidatos = {puntos[i] for i in pendientes}
        mejor = max(candidatos, key=lambda c: (len(cubre[c] - cubiertas), -c[0], -c[1]))
        nuevas = cubre[mejor] - cubiertas
        cubiertas |= nuevas
        propuestas.append({
            "lat": mejor[0],
            "lon": mejor[1],
            "personas_nuevas": len(nuevas),
            "cubierto_pct_acum": 100 * len(cubiertas) / n,
        })
    pct = 100 * len(cubiertas) / n if n else 0.0
    return {"propuestas": propuestas, "cubierto_pct": pct, "personas": n}


# --- ejecución completa ----------------------------------------------------------------------------------------

def ejecutar_escenario(params: dict) -> dict:
    """Escenario sintético + simulación + curvas, agrupamiento, fusión, propuesta y barrido (opcional).

    ``params`` tiene la forma del cuerpo de ``POST /api/laboratorio/ejecutar``. ``solucion`` usa clusters solo si
    ``agrupar``; ``agrupamiento`` siempre muestra el costo con y sin clusters. Todas las simulaciones corren con
    ``params["costo_minuto_persona"]`` (0 por defecto) como override del contexto: no cambian ``settings``.
    """
    lam = _costo_minuto(params)
    with costo_minuto_forzado(lam):
        return _ejecutar(params, lam)


def _ejecutar(params: dict, lam: float) -> dict:
    inicio = time.monotonic()
    velocidad, tiempo = float(params["velocidad_kmh"]), float(params["tiempo_max_min"])
    empleados, paradas, tarifas, destinos = escenario_sintetico(
        params["semilla"], params["n_fincas"], params["n_paraderos"], params["n_personas"])
    buses = catalogo_buses(tarifas)

    clusters = _clusters(destinos, params["radio_cluster_km"], params["max_fincas"])
    sin_cl = _correr(empleados, paradas, tarifas, destinos, velocidad, tiempo, None, inicio)
    con_cl = _correr(empleados, paradas, tarifas, destinos, velocidad, tiempo, clusters, inicio)
    elegida = con_cl if params["agrupar"] else sin_cl

    barrido = None
    if params.get("barrido"):
        b = params["barrido"]
        _validar_barrido(b["parametro"], b["valores"])
        barrido = _barrer(params, b["parametro"], b["valores"], inicio,
                          (empleados, paradas, tarifas, destinos))

    por_parada = empleados.groupby("parada_id").size()
    return {
        "escenario": {
            "paraderos": [
                {"parada_id": int(r.parada_id), "nombre": str(r.nombre), "lat": float(r.lat), "lon": float(r.lon),
                 "personas": int(por_parada.get(r.parada_id, 0))}
                for r in paradas.itertuples()
            ],
            "fincas": [{"cod_nivel2": cod, "lat": lat, "lon": lon} for cod, (lat, lon) in destinos.items()],
        },
        "solucion": _solucion(elegida, lam),
        "curvas": _curvas(buses, params["n_personas"], velocidad),
        "barrido": barrido,
        "agrupamiento": _agrupamiento(destinos, clusters, sin_cl, con_cl, params["radio_cluster_km"],
                                      params["max_fincas"]),
        "fusion_paraderos": fusionar_paraderos(empleados, paradas, params["radio_fusion_m"], tarifas=tarifas,
                                               destinos=destinos, velocidad_kmh=velocidad, tiempo_max_min=tiempo,
                                               costo_minuto_persona=lam),
        "nuevos_paraderos": proponer_paraderos(empleados, params["k_nuevos"], params["radio_cobertura_m"]),
        "avisos": _avisos(),
    }


def _avisos() -> list[str]:
    return [AVISO_SINTETICO, AVISO_RECTA, AVISO_COSTOS, AVISO_EXPERIMENTAL]
