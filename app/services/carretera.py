"""Distancia y tiempo por carretera con un motor local (Valhalla sobre OpenStreetMap).

Dos piezas:

- ``MotorValhalla``: llama al motor (en el propio proceso, vía ``pyvalhalla``; sin servidor ni red) para
  una matriz origen×destino (km y segundos) y para la polilínea de un recorrido.
- ``Carretera``: pide al motor solo los pares que faltan y los guarda en una cache SQLite
  (``carretera_cache``; regenerable, no es dato de la app). La cache es válida mientras no cambie el
  mapa del motor (``huella``); si cambia, se descarta sola.

Las calles tienen sentido, así que ``A→B`` y ``B→A`` difieren. Los algoritmos (ahorros, 2-opt) asumen
simetría, así que ``km``/``minutos`` devuelven el promedio de los dos sentidos; ``dirigido`` da el valor
exacto de un sentido y ``geometria`` dibuja el recorrido real en el orden dado.

Solo ``distancia.py`` debe llamar a este módulo (regla 3 de AGENTS.md).
"""

from __future__ import annotations

import itertools
import json
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Protocol

from app.core.config import settings

log = logging.getLogger("transporte")

Coord = tuple[float, float]
INALCANZABLE_KM = 1e6  # sin calle que una los puntos: ninguna ruta con este tramo cabe
INALCANZABLE_MIN = 1e6


class Motor(Protocol):
    huella: str

    def matriz(self, origenes: list[Coord], destinos: list[Coord]) -> list[list[tuple[float, float] | None]]:
        """Por cada origen, una fila con ``(km, segundos)`` por destino (``None`` si no hay ruta)."""

    def ruta(self, coords: list[Coord]) -> list[Coord]:
        """Polilínea ``(lat, lon)`` del recorrido que pasa por ``coords`` en orden."""


def decodificar_polilinea(texto: str, precision: int = 6) -> list[Coord]:
    """Polilínea codificada de Google/Valhalla (precisión 6 en Valhalla) a ``[(lat, lon), ...]``."""
    i = lat = lon = 0
    salida: list[Coord] = []
    while i < len(texto):
        for eje in (0, 1):
            resultado = desplazamiento = 0
            while True:
                b = ord(texto[i]) - 63
                i += 1
                resultado |= (b & 31) << desplazamiento
                desplazamiento += 5
                if b < 32:
                    break
            delta = ~(resultado >> 1) if resultado & 1 else resultado >> 1
            if eje == 0:
                lat += delta
            else:
                lon += delta
        salida.append((lat / 10**precision, lon / 10**precision))
    return salida


class MotorValhalla:
    """Valhalla en el propio proceso. Las llamadas se serializan: el ``Actor`` no es seguro entre hilos."""

    def __init__(self, config: Path, perfil: str):
        from valhalla import Actor  # import tardío: solo hace falta en modo carretera

        cfg = json.loads(Path(config).read_text(encoding="utf-8"))
        cfg.setdefault("loki", {}).setdefault("logging", {})["type"] = ""  # sin avisos por consola
        cfg.setdefault("mjolnir", {}).setdefault("logging", {})["type"] = ""
        cfg.setdefault("thor", {}).setdefault("logging", {})["type"] = ""
        self._actor = Actor(cfg)
        self._perfil = perfil
        self._cerrojo = threading.Lock()
        tiles = Path(cfg["mjolnir"]["tile_dir"])
        # La huella cambia cuando se reconstruyen los mapas (otra fecha de los tiles o del config).
        marca = max((p.stat().st_mtime_ns for p in (Path(config), tiles) if p.exists()), default=0)
        self.huella = f"valhalla:{perfil}:{marca}"

    @staticmethod
    def _punto(c: Coord) -> dict:
        return {"lat": c[0], "lon": c[1], "radius": settings.carretera_radio_m}

    def matriz(self, origenes, destinos):
        with self._cerrojo:
            r = self._actor.matrix({"sources": [self._punto(c) for c in origenes],
                                    "targets": [self._punto(c) for c in destinos], "costing": self._perfil})
        return [[None if c is None or c.get("distance") is None or c.get("time") is None
                 else (float(c["distance"]), float(c["time"])) for c in fila] for fila in r["sources_to_targets"]]

    def ruta(self, coords):
        with self._cerrojo:
            r = self._actor.route({"locations": [self._punto(c) for c in coords], "costing": self._perfil,
                                   "directions_type": "none"})
        puntos: list[Coord] = []
        for tramo in r["trip"]["legs"]:
            pts = decodificar_polilinea(tramo["shape"])
            puntos.extend(pts[1:] if puntos else pts)
        return puntos


def _clave(c: Coord) -> tuple[int, int]:
    return round(c[0] * 1e5), round(c[1] * 1e5)  # ~1 m: dos paraderos a menos de eso son el mismo punto


class Carretera:
    def __init__(self, motor: Motor, cache: Path):
        self.motor, self._cache = motor, Path(cache)
        self._mem: dict[tuple[tuple[int, int], tuple[int, int]], tuple[float, float] | None] = {}
        self._cerrojo = threading.RLock()
        self._abrir()

    # --- cache en disco -------------------------------------------------------------------------
    def _abrir(self) -> None:
        self._cache.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._cache) as con:
            con.execute("CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT)")
            con.execute("CREATE TABLE IF NOT EXISTS tramos (olat INT, olon INT, dlat INT, dlon INT, "
                        "km REAL, seg REAL, PRIMARY KEY (olat, olon, dlat, dlon))")
            actual = con.execute("SELECT valor FROM meta WHERE clave='huella'").fetchone()
            if actual is None or actual[0] != self.motor.huella:
                con.execute("DELETE FROM tramos")  # otro mapa u otro perfil: los números ya no valen
                con.execute("INSERT OR REPLACE INTO meta VALUES ('huella', ?)", (self.motor.huella,))
        con.close()

    def _leer(self, claves: list[tuple]) -> None:
        if not claves:
            return
        with sqlite3.connect(self._cache) as con:
            for o, d in claves:
                f = con.execute("SELECT km, seg FROM tramos WHERE olat=? AND olon=? AND dlat=? AND dlon=?",
                                (*o, *d)).fetchone()
                if f is not None:
                    self._mem[(o, d)] = (f[0], f[1]) if f[0] >= 0 else None  # km < 0: sin ruta
        con.close()

    def _guardar(self, filas: list[tuple]) -> None:
        with sqlite3.connect(self._cache) as con:
            con.executemany("INSERT OR REPLACE INTO tramos VALUES (?,?,?,?,?,?)", filas)
        con.close()

    # --- cálculo --------------------------------------------------------------------------------
    def precargar(self, coords: list[Coord]) -> None:
        """Deja en memoria todos los pares entre ``coords``; llama al motor solo por los que no estén."""
        with self._cerrojo:
            unicos = {_clave(c): c for c in coords}
            pares = [(o, d) for o in unicos for d in unicos if o != d]
            self._leer([p for p in pares if p not in self._mem])
            faltan = [p for p in pares if p not in self._mem]
            if not faltan:
                return
            puntos = sorted({k for p in faltan for k in p})
            n = max(1, settings.carretera_bloque)
            filas = []
            for i0, j0 in itertools.product(range(0, len(puntos), n), repeat=2):
                os_, ds = puntos[i0:i0 + n], puntos[j0:j0 + n]
                res = self.motor.matriz([unicos[k] for k in os_], [unicos[k] for k in ds])
                for o, fila in zip(os_, res):
                    for d, celda in zip(ds, fila):
                        if o == d:
                            continue
                        self._mem[(o, d)] = celda
                        filas.append((*o, *d, -1.0, -1.0) if celda is None else (*o, *d, celda[0], celda[1]))
            self._guardar(filas)

    def dirigido(self, a: Coord, b: Coord) -> tuple[float, float]:
        """``(km, minutos)`` de ir de ``a`` a ``b`` (minutos ya con ``carretera_factor_tiempo``)."""
        if _clave(a) == _clave(b):
            return 0.0, 0.0
        clave = (_clave(a), _clave(b))
        if clave not in self._mem:
            self.precargar([a, b])
        celda = self._mem.get(clave)
        if celda is None:
            return INALCANZABLE_KM, INALCANZABLE_MIN
        return celda[0], celda[1] / 60 * settings.carretera_factor_tiempo

    def km(self, a: Coord, b: Coord) -> float:
        return (self.dirigido(a, b)[0] + self.dirigido(b, a)[0]) / 2

    def minutos(self, a: Coord, b: Coord) -> float:
        return (self.dirigido(a, b)[1] + self.dirigido(b, a)[1]) / 2

    def geometria(self, coords: list[Coord]) -> list[Coord]:
        with self._cerrojo:
            return self.motor.ruta(coords)


# --- instancia compartida --------------------------------------------------------------------
_estado: dict = {"motor": None, "carretera": None, "intento": False}
_cerrojo_global = threading.Lock()


def fijar_motor(motor: Motor | None) -> None:
    """Pruebas y scripts: usa este motor (o ``None`` para olvidar el actual y volver a buscarlo)."""
    with _cerrojo_global:
        _estado.update(motor=motor, carretera=None, intento=False)


def motor_disponible() -> str | None:
    """``None`` si hay motor utilizable; si no, el motivo (se muestra al usuario)."""
    return None if _cargar() is not None else _estado.get("motivo", "no hay motor de carretera")


def _cargar() -> Motor | None:
    with _cerrojo_global:
        if _estado["motor"] is not None or _estado["intento"]:
            return _estado["motor"]
        _estado["intento"] = True
        if not settings.valhalla_config.exists():
            _estado["motivo"] = (f"no existe el mapa vial ({settings.valhalla_config}); "
                                 "créalo con scripts/construir_mapa_vial.py")
            return None
        try:
            _estado["motor"] = MotorValhalla(settings.valhalla_config, settings.carretera_perfil)
        except Exception as e:  # pyvalhalla ausente, tiles dañados...
            log.exception("No se pudo iniciar el motor de carretera")
            _estado["motivo"] = f"no se pudo iniciar el motor de carretera ({e})"
        return _estado["motor"]


def obtener() -> Carretera:
    """La ``Carretera`` compartida; ``RuntimeError`` si no hay motor (ver ``motor_disponible``)."""
    motor = _cargar()
    if motor is None:
        raise RuntimeError(_estado.get("motivo", "no hay motor de carretera"))
    with _cerrojo_global:
        c = _estado["carretera"]
        if c is None or c.motor is not motor or c._cache != Path(settings.carretera_cache):
            c = _estado["carretera"] = Carretera(motor, settings.carretera_cache)
        return c
