# AGENTS.md - optimizacion rutas

Reconciliación y ordenamiento de las rutas de transporte de personal a las
fincas de Sunshine Bouquet: normaliza los Excel/KML de rutas, paradas y
fincas, estima el orden de visita de cada ruta y genera mapas interactivos y
un reporte de reconciliación.

## Reglas de oro

1. **El orden de visita de las paradas de una ruta existente es una
   heurística TSP de camino abierto, no LP.**
   Vecino más cercano desde varios inicios + 2-opt y Or-opt, sobre los **minutos de viaje**
   (métrica `d` del optimizador; calles o línea recta, `app/services/orden_paradas.py`). Cualquier cambio al algoritmo se mide
   contra el baseline (regla 2). Es independiente del simulador de rutas
   nuevas, que sí tiene una variante MILP opcional (`optimizador_milp.py`,
   `highspy`/HiGHS directo; `pulp` ya no está) y su heurística por defecto.
2. **Baseline obligatorio para tocar el orden de paradas**: orden original del
   archivo fuente y óptimo exacto en rutas chicas; gap % contra el óptimo en la
   misma métrica que optimiza la heurística (minutos, `total_d`); los km reales
   (`distancia_km`) se reportan aparte (skill `protocolo-matematico`, sección
   optimización combinatoria).
3. **La distancia se calcula solo en `app/services/distancia.py`.** Dos modos
   (`modo_distancia` en config): `carretera` (por defecto; calles reales con el
   motor local Valhalla sobre OpenStreetMap, `app/services/carretera.py`) y
   `haversine` (línea recta, también el respaldo si no hay mapa vial). El
   optimizador usa `metrica(velocidad).d()`, que en carretera son los minutos del
   motor expresados en km a la velocidad configurada; los km reales salen de
   `.km()`. Ningún otro módulo calcula distancias entre paraderos.
4. **El orden de visita no puede leer el orden real ejecutado** (los datos
   fuente no lo traen; si algún día lo traen, es "leakage": va como columna de
   evaluación, nunca como insumo del optimizador).
5. **Todo parámetro vive en `app/core/config.py`**, nunca hardcodeado.
   Toda opción de config debe tener un uso real: sin uso, se borra y se
   reintroduce junto con el código que la lea.
6. **FESTIVO sale solo del archivo de posiciones y no usa `ALIAS_RUTAS`**
   (el alias es para cruzar LABORAL con el maestro y buscar coordenadas). La
   fuente repite el mismo conjunto de paradas en varias rutas FDS de un
   municipio (FACATATIVA R1-R3, MADRID R1-R3, ROSAL R1-R5): se conservan
   separadas, el reporte de reconciliación las lista y `evaluar_baseline.py`
   las cuenta una vez (distancia original = promedio del grupo).
   La variante FESTIVO `FUNZA, MSOQUERA(R1)` (31 paradas) está oculta en
   `rutas_festivo_ocultas` (config): no se sabe a qué ruta corresponde ni
   tiene tarifa. Sus filas siguen dando coordenadas a FUNZA(R1) LABORAL.
   Al confirmar la ruta: la tarifa va en el Excel como `<RUTA> FDS` con
   `tipo_tarifa = FESTIVOS` (como FACATATIVA(R1) FDS), y el nombre debe
   coincidir con el de las paradas (el alias `MSOQUERA` está en normalize.py).
7. **Los insumos crudos (`datos/`, Excel/KML) no se editan a mano ni se
   versionan** y ningún script escribe en `datos/`. `data/` tampoco se versiona
   y casi todo es salida regenerable, con tres excepciones que NO se regeneran:
   `data/app.db` (usuarios, auditoría y corridas: se respalda, no se borra),
   `data/cobertura/` (análisis hecho a mano) y `data/demo/` (material local de
   presentaciones). Los datos contienen cédulas y nombres: nunca se suben a git
   (`.gitignore` cubre `datos/`, `data/`, `*.xlsx`, `*.kml`, `*.zip`, `*.db`).
8. **Toda mejora o modificación deja una entrada en `docs/BITACORA.md`**
   (plantilla al inicio del archivo): qué se hizo, por qué (y alternativas
   descartadas), archivos tocados, impacto (datos, contrato, esquema),
   verificación, horas estimadas vs. reales, pendientes y commit. La entrada
   va en el mismo commit que el cambio; sin entrada no se da por terminada la
   tarea. Numeración correlativa BIT-NNN, la más reciente arriba. Si el cambio
   toca la API o el esquema, se actualiza antes `docs/CONTRATO_API.md`.
9. **Todo cambio de columnas o tablas lleva una migración** en
   `app/db/migraciones.py` (versión consecutiva, SQL explícito, prueba que
   parte de una base en la versión anterior con datos). La app aplica las
   pendientes al arrancar, con copia previa de la base; sin migración, un
   `data/app.db` existente deja de arrancar.

## Qué es realmente el núcleo

- `app/etl/` lee el maestro (`info de rutas a 19-09-2026.xlsx`) y las
  posiciones (`rutas y paradas con posicion.xlsx`), normaliza nombres, cruza
  rutas/paradas y exporta `data/processed/*.csv` + `data/reporte_reconciliacion.md`.
- `app/services/recorrido.py`: por variante de ruta, excluye paradas sin
  coordenada o atípicas (> `umbral_atipico_km` = 30 km de la mediana), ordena
  con `ordenar_paradas` y suma la distancia.
- `scripts/cruce_fincas.py`: cruza paradas con las fincas del KML por
  distancia (300 m) y similitud de nombre (0.85).
- `app/services/simulador_rutas.py`: arma rutas nuevas que recogen personas en
  paraderos existentes y terminan en la finca (Nivel2, punto del KML según
  `destino_kml` en config). `simular(metodo="heuristica")` corre dos
  construcciones y deja la más barata por finca: Clarke-Wright + reubicación y
  voraz con tope de capacidad (el tope cambia mucho el costo: evita buses con
  asientos vacíos). `metodo="milp"` (`optimizador_milp.py`, partición de
  conjuntos sobre un banco de rutas con HiGHS) tarda minutos y es óptimo solo
  sobre el banco (y en la corrida de 2026-12-07 ni siquiera llegó a probarlo:
  gap 3,3 % a 300 s): úsalo desde `scripts/comparar_metodos.py`, no desde la web.
  Cada ruta debe caber en `velocidad_bus_kmh` × `tiempo_max_viaje_min` incluido
  el tramo final, medido en minutos de viaje (métrica `d`; en línea recta, km). `tiempo_parada_min` (config, 1,5 por defecto: supuesto) suma minutos de
  detención por paradero; en carretera `velocidad_bus_kmh` no cambia qué rutas caben (solo la escala).
  Cada ruta sale con su orden exacto hacia la finca (Held-Karp, hasta 12
  paraderos; las construcciones usan el orden de concatenación como cota superior
  para decidir factibilidad). Elige bus y cantidad por costo mínimo. Costo de bus =
  mediana REGULAR por tipo. Variante opcional `costo_minuto_persona` (config, 0 por
  defecto): suma COP por minuto-persona de viaje desde cada paradero hasta la finca.
  Paraderos a más de 25 km de la finca salen como sin
  servicio. Los sectores de YARUMO se asociaron a sus puntos del KML por nombre:
  confirmar.
- **Jornadas y regreso** (`app/services/jornadas.py`, tabla `jornadas`, `sentido` y `jornadas` en el simulador): la
  jornada de cada persona sale de la hoja `Asistencia_14-18` del maestro (la más frecuente de la semana). La ida agrupa
  por hora de entrada y el regreso por hora de salida; el regreso es la ida invertida. Horas extra = lo que pasa de
  `jornada_horas_normales`; no hay recargo de tarifa (dato no disponible). `jornada_espera_max_min` junta horas cercanas.
- **Clusters de fincas** (`app/services/clusters.py`, `GET /api/clusters`, `agrupar_fincas` en el simulador):
  fincas a menos de `cluster_radio_km` (diámetro, hasta `cluster_max_fincas`) pueden compartir ruta; cada persona
  baja en su finca y el tiempo máximo cuenta por persona. Se parte de la solución por finca y solo se fusiona
  si baja el costo. Solo 3 fincas del KML tienen personas (YARUMO y sus dos sectores, a ~1 km entre sí).
- **Escenarios** (`app/services/escenarios.py`, `/api/escenarios`): factor global y por finca que escala la
  demanda del simulador de forma determinista (semilla) y la línea base de la red actual (C8). Factor > 1 =
  personas sintéticas `SINT-…` (avisadas). Cada corrida guarda el snapshot del escenario.
- **App web** (contrato en `docs/CONTRATO_API.md`, manda sobre el código):
  backend FastAPI + SQLite (`app/api`, `app/db`, `app/schemas`, `app/repository`,
  `app/core/{seguridad,errores,logging_config}.py`) y frontend Angular en
  `frontend/` (proyecto `transporte`). Sesión por cookie `HttpOnly` con token
  revocable (solo se guarda su SHA-256), roles `admin`/`lector`, auditoría
  automática de crear/editar/borrar en la tabla `eventos`, logs JSON rotativos
  en `logs/app.log`, errores con formato único y `request_id`. No hay usuario
  por defecto: el primer admin se crea con `scripts/crear_admin.py`.
  `app/services/importar.py` carga fincas, paraderos, personas y tipos de bus
  desde el ETL (idempotente) y `app/services/simulacion.py` corre el simulador
  sobre la base y guarda la corrida; la pantalla la pide como trabajo en segundo plano
  (`app/services/trabajos.py`, `POST /api/simulador/trabajos`) y consulta su estado.
- **Límites de los datos (leer antes de citar un ahorro):**
  1. **Cobertura:** el ETL carga 1.052 de 1.258 filas del maestro (973 de 1.160
     personas, 83,9 %). 473 filas cruzan por ruta; 579 se recuperan por municipio +
     nombre de paradero (`cruce_por_municipio`: la ruta del maestro, p. ej. FACA2, no
     está en `Rutas_y_Paradas` pero su paradero sí existe en otra ruta del mismo
     municipio, y ningún nombre tiene dos coordenadas). Quedan 206 filas: las rutas
     de SUBA y LA PU no tienen paraderos en el catálogo y hay ~18 nombres sin
     coincidencia (PANADERIA SANTANDER, PARQUE BERLIN...). **Las tarifas solo cubren
     a las 412-415 personas con ruta propia:** con más personas simuladas no hay
     comparación con la red actual (`diferencia_pct` = null).
  2. **Red actual:** `costo_red_actual` = suma de 18 tarifas REGULAR suponiendo
     un bus por fila. Seis rutas tienen más personas que asientos (p. ej.
     FACATATIVA(R1) 32 vs 25), así que podrían ser varios buses por ruta: con
     `ceil(personas/capacidad)` costaría ~8,99 M, no 6,60 M. La diferencia es
     orientativa, no un ahorro.
  3. **Duplicados:** 58 filas repiten identificación (54 personas, 18 con
     paraderos distintos). `regla_duplicados` ("ultima"/"primera") cambia el
     costo hasta 5,4 %. Hay que decidir cómo contar personas con varias asignaciones.
  4. Un solo turno; el maestro trae turnos 1-4 que no se modelan.

## Estructura

```text
app/core/             config (env TRANSPORTE_*), seguridad, errores, logs
app/etl/             Excel -> tablas normalizadas -> CSV + reporte
app/services/        distancia, orden de paradas, recorrido, simulador, importar
app/api/ db/ ...     API FastAPI, modelos SQLAlchemy, migraciones, schemas, repositorios
frontend/            Angular (standalone, sin librerías de UI)
docs/                CONTRATO_API.md
scripts/             CLIs: run_etl, build_map, mapa_rutas, cruce_fincas, simular_rutas,
                     comparar_metodos, evaluar_baseline, crear_admin, iniciar_app
tests/               pytest (tests/web = API con base SQLite temporal)
datos/               Insumos crudos, no versionado: maestro y posiciones (.xlsx), fincas
                     (.kml), osm/ (extracto de OpenStreetMap, .pbf) y orden_paradas.xlsx (plantilla para anotar el orden real
                     de paradas; solo para evaluar, regla 4)
data/                No versionado. Regenerable: processed/ (run_etl), reporte_reconciliacion.md,
                     simulador/, cruce/ (cruce_fincas), mapa_rutas.html (build_map),
                     mapa_rutas_excel.html y mapa_ruta_ejemplo.html (mapa_rutas),
                     valhalla/ (mapa vial: construir_mapa_vial) y cache/ (distancias por carretera).
                     No regenerable: app.db, cobertura/, demo/
manual/              Manuales para personas (skill estilo-documentacion)
```

## Entorno y comandos

```powershell
# Entorno: venv (Python 3.14)
.\venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt

# Tests (también los corre el hook al terminar cada turno):
.\venv\Scripts\python.exe -m pytest -q

# ETL: datos/*.xlsx -> data/processed/*.csv + data/reporte_reconciliacion.md
.\venv\Scripts\python.exe scripts\run_etl.py

# Mapa vial local para distancias por carretera (una vez; ~335 MB de descarga con --descargar,
# ~450 MB de mapas en data/valhalla/). Sin él la app usa línea recta y lo avisa en cada corrida:
.\venv\Scripts\python.exe scripts\construir_mapa_vial.py [--descargar]

# Mapa interactivo de recorridos: data/processed -> data/mapa_rutas.html
.\venv\Scripts\python.exe scripts\build_map.py

# Heurística vs. orden original y óptimo exacto (gap %) por variante:
.\venv\Scripts\python.exe scripts\evaluar_baseline.py [--csv tabla.csv]

# Simulador: rutas nuevas con paraderos existentes, bus y cantidad por ruta
# (velocidad y tiempo máximo en config; salida en data/simulador/):
.\venv\Scripts\python.exe scripts\simular_rutas.py

# App web: crear el primer admin (pide la clave), construir el frontend e iniciar
# en http://127.0.0.1:8000 (API en /api, Swagger en /api/docs):
.\venv\Scripts\python.exe scripts\crear_admin.py <usuario>
cd frontend; npm install; npm run build; cd ..
.\venv\Scripts\python.exe scripts\iniciar_app.py
# Atajo de uso diario: iniciar.bat (raíz) reconstruye el frontend, inicia con recarga del
# backend (--recargar) y abre el navegador (--abrir)
# Desarrollo del frontend con recarga (proxy de /api al backend): cd frontend; npm start

# Mapa de rutas y fincas del KML (orden de aparición en el Excel) -> data/mapa_rutas_excel.html:
.\venv\Scripts\python.exe scripts\mapa_rutas.py [--ruta "ESC FACA(PAPIROS)"]  # nombre exacto: "PAPIROS" coincide con varias
```

## Cómo validar un cambio

1. `pytest -q` verde.
2. Si tocaste ETL o servicios: `run_etl.py` y `build_map.py` corren sin error
   y `data/mapa_rutas.html` abre con todas las rutas.
3. Si tocaste el orden de paradas: corre `scripts\evaluar_baseline.py` antes y
   después y reporta el gap medio/máximo y las rutas en el óptimo. Referencia
   2026-12-07 con Or-opt y varios inicios y criterio de minutos: 14/14 rutas en el
   óptimo, gap 0 %, en línea recta (`TRANSPORTE_MODO_DISTANCIA=haversine`) y por carretera.
   Con el criterio anterior (km), esas mismas 14 rutas medidas en minutos daban gap medio
   0,64 % y máximo 3,72 %. Antes (solo 2-opt):
   recta 12/14, medio 0,38 %, máximo 4,38 %; carretera 12/14, medio 1,08 %, máximo
   14,47 %. El óptimo exacto solo existe hasta 12 paradas; las rutas de 13 a 44 no se
   pueden verificar así (ver BIT-015).

## Cómo se trabaja aquí

Con el plugin `equipo`: `/desarrollar <tarea>` (tests primero, revisión,
commit), `/documentar` para manuales, `/revisar-rigor-matematico` para
auditar. Commits semánticos en español.

Equipo de agentes del proyecto (`.claude/agents/`, versionado):

- `optimizador-rutas`: cambios en orden de paradas, distancia, simulador, jornadas y clusters; mide contra el baseline.
- `rigor-numerico`: auditoría contra `docs/PROTOCOLO_MATEMATICO.md` (solo lee).
- `escritor-tests`: pruebas pytest antes de implementar (fallan por la razón correcta).
- `backend-fastapi`: API, migraciones y auditoría según `docs/CONTRATO_API.md`.
- `frontend-angular`: `frontend/` según el contrato.
- `auditor-datos`: privacidad, versionado y seguridad de la app (solo lee).

Protocolo matemático del proyecto: `docs/PROTOCOLO_MATEMATICO.md`. Es la aplicación de
`equipo:protocolo-matematico` a este repositorio; las reglas de oro de arriba mandan sobre él.
