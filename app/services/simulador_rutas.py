"""Simulador de rutas nuevas a partir de paraderos existentes.

Cada ruta recoge personas en paraderos existentes y termina en la finca de
destino (Nivel2 de los datos; coordenadas del KML). Para cada ruta se elige el
tipo de bus y la cantidad que cuestan menos.

Supuestos:
- Una persona viaja desde su paradero hasta la finca: el tiempo máximo incluye
  el tramo final, y todo el recorrido de la ruta cuenta para cada persona.
- Una ruta puede necesitar varios buses del mismo tipo; cada bus hace el mismo
  recorrido.
- Costo de un bus = mediana de las tarifas REGULAR de ese tipo en los datos.
- Un paradero a más de velocidad × tiempo de la finca no puede servirse: se
  devuelve aparte en vez de descartarse en silencio.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

import pandas as pd

from app.core.config import settings
from app.services.distancia import metrica
from app.services.orden_paradas import orden_hacia_destino

# Costo por minuto-persona de la petición en curso (``costo_minuto_forzado``). ``None`` = sin override: manda la
# config. Es un contexto y no config, igual que ``forzar_recta()``: el laboratorio lo fija por petición sin tocar
# ``settings``. Fuera de un bloque el simulador se comporta como siempre.
_costo_minuto_forzado: ContextVar[float | None] = ContextVar("costo_minuto_forzado", default=None)


@contextmanager
def costo_minuto_forzado(valor: float) -> Iterator[None]:
    token = _costo_minuto_forzado.set(float(valor))
    try:
        yield
    finally:
        _costo_minuto_forzado.reset(token)


def costo_minuto_persona_efectivo() -> float:
    """COP por minuto-persona que usa el simulador: el override del contexto si existe (0 incluido), si no la config."""
    valor = _costo_minuto_forzado.get()
    return settings.costo_minuto_persona if valor is None else valor


@dataclass(frozen=True)
class Bus:
    tipo: str
    capacidad: int
    costo: float


class _Evaluador:
    """Costo de una ruta para una finca: buses + ``lam`` × minutos-persona de viaje.

    Con ``lam = 0`` es el costo de buses del modelo original. Con ``lam > 0`` cada pasajero cuenta los
    minutos desde su paradero hasta la finca, así que el orden importa: se usa el orden exacto
    (``orden_hacia_destino``), memorizado por conjunto de paraderos (el óptimo depende solo del conjunto).
    """

    def __init__(self, coords, destino, m, carga, buses, lam):
        self.coords, self.destino, self.m, self.carga, self.buses, self.lam = coords, destino, m, carga, buses, lam
        self._seq: dict[frozenset, tuple] = {}

    def secuencia(self, ruta):
        ruta = tuple(ruta)
        if len(ruta) > settings.max_paradas_secuencia_exacta:
            return ruta
        clave = frozenset(ruta)
        if clave not in self._seq:
            idx = orden_hacia_destino([self.coords[p] for p in ruta], self.destino)
            self._seq[clave] = tuple(ruta[i] for i in idx)
        return self._seq[clave]

    def minutos_persona(self, ruta):
        seq = self.secuencia(ruta)
        pts = [self.coords[p] for p in seq] + [self.destino]
        tramos = [self.m.min(pts[k], pts[k + 1]) for k in range(len(seq))]
        total, hasta_fin = 0.0, 0.0
        for k in reversed(range(len(seq))):  # minutos que le quedan a quien sube en la parada k
            hasta_fin += tramos[k]
            total += self.carga[seq[k]] * hasta_fin
        return total

    def costo(self, ruta):
        bus = elegir_bus(sum(self.carga[p] for p in ruta), self.buses)[2]
        return bus + self.lam * self.minutos_persona(ruta) if self.lam else bus


def costo_objetivo(rutas, dem, destino, velocidad_kmh, buses) -> float:
    """Costo total (buses + minutos-persona × ``costo_minuto_persona``) de una solución para una finca."""
    m = metrica(velocidad_kmh)
    coords = {r.parada_id: (r.lat, r.lon) for r in dem.itertuples()}
    m.precargar([*coords.values(), destino])
    ev = _Evaluador(coords, destino, m, dict(zip(dem["parada_id"], dem["personas"])), buses,
                    costo_minuto_persona_efectivo())
    return sum(ev.costo(r) for r, _ in rutas)


def _secuenciar(rutas, coords, destino, m):
    """``[(ruta, longitud)]`` con cada ruta en su orden exacto hacia la finca (``orden_hacia_destino``).

    Las construcciones deciden factibilidad con el orden de concatenación, que es una cota superior del
    recorrido: si cabe con ese orden, cabe con el exacto. Rutas con más paraderos que
    ``max_paradas_secuencia_exacta`` conservan su orden. La longitud es la de la métrica del optimizador.
    """
    salida = []
    for ruta in rutas:
        ruta = list(ruta)
        if len(ruta) <= settings.max_paradas_secuencia_exacta:
            ruta = [ruta[i] for i in orden_hacia_destino([coords[p] for p in ruta], destino)]
        pts = [coords[p] for p in ruta] + [destino]
        salida.append((ruta, sum(m.d(pts[k], pts[k + 1]) for k in range(len(pts) - 1))))
    return salida


def catalogo_buses(tarifas: pd.DataFrame) -> list[Bus]:
    regular = tarifas[tarifas["tipo_tarifa"] == "REGULAR"]
    return [
        Bus(tipo, int(g["capacidad"].median()), float(g["tarifa"].median()))
        for tipo, g in regular.groupby("tipo_vehiculo")
    ]


def demanda_por_paradero(empleados: pd.DataFrame, paradas: pd.DataFrame) -> pd.DataFrame:
    """Personas por (paradero, finca de destino) con coordenadas del paradero."""
    por_parada = (
        empleados.dropna(subset=["parada_id"])
        .groupby(["cod_nivel2", "parada_id"]).size()
        .rename("personas").reset_index()
    )
    return por_parada.merge(paradas[["parada_id", "nombre", "lat", "lon"]], on="parada_id")


def elegir_bus(personas: int, buses: list[Bus]) -> tuple[Bus, int, float]:
    """Tipo, cantidad y costo total que cubren ``personas`` al menor costo."""
    bus, n = min(
        ((b, math.ceil(personas / b.capacidad)) for b in buses),
        key=lambda bn: (bn[1] * bn[0].costo, bn[0].costo),
    )
    return bus, n, n * bus.costo


def construir_rutas(
    dem: pd.DataFrame,
    destino: tuple[float, float],
    velocidad_kmh: float,
    tiempo_max_min: float,
    buses: list[Bus],
) -> tuple[list[tuple[list[int], float]], list[int]]:
    """Rutas hacia ``destino`` y paraderos sin servicio (ahorros de Clarke-Wright).

    ``dem`` trae ``parada_id, personas, lat, lon`` de una sola finca. Empieza con
    una ruta por paradero y fusiona, mientras baje el costo de buses, dos rutas
    concatenadas (la de atrás termina donde empieza la otra) si el recorrido total
    (paraderos + tramo final a la finca) sigue dentro del máximo.
    Devuelve ``([(ruta, km_total), ...], sin_servicio)``.
    """
    max_km = velocidad_kmh * tiempo_max_min / 60
    m = metrica(velocidad_kmh)
    coords = {r.parada_id: (r.lat, r.lon) for r in dem.itertuples()}
    m.precargar([*coords.values(), destino])
    carga = dict(zip(dem["parada_id"], dem["personas"]))
    sin_servicio = [p for p, c in coords.items() if m.d(c, destino) > max_km]

    # km y costo dependen solo de la secuencia: _fusionar_mejor y _reubicar vuelven a evaluar las
    # mismas rutas (y las mismas concatenaciones) en cada iteración, así que se memorizan.
    # Es el mismo cálculo y el mismo orden de suma: el resultado es idéntico, solo más rápido.
    memo_km: dict[tuple[int, ...], float] = {}
    memo_costo: dict[tuple[int, ...], float] = {}

    def km_de(ruta: list[int]) -> float:
        clave = tuple(ruta)
        if clave not in memo_km:
            tramos = sum(m.d(coords[a], coords[b]) for a, b in itertools.pairwise(ruta))
            memo_km[clave] = tramos + m.d(coords[ruta[-1]], destino)
        return memo_km[clave]

    ev = _Evaluador(coords, destino, m, carga, buses, costo_minuto_persona_efectivo())

    def costo_de(ruta: list[int]) -> float:
        clave = tuple(ruta)
        if clave not in memo_costo:
            memo_costo[clave] = ev.costo(ruta)
        return memo_costo[clave]

    rutas = {p: [p] for p in coords if p not in sin_servicio}
    # Cada paso baja el costo total de forma estricta: el ciclo termina.
    while _fusionar_mejor(rutas, km_de, costo_de, max_km) or _reubicar(rutas, km_de, costo_de, max_km):
        pass
    return _secuenciar(rutas.values(), coords, destino, m), sin_servicio


def construir_rutas_voraz(
    dem: pd.DataFrame,
    destino: tuple[float, float],
    velocidad_kmh: float,
    tiempo_max_min: float,
    buses: list[Bus],
) -> tuple[list[tuple[list[int], float]], list[int]]:
    """Voraz con tope de capacidad; mismo retorno que ``construir_rutas``.

    Semilla = paradero libre con más personas; crece al paradero libre más cercano
    al último mientras el recorrido total quepa y la carga no pase la capacidad del
    bus más grande del catálogo (así cada ruta usa un solo bus).
    """
    max_km = velocidad_kmh * tiempo_max_min / 60
    cap = max(b.capacidad for b in buses)
    m = metrica(velocidad_kmh)
    c = {r.parada_id: (r.lat, r.lon) for r in dem.itertuples()}
    m.precargar([*c.values(), destino])
    carga = dict(zip(dem["parada_id"], dem["personas"]))
    sin = [p for p in c if m.d(c[p], destino) > max_km]
    libres = {p for p in c if p not in sin}

    def km(r):
        return (sum(m.d(c[a], c[b]) for a, b in itertools.pairwise(r))
                + m.d(c[r[-1]], destino))

    rutas = []
    while libres:
        ruta = [max(sorted(libres), key=lambda p: carga[p])]
        libres.discard(ruta[0])
        total = carga[ruta[0]]
        while True:
            cand = sorted(libres, key=lambda q: (m.d(c[ruta[-1]], c[q]), q))
            nuevo = next((q for q in cand
                          if total + carga[q] <= cap and km(ruta + [q]) <= max_km), None)
            if nuevo is None:
                break
            ruta.append(nuevo)
            total += carga[nuevo]
            libres.discard(nuevo)
        rutas.append(ruta)
    return _secuenciar(rutas, c, destino, m), sin


def construir_rutas_mejor(dem, destino, velocidad_kmh, tiempo_max_min, buses):
    """Corre Clarke-Wright+reubicación y el voraz con tope; deja la de menor costo
    total (empate: menos rutas)."""
    candidatas = [f(dem, destino, velocidad_kmh, tiempo_max_min, buses)
                  for f in (construir_rutas, construir_rutas_voraz)]
    return min(candidatas, key=lambda rs: (
        costo_objetivo(rs[0], dem, destino, velocidad_kmh, buses), len(rs[0])))


def _fusionar_mejor(rutas, km_de, costo_de, max_km) -> bool:
    """Concatena el par de rutas que más baja el costo (si hay alguno)."""
    mejor = None
    for a in rutas:
        for b in rutas:
            if a == b:
                continue
            nueva = rutas[a] + rutas[b]
            if km_de(nueva) > max_km:
                continue
            ahorro = costo_de(rutas[a]) + costo_de(rutas[b]) - costo_de(nueva)
            if ahorro > 0 and (mejor is None or ahorro > mejor[0]):
                mejor = (ahorro, a, b)
    if mejor is None:
        return False
    _, a, b = mejor
    rutas[a] = rutas[a] + rutas.pop(b)
    return True


def _reubicar(rutas, km_de, costo_de, max_km) -> bool:
    """Mueve un paradero al inicio o al final de otra ruta si baja el costo total.

    Quitar un paradero nunca alarga el recorrido (desigualdad triangular), así que
    la ruta de origen sigue dentro del máximo.
    """
    for a in list(rutas):
        for p in list(rutas[a]):
            resto = [x for x in rutas[a] if x != p]
            if not resto:
                continue
            for b in rutas:
                if b == a:
                    continue
                for nueva in ([*rutas[b], p], [p, *rutas[b]]):
                    if km_de(nueva) > max_km:
                        continue
                    ganancia = (costo_de(rutas[a]) + costo_de(rutas[b])
                                - costo_de(resto) - costo_de(nueva))
                    if ganancia > 0:
                        rutas[a] = resto
                        rutas[b] = nueva
                        return True
    return False


@dataclass(frozen=True)
class RutaCluster:
    """Ruta de un cluster: recoge en ``paraderos`` (en orden) y luego baja en ``fincas`` (en orden de descarga).

    ``carga``: personas por (paradero, finca de destino). Todos suben antes de que baje nadie, así que el
    tramo de mayor carga es el total y la capacidad se verifica contra el total de personas.
    """
    paraderos: tuple[int, ...]
    fincas: tuple[int, ...]
    carga: tuple[tuple[tuple[int, int], int], ...]

    @property
    def personas(self) -> int:
        return sum(n for _, n in self.carga)

    def por_finca(self) -> dict[int, int]:
        salida: dict[int, int] = {}
        for (_, f), n in self.carga:
            salida[f] = salida.get(f, 0) + n
        return salida

    def finca_principal(self) -> int:
        por = self.por_finca()
        return min(por, key=lambda f: (-por[f], f))


def _tiempos(coords, destinos, r: RutaCluster, f) -> dict[tuple[int, int], tuple[float, int]]:
    """Por (paradero, finca): ``f`` acumulado desde que sube hasta que baja, y cuántas personas son."""
    pts = [coords[p] for p in r.paraderos]
    dest = [destinos[x] for x in r.fincas]
    tramos = [f(pts[k], pts[k + 1]) for k in range(len(pts) - 1)] + [f(pts[-1], dest[0])]
    entre = [f(dest[k], dest[k + 1]) for k in range(len(dest) - 1)]
    return {(p, fin): (sum(tramos[r.paraderos.index(p):]) + sum(entre[:r.fincas.index(fin)]), n)
            for (p, fin), n in r.carga}


class _Fusionador:
    """Fusiona rutas de fincas distintas de un cluster cuando baja el costo y nadie pasa del tiempo máximo."""

    def __init__(self, dem, destinos, velocidad_kmh, tiempo_max_min, buses):
        self.coords = {r.parada_id: (r.lat, r.lon) for r in dem.itertuples()}
        self.destinos, self.buses = destinos, buses
        self.m = metrica(velocidad_kmh)
        self.m.precargar([*self.coords.values(), *destinos.values()])
        self.max_d = velocidad_kmh * tiempo_max_min / 60
        self._orden: dict[tuple[frozenset, int], tuple] = {}

    def _paraderos_hacia(self, paraderos: set[int], finca: int) -> tuple[int, ...]:
        clave = (frozenset(paraderos), finca)
        if clave not in self._orden:
            lista = sorted(paraderos)
            idx = orden_hacia_destino([self.coords[p] for p in lista], self.destinos[finca])
            self._orden[clave] = tuple(lista[i] for i in idx)
        return self._orden[clave]

    def costo(self, r: RutaCluster) -> float:
        bus = elegir_bus(r.personas, self.buses)[2]
        lam = costo_minuto_persona_efectivo()
        if not lam:
            return bus
        return bus + lam * minutos_persona_ruta(r, self.coords, self.destinos, self.m)

    def unir(self, a: RutaCluster, b: RutaCluster) -> RutaCluster | None:
        """La mejor ruta que atiende a las dos (orden de descarga por fuerza bruta), o None si alguien no llega."""
        paraderos = set(a.paraderos) | set(b.paraderos)
        if len(paraderos) > settings.max_paradas_secuencia_exacta:
            return None
        carga: dict[tuple[int, int], int] = {}
        for clave, n in (*a.carga, *b.carga):
            carga[clave] = carga.get(clave, 0) + n
        carga_t = tuple(sorted(carga.items()))
        mejor = None
        for orden in itertools.permutations(sorted(set(a.fincas) | set(b.fincas))):
            candidata = RutaCluster(self._paraderos_hacia(paraderos, orden[0]), orden, carga_t)
            tiempo = max(d for d, _ in _tiempos(self.coords, self.destinos, candidata, self.m.d).values())
            if tiempo <= self.max_d and (mejor is None or (tiempo, orden) < mejor[0]):
                mejor = ((tiempo, orden), candidata)
        return None if mejor is None else mejor[1]

    def fusionar(self, rutas: list[RutaCluster]) -> list[RutaCluster]:
        rutas = list(rutas)
        while True:
            mejor = None
            for i, a in enumerate(rutas):
                for b in rutas[i + 1:]:
                    if len(set(a.fincas) | set(b.fincas)) == 1:
                        continue  # misma finca: ya la resolvió la construcción de esa finca
                    union = self.unir(a, b)
                    if union is None:
                        continue
                    ahorro = self.costo(a) + self.costo(b) - self.costo(union)
                    if ahorro > 1e-9 and (mejor is None or ahorro > mejor[0]):
                        mejor = (ahorro, a, b, union)
            if mejor is None:
                return rutas
            _, a, b, union = mejor
            rutas = [r for r in rutas if r is not a and r is not b] + [union]


def minutos_persona_ruta(r: RutaCluster, coords, destinos, m) -> float:
    """Minutos de viaje de todas las personas de la ruta, cada una desde su paradero hasta bajar en su finca
    (``m.min``, con la parada incluida). Es la misma suma que usa el costo por minuto-persona."""
    return sum(minutos * n for minutos, n in _tiempos(coords, destinos, r, m.min).values())


def _rutas_de_finca(d: pd.DataFrame, cod: int, rutas) -> list[RutaCluster]:
    personas = dict(zip(d["parada_id"], d["personas"], strict=True))
    return [RutaCluster(tuple(r), (cod,), tuple(((p, cod), int(personas[p])) for p in r)) for r, _ in rutas]


def simular(
    empleados: pd.DataFrame,
    paradas: pd.DataFrame,
    tarifas: pd.DataFrame,
    velocidad_kmh: float,
    tiempo_max_min: float,
    destinos: dict[int, tuple[float, float]],
    metodo: str = "heuristica",
    clusters: list[list[int]] | None = None,
    flota: dict[str, int] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rutas simuladas y paraderos sin servicio, por finca (``cod_nivel2``) de ``destinos``.

    ``metodo``: "heuristica" (rápida, segundos: por finca corre Clarke-Wright +
    reubicación y el voraz con tope de capacidad y deja la de menor costo) o
    "milp" (partición de conjuntos sobre un banco de rutas; ver
    ``optimizador_milp``; tarda minutos y no está pensado para la web).

    ``clusters`` (2.2): grupos de fincas que pueden compartir ruta. Cada finca se resuelve primero por
    separado con ``metodo`` y luego se fusionan rutas de fincas distintas del mismo grupo mientras baje el
    costo y ninguna persona pase del tiempo máximo (de su paradero a su finca); así el costo nunca sube
    frente a rutas separadas y un cluster de una sola finca da el mismo resultado que sin clusters.
    Sin ``clusters`` cada finca va sola. ``flota`` (``{tipo: buses disponibles}``, ver ``flota.py``) limita cuántos
    buses de cada tipo puede usar este conjunto de rutas; sin ella la flota es ilimitada. Columnas extra: ``finca_ids`` (fincas en orden de descarga) y
    ``personas_por_finca`` (``finca:personas``); ``finca`` es la finca con más personas de la ruta y
    ``minutos_max`` el mayor tiempo de viaje de una persona.
    """
    if metodo == "milp":
        from app.services.optimizador_milp import construir_rutas_milp as construir
    elif metodo == "heuristica":
        construir = construir_rutas_mejor
    else:
        raise ValueError(f"metodo desconocido: {metodo!r} (use 'heuristica' o 'milp')")
    dem = demanda_por_paradero(empleados, paradas)
    buses = catalogo_buses(tarifas)
    m = metrica(velocidad_kmh)
    grupos = [[c for c in g if c in destinos] for g in (clusters or [[c] for c in destinos])]
    grupos += [[c] for c in destinos if not any(c in g for g in grupos)]
    coords = {r.parada_id: (r.lat, r.lon) for r in dem.itertuples()}
    todas: list[RutaCluster] = []
    sin = []
    for grupo in filter(None, grupos):
        rutas: list[RutaCluster] = []
        for cod in grupo:
            d = dem[dem["cod_nivel2"] == cod]
            rs, sin_servicio = construir(d, destinos[cod], velocidad_kmh, tiempo_max_min, buses)
            rutas += _rutas_de_finca(d, cod, rs)
            por_id = d.set_index("parada_id")
            sin += [{"finca": cod, "parada_id": p, "personas": int(por_id.at[p, "personas"])} for p in sin_servicio]
        if len(grupo) > 1:
            d_grupo = dem[dem["cod_nivel2"].isin(grupo)].drop_duplicates("parada_id")
            rutas = _Fusionador(d_grupo, destinos, velocidad_kmh, tiempo_max_min, buses).fusionar(rutas)
        todas += rutas
    if flota:
        from app.services.flota import asignar

        elegidos = asignar([r.personas for r in todas], buses, flota)
    else:
        elegidos = [elegir_bus(r.personas, buses) for r in todas]
    filas = [_fila(i, r, coords, destinos, e, m) for i, (r, e) in enumerate(zip(todas, elegidos), start=1)]
    return pd.DataFrame(filas), pd.DataFrame(sin, columns=["finca", "parada_id", "personas"])


def _fila(numero: int, r: RutaCluster, coords, destinos, eleccion: tuple[Bus, int, float], m) -> dict:
    bus, n, costo = eleccion
    puntos = [coords[p] for p in r.paraderos] + [destinos[f] for f in r.fincas]
    # km y minutos reales del recorrido (en carretera, la longitud del optimizador son minutos × velocidad)
    km, minutos = m.recorrido(puntos)
    if len(r.fincas) > 1:  # el tiempo que cuenta es el de cada persona hasta bajar en su finca
        minutos = max(t for t, _ in _tiempos(coords, destinos, r, m.min).values())
    return {
        "ruta_simulada": numero,
        "finca": r.finca_principal(),
        "paradas": len(r.paraderos),
        "parada_ids": " ".join(str(p) for p in r.paraderos),
        "personas": r.personas,
        "km": round(km, 2),
        "minutos_max": round(minutos, 1),
        "minutos_persona": minutos_persona_ruta(r, coords, destinos, m),
        "tipo_bus": bus.tipo,
        "capacidad": bus.capacidad,
        "buses": n,
        "costo_total": costo,
        "finca_ids": " ".join(str(f) for f in r.fincas),
        "personas_por_finca": " ".join(f"{f}:{n}" for f, n in sorted(r.por_finca().items())),
    }
