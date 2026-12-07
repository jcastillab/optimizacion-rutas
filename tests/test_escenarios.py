"""Escenarios de personal alto y bajo: escalado determinista de la demanda y línea base escalada."""

from __future__ import annotations

import pandas as pd
import pytest

from app.services import escenarios as esc


def _emp(celdas: dict[tuple[int, int], int]) -> pd.DataFrame:
    """celdas: {(finca, paradero): personas}"""
    filas = [{"identificacion": f"{f}-{p}-{i:03d}", "parada_id": p, "cod_nivel2": f}
             for (f, p), n in celdas.items() for i in range(n)]
    return pd.DataFrame(filas, columns=["identificacion", "parada_id", "cod_nivel2"])


def _por_celda(df: pd.DataFrame) -> dict:
    return df.groupby(["cod_nivel2", "parada_id"]).size().to_dict()


def test_factor_uno_no_cambia_nada():
    emp = _emp({(1, 10): 4, (1, 11): 2})
    out, sint = esc.escalar_empleados(emp, 1.0, {}, semilla=7)
    assert sint == 0 and out.equals(emp)


def test_factor_bajo_quita_personas_y_conserva_las_que_quedan():
    emp = _emp({(1, 10): 10})
    out, sint = esc.escalar_empleados(emp, 0.5, {}, semilla=1)
    assert sint == 0 and len(out) == 5
    assert set(out["identificacion"]) <= set(emp["identificacion"])


def test_factor_alto_agrega_personas_sinteticas_en_los_mismos_paraderos():
    emp = _emp({(1, 10): 10, (2, 20): 4})
    out, sint = esc.escalar_empleados(emp, 1.5, {}, semilla=1)
    assert _por_celda(out) == {(1, 10): 15, (2, 20): 6} and sint == 7
    nuevas = out[~out["identificacion"].isin(emp["identificacion"])]
    assert len(nuevas) == 7 and nuevas["identificacion"].str.startswith("SINT-").all()
    assert out["identificacion"].is_unique
    assert set(emp["identificacion"]) <= set(out["identificacion"])  # las reales siguen todas


def test_el_factor_de_una_finca_reemplaza_al_global():
    emp = _emp({(1, 10): 10, (2, 20): 10})
    out, _ = esc.escalar_empleados(emp, 0.5, {2: 2.0}, semilla=3)
    assert _por_celda(out) == {(1, 10): 5, (2, 20): 20}


def test_es_determinista_y_no_depende_del_orden_de_las_filas():
    emp = _emp({(1, p): 3 for p in range(30)})
    a, _ = esc.escalar_empleados(emp, 0.4, {}, semilla=11)
    b, _ = esc.escalar_empleados(emp.sample(frac=1, random_state=5).reset_index(drop=True), 0.4, {}, semilla=11)
    assert sorted(a["identificacion"]) == sorted(b["identificacion"])
    c, _ = esc.escalar_empleados(emp, 0.4, {}, semilla=12)
    assert sorted(a["identificacion"]) != sorted(c["identificacion"])  # otra semilla, otro redondeo


def test_el_redondeo_aleatorio_conserva_el_total_esperado():
    emp = _emp({(1, p): 1 for p in range(400)})  # 400 celdas de 1 persona
    out, _ = esc.escalar_empleados(emp, 0.3, {}, semilla=2)
    assert 100 <= len(out) <= 140  # esperado 120; ni 0 ni todas por un redondeo fijo


def test_factor_cero_deja_sin_personas():
    out, _ = esc.escalar_empleados(_emp({(1, 10): 5}), 0.0, {}, semilla=1)
    assert out.empty


FILAS = [
    {"finca_cod": 1, "personas": 10, "capacidad": 25, "tarifa": 100.0},  # sobra espacio
    {"finca_cod": 1, "personas": 32, "capacidad": 25, "tarifa": 200.0},  # ya supera los asientos
    {"finca_cod": 2, "personas": 20, "capacidad": 25, "tarifa": 300.0},
]


def test_linea_base_con_factor_uno_es_la_suma_de_tarifas_un_bus_por_fila():
    assert esc.costo_red_escalada(FILAS, lambda cod: 1.0) == 600.0


def test_linea_base_agrega_buses_solo_cuando_el_escalado_pasa_lo_que_ya_cargaba_la_fila():
    # factor 1,2: fila 1: 12 personas -> 1 bus; fila 2: 38,4 -> 38 vs 32 que ya llevaba en 1 bus -> 2 buses;
    # fila 3: 24 -> 1 bus
    assert esc.costo_red_escalada(FILAS, lambda cod: 1.2) == 100 + 2 * 200 + 300


def test_linea_base_baja_nunca_por_debajo_de_un_bus_por_fila():
    assert esc.costo_red_escalada(FILAS, lambda cod: 0.1) == 600.0


def test_linea_base_usa_el_factor_de_la_finca_de_cada_fila():
    assert esc.costo_red_escalada(FILAS, lambda cod: 2.0 if cod == 2 else 1.0) == 100 + 200 + 2 * 300


def test_factor_efectivo_de_la_finca_prefiere_el_propio():
    assert esc.factor_de(5, 0.8, {"5": 1.4}) == 1.4  # las claves JSON llegan como texto
    assert esc.factor_de(6, 0.8, {"5": 1.4}) == 0.8
    with pytest.raises(ValueError):
        esc.factor_de(6, -1, {})


def test_las_sinteticas_heredan_la_jornada_en_ciclo_dentro_de_la_celda():
    emp = _emp({(1, 10): 4}).assign(jornada_id=[7, 7, 8, 8])
    out, sint = esc.escalar_empleados(emp, 1.5, {}, semilla=1)  # +2 sintéticas
    nuevas = out[out["identificacion"].str.startswith("SINT-")].sort_values("identificacion")
    assert sint == 2 and out["jornada_id"].notna().all()
    assert nuevas["jornada_id"].tolist() == [7, 7]  # ciclo sobre las 4 personas ordenadas por identificación
