from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # Toda variable de entorno lleva el prefijo TRANSPORTE_ (p. ej. TRANSPORTE_DB_URL).
    model_config = SettingsConfigDict(env_prefix="TRANSPORTE_")

    # --- App web (ver docs/CONTRATO_API.md) ---
    version: str = "1.0.0"
    db_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'app.db').as_posix()}"
    logs_dir: Path = PROJECT_ROOT / "logs"
    db_espera_ms: int = 5000  # busy_timeout de SQLite ante escrituras simultáneas
    sesion_horas: int = 12
    # Bloqueo de login por nombre (exista o no el usuario): tras ``max_intentos`` fallos seguidos
    # espera ``bloqueo_min`` minutos, luego el doble, el doble... hasta ``bloqueo_max_min``.
    # Corto a propósito: un tercero que falle a propósito solo retrasa al usuario unos minutos.
    max_intentos: int = 5
    bloqueo_min: int = 1
    bloqueo_max_min: int = 15
    intentos_olvido_min: int = 60  # sin fallos durante este tiempo el contador y el nivel se reinician
    # Límite por IP (en memoria, ventana deslizante): fallos de login permitidos por ventana.
    ip_max_registradas: int = 10_000  # tope de IP recordadas en memoria
    ip_max_fallos: int = 20
    ip_ventana_min: int = 10
    clave_min_largo: int = 10
    puerto: int = 8000  # scripts/iniciar_app.py
    # Paginación de las listas y límites de los parámetros del simulador (422 si se exceden).
    por_pagina_defecto: int = 50
    por_pagina_max: int = 200
    pagina_max: int = 1_000_000
    velocidad_max_kmh: float = 150.0
    tiempo_max_limite_min: float = 600.0
    # Escenarios (app/services/escenarios.py): factor máximo de personal sobre el actual (422 si se excede).
    escenario_factor_max: float = 3.0
    # Clusters de fincas (app/services/clusters.py): diámetro máximo en km y fincas por cluster. Solo las
    # fincas de un mismo cluster pueden compartir ruta cuando el simulador se pide con agrupar_fincas.
    cluster_radio_km: float = 3.0
    cluster_max_fincas: int = 4
    # Jornadas (app/services/jornadas.py): horas de una jornada que no cuentan como extra.
    jornada_horas_normales: float = 8.0
    # Minutos que una persona puede esperar para compartir bus con quien entra/sale a otra hora (0 = solo la misma hora).
    jornada_espera_max_min: int = 0
    # Importación: qué fila de una identificación repetida se conserva.
    regla_duplicados: Literal["ultima", "primera"] = "ultima"
    # Distancia (app/services/distancia.py y carretera.py). "carretera" usa el motor Valhalla local sobre
    # el mapa de OpenStreetMap (scripts/construir_mapa_vial.py); sin motor cae a línea recta y lo avisa.
    modo_distancia: Literal["haversine", "carretera"] = "carretera"
    valhalla_config: Path = PROJECT_ROOT / "data" / "valhalla" / "valhalla.json"
    carretera_perfil: str = "bus"  # costing de Valhalla: bus | auto | truck
    carretera_cache: Path = PROJECT_ROOT / "data" / "cache" / "carretera.db"  # regenerable
    # Multiplica los minutos del motor (1 = tal cual). Calibrar con tiempos reales de los buses.
    carretera_factor_tiempo: float = 1.0
    # Minutos que el bus se detiene en cada paradero a recoger gente. Se suma a cada tramo entre puntos
    # distintos, así que una ruta de n paraderos suma n × este valor (app/services/distancia.py). SUPUESTO sin
    # medir: ~30 s de detención + ~6 personas por paradero × ~10 s cada una. Calibrar cronometrando una ruta real.
    tiempo_parada_min: float = 1.5
    # Personas del maestro cuya ruta no está en el catálogo (FACA2, MADRID4...): se cruzan con el paradero del
    # mismo nombre en el mismo municipio (prefijo de letras de la ruta). Apagar = solo cruce por ruta y nombre.
    cruce_por_municipio: bool = True
    cruce_municipio_letras: int = 4
    carretera_radio_m: int = 300  # radio para ajustar un punto a la calle más cercana
    carretera_bloque: int = 40  # puntos por lado en cada llamada de matriz (límite del motor)
    # Optimizador MILP/heurístico (lo lee app/services/optimizador_milp.py).
    milp_tiempo_limite_s: int = 60
    milp_semillas: int = 200
    milp_vecinos: int = 6
    # Swagger/OpenAPI apagados por defecto; TRANSPORTE_DOCS=1 los activa (desarrollo).
    docs: bool = False
    # Hosts aceptados en la cabecera Host (anti DNS rebinding); añade los tuyos si publicas la app.
    hosts_permitidos: list[str] = ["localhost", "127.0.0.1", "[::1]"]
    # Orígenes extra aceptados en escrituras (además del propio servidor): ng serve en desarrollo.
    origenes_permitidos: list[str] = ["http://localhost:4200", "http://127.0.0.1:4200"]
    # Servidores de teselas del mapa (fondo de terreno/satélite/calles): el CSP deja cargar imágenes solo
    # de aquí. Deben coincidir con las capas de frontend/src/app/shared/mapa-ruta.ts.
    mapa_tiles_hosts: list[str] = ["https://*.tile.opentopomap.org", "https://server.arcgisonline.com",
                                   "https://*.tile.openstreetmap.org"]
    frontend_dist: Path = PROJECT_ROOT / "frontend" / "dist" / "transporte" / "browser"

    datos_dir: Path = PROJECT_ROOT / "datos"
    maestro_file: Path = datos_dir / "info de rutas a 19-09-2026.xlsx"
    posiciones_file: Path = datos_dir / "rutas y paradas con posicion.xlsx"
    kml_file: Path = datos_dir / "fincas_sunshine.kml"

    processed_dir: Path = PROJECT_ROOT / "data" / "processed"
    reconciliation_report: Path = PROJECT_ROOT / "data" / "reporte_reconciliacion.md"

    # Distancia (km) a la mediana de la ruta a partir de la cual una parada se
    # considera coordenada atípica (error de captura) y se excluye del recorrido.
    umbral_atipico_km: float = 30.0

    # Máximo de paradas para calcular el óptimo exacto (Held-Karp, O(n²·2ⁿ))
    # al medir la heurística contra el baseline. 12 paradas ≈ 600 mil pasos.
    max_paradas_optimo_exacto: int = 12
    # Orden de paradas (app/services/orden_paradas.py): inicios probados (los más alejados del centroide).
    orden_inicios_max: int = 8
    # Secuencia exacta de paradas de una ruta que termina en la finca (orden_hacia_destino): Held-Karp, O(n²·2ⁿ).
    max_paradas_secuencia_exacta: int = 12

    # Gap (%) por debajo del cual se cuenta que la heurística llegó al óptimo
    # (absorbe el ruido de punto flotante al sumar tramos en otro orden).
    tolerancia_gap_pct: float = 1e-6

    # Simulador de rutas nuevas: velocidad media del bus y tiempo máximo que una
    # persona puede pasar en el bus (confirmados por el usuario).
    velocidad_bus_kmh: float = 25.0
    tiempo_max_viaje_min: float = 60.0
    # Variante con tiempo de viaje en el costo (simulador_rutas._Evaluador): COP por minuto-persona, es decir,
    # cada pasajero cuenta los minutos desde su paradero hasta la finca. 0 = solo costo de buses (modelo original).
    costo_minuto_persona: float = 0.0

    # Fincas de destino: nombre en fincas.csv (Nivel2) -> clave del punto en el KML.
    # Los sectores se asociaron por nombre; confirmar antes de costear.
    destino_kml: dict[str, str] = {
        "YARUMO": "YARUMO",
        "YARUMO SECTOR LOS LAURELES": "LAURELES",
        "YARUMO SECTOR PAPIROS": "PAPIROS",
    }

    # Cruce parada↔finca (scripts/cruce_fincas.py): distancia máxima en metros y
    # similitud mínima de nombre (difflib) para aceptar una coincidencia.
    umbral_cruce_metros: float = 300.0
    umbral_cruce_nombre: float = 0.85

    # Rutas FDS cuya variante FESTIVO se oculta de las salidas hasta confirmar su
    # tarifa y su nombre. Sus filas siguen dando coordenadas a las paradas LABORAL.
    rutas_festivo_ocultas: list[str] = ["FUNZA, MSOQUERA(R1)"]

    # Decimales (6 ≈ 0,1 m) con que se comparan coordenadas para detectar
    # variantes con las mismas paradas (la fuente repite rutas FDS).
    decimales_coordenada: int = 6

    # Laboratorio de simulación (app/services/laboratorio.py): escenario SINTÉTICO generado con semilla, sin datos
    # reales. Buses y tarifas son de ejemplo, no las tarifas reales del maestro. Distancias en línea recta.
    laboratorio_buses: list[dict[str, str | int | float]] = [
        {"tipo": "Buseta", "capacidad": 19, "costo": 60_000},
        {"tipo": "Microbús", "capacidad": 25, "costo": 75_000},
        {"tipo": "Bus", "capacidad": 40, "costo": 120_000},
    ]
    # (lat, lon) de referencia: punto neutro en el mar (0, 0), sin relación con la operación; el escenario sintético
    # no debe parecer un mapa de la operación real.
    # Centro de la zona sintética: el área de operación, para que el mapa de fondo muestre el escenario en su
    # lugar. Los puntos son aleatorios con semilla; no son coordenadas de la base (ver BIT-024 para el
    # punto neutro que se usó antes y por qué se revirtió).
    laboratorio_zona_centro: tuple[float, float] = (4.80, -74.20)
    laboratorio_zona_radio_km: float = 6.0  # radio donde caen fincas, paraderos y residencias
    # Límites de tamaño del escenario (el módulo rechaza lo que los exceda; la API responde 422).
    laboratorio_max_fincas: int = 4
    laboratorio_max_paraderos: int = 60
    laboratorio_max_personas: int = 400
    laboratorio_max_valores_barrido: int = 12
    # Tope de cómputo por petición. Se comprueba ENTRE etapas (antes y después de cada simulación), no interrumpe
    # una llamada en curso: una etapa larga puede terminar tras el tope y la API responde 503 solo al comprobar.
    laboratorio_tiempo_max_s: float = 20.0
    # Diferencia de costo (COP) por debajo de la cual dos valores del barrido se consideran iguales (tendencia).
    laboratorio_tolerancia_costo_cop: float = 0.01
    # Rango y paso de la curva de minutos de viaje frente a distancia.
    laboratorio_curva_km_max: float = 20.0
    laboratorio_curva_paso_km: float = 0.5
    # Límites y valores por defecto del cuerpo de POST /api/laboratorio/ejecutar (422 si se exceden).
    laboratorio_semilla_max: int = 999_999
    laboratorio_semilla_defecto: int = 7
    laboratorio_n_fincas_defecto: int = 3
    laboratorio_n_paraderos_defecto: int = 12
    laboratorio_n_personas_defecto: int = 60
    laboratorio_radio_cluster_max_km: float = 20.0
    laboratorio_radio_max_m: float = 2000.0  # tope de radio_fusion_m y radio_cobertura_m
    laboratorio_radio_cobertura_min_m: float = 50.0
    laboratorio_radio_fusion_defecto_m: float = 300.0
    laboratorio_radio_cobertura_defecto_m: float = 300.0
    laboratorio_k_nuevos_max: int = 20
    laboratorio_k_nuevos_defecto: int = 3
    # Costo por minuto-persona del cuerpo de POST /api/laboratorio/ejecutar (COP): es un valor de la petición, no la
    # config del servidor. Por defecto 0 (solo buses), como el modelo original.
    laboratorio_costo_minuto_persona_defecto: float = 0.0
    laboratorio_costo_minuto_persona_max: float = 10000.0


settings = Settings()
