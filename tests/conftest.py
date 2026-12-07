"""Las pruebas no dependen del mapa vial local: por defecto miden distancia en línea recta.

Las pruebas de carretera (tests/test_carretera.py) activan el modo con un motor falso.
"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.services import carretera


@pytest.fixture(autouse=True)
def _distancia_en_linea_recta(monkeypatch):
    monkeypatch.setattr(settings, "modo_distancia", "haversine")
    carretera.fijar_motor(None)
    yield
    carretera.fijar_motor(None)
