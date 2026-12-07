"""CLI: barre el costo por minuto-persona de viaje (``costo_minuto_persona``) y muestra el trade-off.

Para cada valor de λ (COP por minuto-persona) corre Clarke-Wright+reubicación y el voraz con tope sobre los
datos reales, y reporta costo de buses, minutos-persona de viaje (desde cada paradero hasta la finca) y el
objetivo buses + λ × minutos-persona. No escribe archivos: es un análisis para elegir λ.

Uso:
    python scripts/barrer_costo_minuto.py [--lambdas 0 25 50 100 200 400]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd
from simular_rutas import destinos_desde_kml

from app.core.config import settings
from app.services.distancia import metrica
from app.services.simulador_rutas import (
    _Evaluador,
    catalogo_buses,
    construir_rutas,
    construir_rutas_voraz,
    demanda_por_paradero,
    elegir_bus,
)


def _metricas(rutas, sub, destino, velocidad, buses):
    """Costo de buses, minutos-persona y minutos de la ruta más larga (orden exacto), sin λ."""
    m = metrica(velocidad)
    coords = {r.parada_id: (r.lat, r.lon) for r in sub.itertuples()}
    m.precargar([*coords.values(), destino])
    carga = dict(zip(sub["parada_id"], sub["personas"]))
    ev = _Evaluador(coords, destino, m, carga, buses, 0.0)
    bus = sum(elegir_bus(sum(carga[p] for p in r), buses)[2] for r, _ in rutas)
    tv = sum(ev.minutos_persona(r) for r, _ in rutas)
    mayor = max(m.recorrido([coords[p] for p in ev.secuencia(r)] + [destino])[1] for r, _ in rutas)
    return bus, tv, mayor


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lambdas", type=float, nargs="+", default=[0, 25, 50, 100, 200, 400])
    args = ap.parse_args()

    d = settings.processed_dir
    v, t = settings.velocidad_bus_kmh, settings.tiempo_max_viaje_min
    buses = catalogo_buses(pd.read_csv(d / "tarifas.csv"))
    dem = demanda_por_paradero(pd.read_csv(d / "empleados.csv"), pd.read_csv(d / "paradas.csv"))
    destinos = destinos_desde_kml(pd.read_csv(d / "fincas.csv"))
    metodos = {"CW": construir_rutas, "voraz": construir_rutas_voraz}

    filas = []
    for lam in args.lambdas:
        settings.costo_minuto_persona = lam  # lo lee el constructor; el análisis de arriba no depende de λ
        for cod, destino in destinos.items():
            sub = dem[dem["cod_nivel2"] == cod]
            if sub.empty:
                continue
            for nombre, construir in metodos.items():
                rutas, _ = construir(sub, destino, v, t, buses)
                bus, tv, mayor = _metricas(rutas, sub, destino, v, buses)
                filas.append({"lambda": lam, "finca": cod, "metodo": nombre, "rutas": len(rutas),
                              "costo_buses": bus, "minutos_persona": tv, "objetivo": bus + lam * tv,
                              "ruta_mas_larga_min": mayor})
    df = pd.DataFrame(filas)
    total = df.groupby(["lambda", "metodo"])[["costo_buses", "minutos_persona", "objetivo"]].sum().reset_index()
    print(total.to_string(index=False, float_format=lambda x: f"{x:,.0f}"))
    print(f"\nRuta más larga en todas las corridas: {df['ruta_mas_larga_min'].max():.1f} min "
          f"(límite {t:.0f})")


if __name__ == "__main__":
    main()
