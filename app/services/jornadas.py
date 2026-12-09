"""Jornadas y regreso del personal (2.4).

Cada persona tiene una jornada (hora de entrada y de salida). Para la **ida**, quienes entran a la misma
hora pueden compartir bus; para el **regreso**, quienes salen a la misma hora. Quienes salen tarde forman
una ruta de regreso aparte (normalmente más chica). La unidad de simulación pasa a ser
(finca o cluster, hora, sentido) y cada una usa el simulador de siempre.

Regreso: el bus sale de la finca y deja a cada persona en su paradero. Con la métrica del optimizador (que
promedia los dos sentidos de cada tramo) el recorrido de regreso de un grupo es la ida invertida y su
tiempo por persona es el mismo, así que el regreso se arma con la ida del grupo de salida y se recorre al
revés. Lo que cambia entre ida y regreso es **quién comparte bus**, no el trazado.

Horas extra: lo que una jornada pasa de ``jornada_horas_normales``. No se inventa un recargo de tarifa (el
dato no está en los archivos): se reportan personas-hora extra y el costo de los regresos de quienes
salen después de lo normal.
"""

from __future__ import annotations

import pandas as pd

from app.core.config import settings
from app.services.simulador_rutas import simular

SENTIDOS = ("ida", "regreso", "ambos")
COLUMNAS_EXTRA = ["sentido", "hora"]


def _minutos(hhmm: str) -> int:
    h, m = hhmm.split(":")[:2]
    return int(h) * 60 + int(m)


def horas_extra(entrada: str, salida: str, normales: float) -> float:
    """Horas de la jornada por encima de ``normales`` (la salida antes de la entrada cruza la medianoche)."""
    duracion = ((_minutos(salida) - _minutos(entrada)) % (24 * 60)) / 60
    return max(0.0, duracion - normales)


def _hhmm(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT:
        return None
    texto = v.strftime("%H:%M") if hasattr(v, "strftime") else str(v).strip()
    return texto[:5] if texto else None


def jornada_por_persona(asistencia: pd.DataFrame) -> dict[str, tuple[str, str]]:
    """``{identificación: (entrada, salida)}``: la jornada que cada persona marcó más veces.

    Cuentan solo las asistencias confirmadas (si una persona no tiene ninguna, todas sus filas). El empate se
    resuelve por la jornada menor, así el resultado no depende del orden de las filas.
    """
    a = asistencia.copy()
    a["ident"] = a["identificacion_empleado"].astype(str).str.strip()
    a["entrada"] = a["hora_inicio"].map(_hhmm)
    a["salida"] = a["hora_fin"].map(_hhmm)
    a = a.dropna(subset=["entrada", "salida"])
    salida: dict[str, tuple[str, str]] = {}
    for ident, g in a.groupby("ident"):
        confirmadas = g[g["asistencia_confirmada"] == 1]
        usar = confirmadas if len(confirmadas) else g
        cuenta = usar.groupby(["entrada", "salida"]).size()
        salida[ident] = min(cuenta.index, key=lambda par: (-cuenta[par], par))
    return salida


def simular_por_jornada(
    empleados: pd.DataFrame,
    paradas: pd.DataFrame,
    tarifas: pd.DataFrame,
    velocidad_kmh: float,
    tiempo_max_min: float,
    destinos: dict[int, tuple[float, float]],
    jornadas: dict[int, tuple[str, str]],
    sentido: str = "ida",
    usar_jornadas: bool = False,
    clusters: list[list[int]] | None = None,
    metodo: str = "heuristica",
    flota: dict[str, int] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Como ``simular``, por grupo de hora y por sentido. ``empleados`` trae además ``jornada_id`` (puede faltar).

    Sin ``usar_jornadas`` hay un solo grupo y la ida es idéntica a ``simular``. Con ellas, la ida agrupa por
    hora de entrada y el regreso por hora de salida; quien no tiene jornada forma su propio grupo
    (``hora`` vacía). Columnas extra: ``sentido`` y ``hora``. Los paraderos sin servicio salen una sola vez
    (no dependen del grupo ni del sentido) con las personas sumadas.
    """
    if sentido not in SENTIDOS:
        raise ValueError(f"sentido desconocido: {sentido!r} (use {', '.join(SENTIDOS)})")
    sentidos = ["ida", "regreso"] if sentido == "ambos" else [sentido]
    partes: list[pd.DataFrame] = []
    sin_partes: list[pd.DataFrame] = []
    for s in sentidos:
        for hora, sub in _grupos(empleados, jornadas, s, usar_jornadas):
            destinos_g = {c: destinos[c] for c in sorted(set(sub["cod_nivel2"])) if c in destinos}
            if not destinos_g:
                continue
            rutas, sin = simular(sub, paradas, tarifas, velocidad_kmh, tiempo_max_min, destinos_g, metodo, clusters, flota)
            if len(rutas):
                rutas = rutas.assign(sentido=s, hora=hora)
                if s == "regreso":  # sale de la finca y deja gente: la ida al revés
                    for col in ("parada_ids", "finca_ids"):
                        rutas[col] = rutas[col].map(lambda t: " ".join(reversed(t.split())))
                partes.append(rutas)
            if s == sentidos[0]:
                sin_partes.append(sin)
    rutas = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()
    if len(rutas):
        rutas["ruta_simulada"] = range(1, len(rutas) + 1)
    sin = pd.concat(sin_partes, ignore_index=True) if sin_partes else pd.DataFrame(columns=["finca", "parada_id", "personas"])
    sin = sin.groupby(["finca", "parada_id"], as_index=False, sort=False)["personas"].sum() if len(sin) else sin
    return rutas, sin


def _juntar(horas: list[str], espera_min: int) -> list[list[str]]:
    """Horas ordenadas en grupos donde la más tardía no pasa ``espera_min`` de la primera."""
    grupos: list[list[str]] = []
    for h in horas:
        if grupos and _minutos(h) - _minutos(grupos[-1][0]) <= espera_min:
            grupos[-1].append(h)
        else:
            grupos.append([h])
    return grupos


def _grupos(empleados: pd.DataFrame, jornadas, sentido: str, usar_jornadas: bool):
    """``[(hora | None, personas)]``: horas ordenadas y al final quienes no tienen jornada."""
    if not usar_jornadas:
        return [(None, empleados)]
    pos = 0 if sentido == "ida" else 1
    if "jornada_id" not in empleados:
        return [(None, empleados)]

    def hora_de(j):
        return None if pd.isna(j) or int(j) not in jornadas else jornadas[int(j)][pos]

    horas = empleados["jornada_id"].map(hora_de)
    grupos = []
    for horas_grupo in _juntar(sorted(set(horas.dropna())), settings.jornada_espera_max_min):
        etiqueta = horas_grupo[0] if sentido == "ida" else horas_grupo[-1]  # llegar a la primera / salir en la última
        grupos.append((etiqueta, empleados[horas.isin(horas_grupo)]))
    if horas.isna().any():
        grupos.append((None, empleados[horas.isna()]))
    return grupos
