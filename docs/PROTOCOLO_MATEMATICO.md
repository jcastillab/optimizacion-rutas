# Protocolo de rigor matemático — optimización de rutas

Aplicación al proyecto de la checklist compartida `equipo:protocolo-matematico`, en su
sección **optimización combinatoria**. Las reglas de oro viven en `AGENTS.md`; este
documento dice cómo se verifican y qué se exige a cada cambio que toque un optimizador o
una cifra que se va a citar. Lo usa el subagente `.claude/agents/rigor-numerico.md`
(auditoría) y el `.claude/agents/optimizador-rutas.md` (cambios).

## Qué se optimiza y qué no

| Componente | Tipo | Dónde | Métrica que optimiza |
|---|---|---|---|
| Orden de paradas de una ruta existente | TSP de camino abierto (heurística) | `app/services/orden_paradas.py` | minutos de viaje (`total_d`, métrica `d`) |
| Rutas nuevas con paraderos existentes | Partición / ruteo (Clarke-Wright, voraz, MILP opcional) | `app/services/simulador_rutas.py`, `optimizador_milp.py` | costo COP (buses + `costo_minuto_persona` si aplica) |
| Orden exacto hacia la finca | TSP exacto, Held-Karp, hasta 12 paraderos | `simulador_rutas.py` | minutos de viaje |
| Jornadas y regreso | Simulación por (hora, sentido) | `app/services/jornadas.py` | igual que el simulador |
| Clusters de fincas | Fusión voraz, solo si baja el costo | `app/services/clusters.py` | igual que el simulador |

Los km reales (`distancia_km`, `.km()`) se reportan **aparte**. Nunca se optimiza ni se
compara un gap en km cuando el criterio es minutos.

## Las seis verificaciones

### 1. Baseline

- **Orden de paradas:** (a) orden original del archivo fuente y (b) óptimo exacto Held-Karp
  en rutas de hasta 12 paradas. Se reporta gap % = (heurística − óptimo) / óptimo sobre
  `total_d` (minutos). Herramienta: `scripts/evaluar_baseline.py` (antes y después de
  cualquier cambio).
- **Simulador:** la heurística por defecto se compara con el MILP sobre el mismo banco de
  rutas (`scripts/comparar_metodos.py`) y se reporta el gap del MILP a su cota. La red
  actual (`costo_red_actual`) es referencia **orientativa**: suma tarifas REGULAR con un bus
  por fila, y `AGENTS.md` documenta que eso subestima seis rutas con más personas que
  asientos. No se cita como ahorro sin esa salvedad.
- **Jornadas:** el baseline de la ida es la ida sin jornadas; el de regreso, la ida invertida.

### 2. Anti-leakage

- El orden visitado **no lee el orden real ejecutado** (regla 4 de `AGENTS.md`). Los datos
  fuente no lo traen; si llega a traerlo, va solo como columna de evaluación.
- Las distancias salen solo de `app/services/distancia.py` (regla 3). Ningún otro módulo
  calcula distancias entre paraderos: un cambio que lo haga es un hallazgo.
- Las jornadas se toman de la hoja `Asistencia_14-18`, nunca de las horas de la ruta real.

### 3. Métrica única y declarada

- Orden de paradas: minutos (`total_d`). Simulador: costo COP. Restricciones de factibilidad:
  `velocidad_bus_kmh` × `tiempo_max_viaje_min` en minutos de viaje, incluido el tramo final.
- Un cambio de métrica exige justificarlo por escrito en `docs/BITACORA.md` y rehacer el
  baseline con la nueva métrica. No se cambia de métrica para mejorar un número.
- Modos de distancia: `carretera` (por defecto, Valhalla sobre OpenStreetMap) y `haversine`.
  Todo número citado indica en qué modo se obtuvo.

### 4. Reproducibilidad

- Todo parámetro en `app/core/config.py` (regla 5). Ningún número mágico en el algoritmo.
- Aleatoriedad fija: HiGHS con `random_seed = 0`; las heurísticas son deterministas
  (inicios fijos). Un cambio que introduzca aleatoriedad debe fijar la semilla en config.
- Entorno: `requirements.txt` y `requirements-dev.txt`, Python 3.14 en `venv/`.
- Límite de tiempo de los solvers declarado en config (`milp_tiempo_limite_s` u
  equivalente); un resultado con gap de solver se reporta con su gap, no como óptimo.

### 5. Tests numéricos

Mínimo exigido para cualquier cambio en optimización (pytest, `tests/`):

- **Factibilidad:** el orden es una permutación válida; cada ruta cumple tiempo máximo y
  capacidad; ninguna persona queda sin asignar salvo las marcadas como sin servicio
  (> 25 km de la finca).
- **Heurística ≤ baseline trivial** (orden original) en todas las instancias de prueba.
- **Heurística ≥ óptimo exacto** en instancias chicas (≤ 12 paradas).
- **Smoke E2E** sobre datos reales o su fixture: `tests/test_smoke_pipeline.py`,
  `tests/test_baseline_orden.py`, `tests/test_simulador_rutas.py`.
- **Invariantes de la distancia:** simetría y desigualdad triangular donde aplique; modo
  `haversine` como respaldo cuando no hay mapa vial.

Comando: `.\venv\Scripts\python.exe -m pytest -q`. Debe quedar verde antes de dar un cambio
por terminado.

### 6. Trazabilidad

- `data/` es salida regenerable; `datos/` nunca se escribe (regla 7). Los insumos no se
  editan a mano.
- Las corridas de la app se guardan en `data/app.db` con su snapshot de escenario; no se
  borran.
- Cada cifra citada en la bitácora indica: comando, modo de distancia, fecha de los datos y
  commit (regla 8).

## Límites de los datos que deben acompañar cualquier cifra

Tomados de `AGENTS.md` ("Límites de los datos"). Una cifra que los ignore no se cita como
ahorro:

1. Cobertura: solo 473 de 1.258 filas del maestro se cargan (35,8 % de las personas).
2. Red actual: asume un bus por fila; hay rutas con más personas que asientos.
3. Duplicados: 58 filas repiten identificación; `regla_duplicados` cambia el costo hasta 5,4 %.
4. Un solo turno; el maestro trae turnos 1-4 que no se modelan.
5. Jornada: la más frecuente de una semana; 31 personas sin jornada.

## Criterio de referencia (2026-12-07)

Orden de paradas con Or-opt, 2-opt y varios inicios, criterio de minutos: 14/14 rutas en el
óptimo, gap 0 %, en línea recta y por carretera. Cualquier cambio posterior se compara con
esta referencia. Las rutas de 13 a 44 paradas no tienen óptimo exacto verificable (BIT-015).

## Cómo se aplica

- Cambio que toca orden de paradas, distancia o simulador: `evaluar_baseline.py` antes y
  después, tests de la sección 5, entrada en la bitácora con la tabla de gap.
- Auditoría: `/revisar-rigor-matematico` o el subagente `rigor-numerico`. Reporta cumple /
  no cumple / no aplica por punto, con archivo y línea.
