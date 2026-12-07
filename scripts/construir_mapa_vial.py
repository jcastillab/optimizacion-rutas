"""CLI: construye el mapa vial local (Valhalla) a partir de un extracto de OpenStreetMap.

Uso:
    python scripts/construir_mapa_vial.py [--pbf datos/osm/colombia-latest.osm.pbf] [--descargar]

Pasos: (1) el extracto .osm.pbf debe estar en ``datos/osm/`` (``--descargar`` lo baja de Geofabrik:
~335 MB, solo si lo pides); (2) escribe ``data/valhalla/valhalla.json``; (3) construye los mapas en
``data/valhalla/tiles/`` (~450 MB, ~1-2 min). Al terminar, la cache de distancias
(``data/cache/carretera.db``) se descarta sola porque cambia la huella del motor.

Para actualizar las calles: baja un extracto nuevo y vuelve a correr este script.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings

URL_COLOMBIA = "https://download.geofabrik.de/south-america/colombia-latest.osm.pbf"


def _binario(nombre: str) -> tuple[Path, dict]:
    import valhalla

    base = Path(valhalla.__file__).parent
    exe = base / "bin" / (nombre + (".exe" if os.name == "nt" else ""))
    if not exe.exists():
        raise SystemExit(f"No encuentro {exe}: instala pyvalhalla (pip install -r requirements.txt).")
    env = {**os.environ, "PATH": f"{base.parent / 'pyvalhalla.libs'}{os.pathsep}{os.environ.get('PATH', '')}"}
    return exe, env


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pbf", type=Path, default=settings.datos_dir / "osm" / "colombia-latest.osm.pbf")
    ap.add_argument("--descargar", action="store_true", help=f"baja {URL_COLOMBIA} si falta el .pbf")
    args = ap.parse_args()

    if not args.pbf.exists():
        if not args.descargar:
            raise SystemExit(f"Falta {args.pbf}. Bájalo de {URL_COLOMBIA} o corre con --descargar.")
        args.pbf.parent.mkdir(parents=True, exist_ok=True)
        print(f"Descargando {URL_COLOMBIA} ...")
        urllib.request.urlretrieve(URL_COLOMBIA, args.pbf)

    destino = settings.valhalla_config.parent
    tiles = destino / "tiles"
    destino.mkdir(parents=True, exist_ok=True)

    exe_cfg, env = _binario("valhalla_build_config")
    config = subprocess.run(
        [str(exe_cfg), "--mjolnir-tile-dir", tiles.as_posix(), "--mjolnir-tile-extract", "",
         "--mjolnir-traffic-extract", "", "--mjolnir-admin", "", "--mjolnir-timezone", "",
         "--mjolnir-concurrency", str(max(1, (os.cpu_count() or 2) // 2))],
        check=True, capture_output=True, text=True, env=env).stdout
    settings.valhalla_config.write_text(config, encoding="utf-8")

    exe_tiles, env = _binario("valhalla_build_tiles")
    print(f"Construyendo mapas en {tiles} ...")
    subprocess.run([str(exe_tiles), "-c", str(settings.valhalla_config), str(args.pbf)], check=True, env=env)
    print("Listo. La app usará calles reales (modo_distancia=carretera).")


if __name__ == "__main__":
    main()
