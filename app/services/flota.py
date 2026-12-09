"""Límite de flota: asigna un tipo y cantidad de buses a cada ruta sin pasar de los buses disponibles.

``disponibles`` va por nombre de tipo de bus; un tipo ausente no tiene límite. Sin límites cada ruta toma
la elección de siempre (``elegir_bus``). Con límites se resuelve un problema de asignación exacto
(HiGHS): cada ruta toma un tipo, con ``ceil(personas / capacidad)`` buses, al menor costo total sin pasar
de lo disponible. Si la flota no alcanza ni con la mejor combinación, la solución cuesta lo mínimo entre las
que se pasan en menos buses (el excedente se penaliza muy por encima de cualquier ahorro) y ``uso_flota``
dice cuántos faltan; así la corrida siempre termina y dice qué hace falta, en vez de fallar.

Cada grupo de ``simular`` (finca o cluster, hora y sentido) se resuelve aparte: los buses se reutilizan entre
grupos de horas distintas, pero dentro de un mismo grupo no. El límite aplica sobre las rutas ya armadas
(que se construyeron suponiendo flota ilimitada): es una asignación, no un rediseño de rutas.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from app.services.simulador_rutas import Bus, elegir_bus


def asignar(personas: Sequence[int], buses: list[Bus], disponibles: dict[str, int]) -> list[tuple[Bus, int, float]]:
    """``(bus, cantidad, costo)`` por ruta, en el orden de ``personas``."""
    limites = {b.tipo: disponibles[b.tipo] for b in buses if disponibles.get(b.tipo) is not None}
    if not limites or not personas:
        return [elegir_bus(p, buses) for p in personas]
    opciones = [[(b, math.ceil(p / b.capacidad)) for b in buses] for p in personas]
    libre = [elegir_bus(p, buses) for p in personas]
    if all(sum(n for b, n, _ in libre if b.tipo == t) <= tope for t, tope in limites.items()):
        return libre  # la elección de siempre ya cabe

    import highspy
    import numpy as np

    R, T = len(personas), len(buses)
    nx = R * T
    tipos = list(limites)
    penal = 10.0 * sum(max(n * b.costo for b, n in fila) for fila in opciones) + 1.0
    # columnas: x[r, t] binarias y una holgura por tipo limitado; filas: una asignación por ruta y un tope por tipo
    costos = [n * b.costo for fila in opciones for b, n in fila] + [penal] * len(tipos)
    filas: list[tuple[dict[int, float], float, float]] = []
    for r in range(R):
        filas.append(({r * T + t: 1.0 for t in range(T)}, 1.0, 1.0))
    for k, tipo in enumerate(tipos):
        fila = {r * T + t: float(opciones[r][t][1]) for r in range(R) for t, b in enumerate(buses) if b.tipo == tipo}
        fila[nx + k] = -1.0
        filas.append((fila, -highspy.kHighsInf, float(limites[tipo])))

    lp = highspy.HighsLp()
    lp.num_col_, lp.num_row_ = nx + len(tipos), len(filas)
    lp.col_cost_ = np.array(costos, dtype=float)
    lp.col_lower_ = np.zeros(nx + len(tipos))
    lp.col_upper_ = np.array([1.0] * nx + [highspy.kHighsInf] * len(tipos))
    lp.row_lower_ = np.array([f[1] for f in filas])
    lp.row_upper_ = np.array([f[2] for f in filas])
    start, index, value = [0], [], []
    for coef, _, _ in filas:
        for j in sorted(coef):
            index.append(j)
            value.append(coef[j])
        start.append(len(index))
    lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
    lp.a_matrix_.start_ = np.array(start, dtype=np.int32)
    lp.a_matrix_.index_ = np.array(index, dtype=np.int32)
    lp.a_matrix_.value_ = np.array(value, dtype=float)
    lp.integrality_ = [highspy.HighsVarType.kInteger] * nx + [highspy.HighsVarType.kContinuous] * len(tipos)

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("threads", 1)  # reproducible
    h.setOptionValue("random_seed", 0)
    h.setOptionValue("mip_rel_gap", 0.0)
    h.setOptionValue("mip_abs_gap", 1e-6)
    h.passModel(lp)
    h.run()
    if h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError(f"HiGHS no resolvió la asignación de flota (estado: {h.modelStatusToString(h.getModelStatus())})")
    x = h.getSolution().col_value
    salida = []
    for r in range(R):
        t = max(range(T), key=lambda t: x[r * T + t])
        b, n = opciones[r][t]
        salida.append((b, n, n * b.costo))
    return salida


def uso_flota(filas: Sequence[dict], disponibles: dict[str, int | None]) -> list[dict]:
    """Por tipo de bus: ``disponibles`` (``None`` = sin límite), ``usados`` a la vez y ``excedidos``.

    ``usados`` es el mayor número de buses que un mismo grupo (hora y sentido) necesita a la vez; los de grupos
    distintos se reutilizan. Solo salen los tipos usados o con límite.
    """
    por_grupo: dict[tuple, dict[str, int]] = {}
    for f in filas:
        grupo = por_grupo.setdefault((f.get("sentido"), f.get("hora")), {})
        grupo[f["tipo_bus"]] = grupo.get(f["tipo_bus"], 0) + int(f["buses"])
    tipos = sorted({*(t for g in por_grupo.values() for t in g), *disponibles})
    salida = []
    for tipo in tipos:
        usados = max((g.get(tipo, 0) for g in por_grupo.values()), default=0)
        tope = disponibles.get(tipo)
        salida.append({"tipo": tipo, "disponibles": tope, "usados": usados,
                       "excedidos": max(0, usados - tope) if tope is not None else 0})
    return salida
