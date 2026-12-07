"""Escenarios de personal alto y bajo: escalan la demanda y la línea base de la red actual.

Un escenario es un factor global y, opcionalmente, un factor por finca (el de la finca **reemplaza** al
global). El escalado es determinista: depende solo de los datos, el factor y la semilla.

Demanda (``escalar_empleados``): por cada (finca, paradero) con ``n`` personas se piden ``n × factor``.
La parte decimal se redondea al azar con una semilla propia de la celda (así el total esperado es
``n × factor`` y no un redondeo fijo que sesgue todas las celdas igual).
- Si sobran personas, se quitan algunas al azar (siempre las mismas para la misma semilla).
- Si faltan (factor > 1), se agregan **personas sintéticas** (``SINT-...``) en el mismo paradero: es
  demanda hipotética, no gente real, y la corrida lo avisa.

Línea base (``costo_red_escalada``, C8): la red actual se aproxima con un bus por fila de tarifa
(``costo_red_actual``). Escalada, una fila suma buses solo cuando las personas escaladas superan lo que
esa fila ya llevaba en su bus (lo que supone la línea base original: ``max(capacidad, personas)``);
nunca baja de un bus por fila. Es una aproximación orientativa, igual que la cifra sin escalar.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping

import pandas as pd

PREFIJO_SINTETICA = "SINT-"


def factor_de(finca: int, factor_global: float, por_finca: Mapping) -> float:
    """Factor efectivo de una finca; las claves de ``por_finca`` pueden ser int o texto (JSON)."""
    f = por_finca.get(finca, por_finca.get(str(finca), factor_global))
    if f < 0:
        raise ValueError(f"el factor no puede ser negativo: {f}")
    return float(f)


def _cantidad(n: int, f: float, rng: random.Random) -> int:
    objetivo = round(n * f, 9)
    base = math.floor(objetivo)
    return base + (1 if rng.random() < objetivo - base else 0)


def escalar_empleados(emp: pd.DataFrame, factor_global: float, por_finca: Mapping,
                      semilla: int) -> tuple[pd.DataFrame, int]:
    """Demanda escalada y cuántas personas sintéticas se agregaron. ``emp``: identificacion, parada_id, cod_nivel2."""
    conservar: list = []
    nuevas: list[dict] = []
    for (finca, parada), grupo in emp.groupby(["cod_nivel2", "parada_id"], sort=True):
        f = factor_de(int(finca), factor_global, por_finca)
        n = len(grupo)
        if f == 1.0:
            conservar.extend(grupo.index)
            continue
        objetivo = _cantidad(n, f, random.Random(f"{semilla}|{finca}|{parada}"))
        ordenado = grupo.sort_values("identificacion")
        if objetivo <= n:
            elegidos = random.Random(f"{semilla}|{finca}|{parada}|elige").sample(range(n), objetivo)
            conservar.extend(ordenado.index[sorted(elegidos)])
        else:
            conservar.extend(grupo.index)
            jornadas = ordenado["jornada_id"].tolist() if "jornada_id" in emp else None
            for k in range(1, objetivo - n + 1):  # la jornada se reparte en ciclo entre las personas de la celda
                fila = {"identificacion": f"{PREFIJO_SINTETICA}{int(finca)}-{int(parada)}-{k:03d}",
                        "parada_id": parada, "cod_nivel2": finca}
                if jornadas is not None:
                    fila["jornada_id"] = jornadas[(k - 1) % n]
                nuevas.append(fila)
    salida = emp.loc[sorted(conservar)]
    if nuevas:
        extra = pd.DataFrame(nuevas, columns=emp.columns.tolist())
        salida = pd.concat([salida, extra], ignore_index=True)
    return salida, len(nuevas)


def costo_red_escalada(filas: list[dict], factor_de_finca: Callable[[int], float]) -> float:
    """Costo de la red actual con las personas de cada fila escaladas (ver el módulo).

    ``filas``: ``finca_cod, personas, capacidad, tarifa`` por fila de tarifa REGULAR.
    """
    total = 0.0
    for r in filas:
        escaladas = math.floor(r["personas"] * factor_de_finca(r["finca_cod"]) + 0.5)
        carga_actual = max(r["capacidad"], r["personas"])  # lo que la línea base original mete en un bus
        buses = max(1, math.ceil(escaladas / carga_actual))
        total += buses * r["tarifa"]
    return total
