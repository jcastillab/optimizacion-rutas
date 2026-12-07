"""scripts/crear_admin.py: primer paso de la instalación, sobre un clon sin carpeta data/."""

import os
import subprocess
import sys
from pathlib import Path

from app.db.base import crear_engine
from app.db.migraciones import version_esperada

RAIZ = Path(__file__).resolve().parents[1]


def _correr(db: Path, *args: str):
    env = {**os.environ, "TRANSPORTE_DB_URL": f"sqlite:///{db.as_posix()}"}
    return subprocess.run([sys.executable, str(RAIZ / "scripts" / "crear_admin.py"), *args],
                          input="clave-De-Prueba-9x7q\n", capture_output=True, text=True, env=env, cwd=RAIZ, check=False)


def test_crea_la_carpeta_la_base_en_la_version_vigente_y_el_admin(tmp_path):
    db = tmp_path / "no_existe_aun" / "app.db"
    r = _correr(db, "ana", "--clave-stdin")
    assert r.returncode == 0, r.stderr
    with crear_engine(f"sqlite:///{db.as_posix()}").connect() as con:
        assert con.exec_driver_sql("PRAGMA user_version").scalar() == version_esperada()
        assert con.exec_driver_sql("SELECT usuario, rol FROM usuarios").fetchall() == [("ana", "admin")]


def test_repetir_el_usuario_falla_sin_romper_la_base(tmp_path):
    db = tmp_path / "app.db"
    assert _correr(db, "ana", "--clave-stdin").returncode == 0
    r = _correr(db, "ana", "--clave-stdin")
    assert r.returncode == 1 and "Ya existe" in r.stderr
