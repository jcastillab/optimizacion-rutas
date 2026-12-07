"""Clusters de fincas por distancia: complete-linkage con diámetro máximo y tope de fincas."""

from __future__ import annotations

from app.services.clusters import agrupar_fincas
from app.services.distancia import haversine_km

# ~0,011° de latitud = 1,2 km
P = {1: (4.800, -74.20), 2: (4.805, -74.20), 3: (4.900, -74.20), 4: (4.905, -74.20), 5: (5.500, -74.20)}


def test_agrupa_por_cercania_y_deja_solas_las_lejanas():
    assert agrupar_fincas(P, radio_km=3.0, max_fincas=10) == [[1, 2], [3, 4], [5]]


def test_el_diametro_del_cluster_no_pasa_del_radio_aunque_haya_cadena():
    # 1-2-3 en fila: 1-2 y 2-3 a ~2,2 km, 1-3 a ~4,4 km: con radio 3 no caben los tres juntos
    fila = {1: (4.80, -74.20), 2: (4.82, -74.20), 3: (4.84, -74.20)}
    for c in agrupar_fincas(fila, radio_km=3.0, max_fincas=10):
        assert all(haversine_km(fila[a], fila[b]) <= 3.0 for a in c for b in c)
    assert len(agrupar_fincas(fila, radio_km=3.0, max_fincas=10)) == 2


def test_el_tope_de_fincas_parte_los_clusters_grandes():
    cerca = {i: (4.80 + i * 0.001, -74.20) for i in range(1, 6)}
    cs = agrupar_fincas(cerca, radio_km=5.0, max_fincas=2)
    assert all(len(c) <= 2 for c in cs) and sorted(i for c in cs for i in c) == [1, 2, 3, 4, 5]


def test_es_determinista_y_no_depende_del_orden_de_entrada():
    a = agrupar_fincas(P, 3.0, 10)
    b = agrupar_fincas(dict(reversed(list(P.items()))), 3.0, 10)
    assert a == b


def test_casos_vacios_y_unitarios():
    assert agrupar_fincas({}, 3.0, 4) == []
    assert agrupar_fincas({7: (4.8, -74.2)}, 3.0, 4) == [[7]]
