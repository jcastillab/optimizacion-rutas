"""Personas del maestro cuya ruta no está en el catálogo: se cruzan por municipio + nombre de paradero."""

from __future__ import annotations

import pandas as pd

from app.core.config import settings
from app.etl.build_tables import construir_tablas
from app.etl.load_master import DatosCrudos
from app.etl.normalize import municipio_de_ruta

from .test_build_tables_festivo import COORDS, FINCA, _datos


def _con_extra(extra):
    """El caso mínimo de la suite de FESTIVO más personas ``extra`` = [(id, ruta, parada)] sin ids de catálogo."""
    base = _datos([("FUNZA(R1)", "A"), ("FUNZA(R1)", "B")])
    filas = [(i, "GOMEZ", "LUIS", -1, -1, ruta, parada, "ERROR", 10, FINCA) for i, ruta, parada in extra]
    nuevos = pd.DataFrame(filas, columns=base.empleados.columns)
    return DatosCrudos(empleados=pd.concat([base.empleados, nuevos], ignore_index=True),
                       rutas_paradas=base.rutas_paradas, proveedores_tarifas=base.proveedores_tarifas,
                       posiciones=base.posiciones)


def test_municipio_es_el_prefijo_de_letras_de_la_ruta():
    assert municipio_de_ruta("FUNZA(R1)") == municipio_de_ruta("FUNZA2") == "FUNZ"
    assert municipio_de_ruta("SUBA (AER)R2") == "SUBA"
    assert municipio_de_ruta("madrid (aer)r2") == "MADR"


def test_misma_parada_y_municipio_se_recupera_con_su_coordenada():
    t = construir_tablas(_con_extra([(2, "FUNZA2", "A")]))
    fila = t.empleados[t.empleados["identificacion"] == 2].iloc[0]
    p = t.paradas[t.paradas["parada_id"] == fila["parada_id"]].iloc[0]
    assert (p["nombre"], p["lat"], p["lon"]) == ("A", *COORDS["A"])


def test_otro_municipio_no_se_recupera():
    t = construir_tablas(_con_extra([(2, "MADRID4", "A")]))
    assert 2 not in set(t.empleados["identificacion"])


def test_parada_desconocida_no_se_inventa():
    t = construir_tablas(_con_extra([(2, "FUNZA2", "NO EXISTE")]))
    assert 2 not in set(t.empleados["identificacion"])


def test_el_reporte_dice_cuantas_se_recuperaron_y_cuantas_no():
    t = construir_tablas(_con_extra([(2, "FUNZA2", "A"), (3, "FUNZA3", "A"), (4, "MADRID4", "A")]))
    texto = " ".join(t.issues)
    assert "2 empleados" in texto and "municipio" in texto
    assert "1 empleados del maestro no se pudieron asociar" in texto


def test_se_puede_apagar(monkeypatch):
    monkeypatch.setattr(settings, "cruce_por_municipio", False)
    t = construir_tablas(_con_extra([(2, "FUNZA2", "A")]))
    assert 2 not in set(t.empleados["identificacion"])
