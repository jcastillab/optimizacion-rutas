"""CLI: levanta la app web en http://127.0.0.1:8000.

Uso:
    python scripts/iniciar_app.py [--puerto 8000] [--abrir] [--recargar]

--abrir     abre el navegador cuando el servidor responde (si ya hay una app en ese puerto, solo la abre).
--recargar  reinicia el servidor al cambiar el código de ``app/`` (desarrollo).

``iniciar.bat`` en la raíz reconstruye el frontend y llama a este script con ambas opciones.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import uvicorn

from app.core.config import settings


def _responde(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/salud", timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def _abrir_cuando_responda(url: str, limite_s: float = 60) -> None:
    fin = time.monotonic() + limite_s
    while time.monotonic() < fin:
        if _responde(url):
            webbrowser.open(url)
            return
        time.sleep(0.5)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--puerto", type=int, default=settings.puerto)
    ap.add_argument("--abrir", action="store_true")
    ap.add_argument("--recargar", action="store_true")
    args = ap.parse_args()
    url = f"http://127.0.0.1:{args.puerto}"
    if args.abrir and _responde(url):
        print(f"Ya hay una app en {url}; se abre en el navegador.")
        webbrowser.open(url)
        return
    if args.abrir:
        threading.Thread(target=_abrir_cuando_responda, args=(url,), daemon=True).start()
    # Solo 127.0.0.1: la app no se expone a la red.
    uvicorn.run("app.api.main:app", host="127.0.0.1", port=args.puerto, reload=args.recargar,
                reload_dirs=[str(RAIZ / "app")] if args.recargar else None)


if __name__ == "__main__":
    main()
