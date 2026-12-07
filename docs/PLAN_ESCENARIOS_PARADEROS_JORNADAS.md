# Plan: paraderos, clusters de fincas, escenarios y jornadas

Tarea: «Estructurar dentro de la herramienta de optimización de rutas las siguientes observaciones:
1. Posibilidad de incluir paraderos o fusionar. 2. Clusterizar fincas para definir rutas de varios
paraderos a varias fincas. 3. Posibilidad de trabajar bajo diversos escenarios (alto y bajo personal).
4. Considerar las horas extras y diferencias de jornadas para el regreso del personal.»

Estado de la revisión (2026-12-04): se leyó a fondo el simulador, el MILP, `simulacion.py`, config,
modelos, esquema, `importar.py`, ETL (`build_tables`, `load_master`), contrato y la pantalla del
simulador. Seguridad, scripts y el resto del frontend solo por encima. **Los tests no se corrieron**:
el checkout no tenía `venv` ni `datos/`.

## 1. Correcciones (van primero)

| # | Hallazgo | Dónde | Acción |
|---|---|---|---|
| C1 | Cualquier columna nueva rompe `data/app.db`: no hay migraciones y `verificar_esquema` aborta el arranque si falta una columna. Los 4 requerimientos necesitan columnas nuevas. | `app/db/esquema.py` | Antes de todo, Alembic o migraciones idempotentes con `ALTER TABLE`, con copia previa de la base. |
| C2 | `milp_tiempo_limite_s`, `milp_semillas` y `milp_vecinos` están en config pero nadie los lee (hay 60, 200 y 6 fijos). Rompe la regla 5. `tests/web/test_revision.py:344` solo comprueba los valores por defecto. | `optimizador_milp.py:134-143`, `config.py:41-43` | Conectarlos y probar que cambiar el valor cambia el comportamiento. |
| C3 | `max_desvio_metros` (1200 m) no se usaba; se borró de config en la limpieza (BIT-008). | `config.py` | Reintroducirlo con su uso real en la fusión de paraderos (2.1); revisar si 1200 m caminando es razonable. |
| C4 | La deuda de `UMBRAL_METROS`/`UMBRAL_NOMBRE` en `cruce_fincas.py` está desactualizada: el script ya lee `settings.umbral_cruce_*`. | `AGENTS.md:26`, `docs/INFORME_CODIGO.md:229` | Corregir la documentación. |
| C5 | El docstring de `_banco_candidatas` quedó después de `max_km = ...`; Python no lo toma como docstring. | `optimizador_milp.py:28-29` | Moverlo. |
| C6 | El diagnóstico del solver vive en un atributo de función global (`_resolver.diagnostico`): no es seguro con hilos y no se devuelve al llamador. | `optimizador_milp.py:125` | Devolverlo como parte del resultado. |
| C7 | El contrato está atrasado: dice que `corrida_rutas.paraderos` son ids (ahora es snapshot), omite las columnas de snapshot de `corrida_sin_servicio` y menciona `db/semilla.py`, que no existe. `SinServicio` en `models.ts` no declara los nombres y coordenadas que la API ya devuelve. | `CONTRATO_API.md`, `models.ts:19` | Actualizar el contrato primero (regla del proyecto). |
| C8 | `costo_red_actual` es un parámetro fijo del import; con otros escenarios la comparación deja de ser válida. | `simulacion.py:88-103` | Recalcular la línea base por escenario. |
| C9 | El simulador corre dentro de la petición HTTP sin tope de tiempo; varios escenarios o clusters lo multiplican. `_fusionar_mejor` y `_reubicar` recalculan costos y km en cada paso (≈O(n³–n⁴)). | `simulador_rutas.py:147-190`, `routers/simulador.py:29` | Ejecución en segundo plano con estado, o un límite; cachear `km_de` y `costo_de`. |
| C11 | (hallado al hacer C7) En corridas viejas con el paradero ya borrado, la API devuelve `nombre`, `lat` y `lon` en `null`, pero `Parada` en `models.ts` los declara `number`/`string` y `mapa-ruta.ts` hace aritmética con `lat`/`lon`: podría fallar al dibujar. Además la pantalla de «sin servicio» muestra `#id` aunque la API ya trae `paradero_nombre`. | `mapa-ruta.ts:12-13`, `corrida-resultado.ts:94` | Filtrar puntos sin coordenadas en el mapa, tipar los nulos y mostrar el nombre. ≈2 h. |
| C10 | AGENTS.md dice «heurística, no LP» (regla 1) pero el simulador ya usa MILP con HiGHS. | `AGENTS.md` | Aclarar el texto. |

## 2. Requerimientos

### 2.1 Incluir o fusionar paraderos

Hoy el simulador solo usa paraderos con personas (`demanda_por_paradero`). El import crea paraderos
únicos por (nombre, lat, lon), así que un mismo punto físico puede quedar duplicado. Incluir un
paradero nuevo por el CRUD no cambia ninguna simulación.

1. Cambios **por escenario y no destructivos**: tabla `escenario_paraderos` con `accion`
   (`incluir`/`fusionar`), `paradero_id`, `destino_id`, `radio_m`.
2. **Incluir**: paradero candidato (activo, sin personas) que el optimizador puede usar para recoger
   gente de paraderos cercanos.
3. **Fusionar**: reasignar personas al paradero destino con tope de caminata (`max_desvio_metros`).
4. `servicios/paraderos.py`: sugerencias de fusión (grupos a menos de X m) con ahorro estimado en
   costo y minutos.
5. Reporte de metros caminados por persona, para que el ahorro no esconda el costo para el personal.
6. Limpieza de datos: detectar paraderos casi duplicados (< 50 m o mismo nombre normalizado) y
   proponerlos para fusión permanente.
7. Pantalla de edición en el simulador y `POST /api/paraderos/sugerir-fusion`, con auditoría.

Aceptación: una fusión baja o mantiene el costo, nadie camina más del tope y el original queda intacto.

### 2.2 Clusters de fincas y rutas multi-paradero a multi-finca

**Implementado en BIT-018 (2026-12-07).** Diferencias con lo planeado: agrupamiento de enlace completo sin
semilla (es determinista, no usa azar); la ruta sube a todos y luego baja por fincas, así que la capacidad
es contra el total (no hay tramo de menor carga); en vez de extender Clarke-Wright se parte de la solución
por finca y se fusionan rutas de fincas distintas mientras baje el costo (garantiza no subir el costo).
Pendiente: fusionar también con reubicación de paraderos entre fincas, rutas de más de 12 paraderos
(hoy no se fusionan) y el modo MILP multi-finca.

Hoy `simular()` itera por finca y cada ruta termina en una sola. Hay 3 destinos configurados
(YARUMO y dos sectores), aunque el KML tiene más fincas.

1. Clustering de fincas por distancia (k-medoides o jerárquico con distancia máxima), con semilla
   fija. Config: `cluster_radio_km`, `cluster_max_fincas`.
2. Modelo de ruta nuevo: recoge paraderos, visita fincas en un orden y cada persona baja en la suya.
   Cambia dos reglas actuales:
   - el tiempo máximo pasa a ser **por persona** (de su paradero a su finca), no el recorrido completo;
   - la capacidad se verifica en el **tramo de mayor carga**, porque los pasajeros van bajando.
3. Extender Clarke-Wright y el voraz con paradas de descarga; medir contra una finca por ruta
   (línea base).
4. Persistencia: `cluster_id`, lista ordenada de fincas y minutos por persona en `corrida_rutas`;
   actualizar `RutaOut` y `mapa-ruta.ts`.
5. Importar todas las fincas del KML como destinos, no solo las 3 de `destino_kml`.

Aceptación: con un cluster de una finca el resultado es idéntico al actual; con varias, nadie excede
su tiempo y el costo no sube frente a rutas separadas.

### 2.3 Escenarios (personal alto y bajo)

**Decisiones tomadas (2026-12-07, implementado en BIT-016):** modo `factor` únicamente (`lista` queda
diferido); factor máximo 3 (`escenario_factor_max`); un factor > 1 sí se permite y agrega personas sintéticas
avisadas; las clusterizaciones de 2.2 se aplicarán a las fincas del KML (no solo a las 3 actuales).

1. Entidad `Escenario`: nombre, `factor_global`, `factor_por_finca` (JSON), `semilla`, modo
   (`factor`/`lista`), parámetros del simulador y los paraderos de 2.1; referenciado desde
   `Corrida.parametros`.
2. `factor` escala la demanda de forma determinista con la semilla; `lista` toma personas explícitas.
   Un factor > 1 necesita personas sintéticas: decidir si se permite o solo se modela la baja.
3. Línea base por escenario: red actual escalada con `ceil(personas/capacidad)` (C8).
4. API: `POST /api/escenarios`, `POST /api/simulador/ejecutar` con `escenario_id`,
   `GET /api/escenarios/{id}/comparar`.
5. Pantalla: selector de escenario y tabla comparativa (costo, buses, ocupación, minutos, cobertura).
6. En el escenario bajo la ocupación puede ser baja: mostrar `ocupacion_pct` bien visible.

### 2.4 Horas extras y jornadas, y el regreso

**Implementado en BIT-019 (2026-12-07).** Hallazgo: los turnos sí vienen en el maestro, en la hoja
`Asistencia_14-18` (hora de inicio y fin por persona y día; no estaban cargados). Diferencias con lo planeado:
`Persona.jornada_id` y la tabla `Jornada` sí existen, pero las horas extra **no** se guardan en el escenario (se
derivan de la jornada contra `jornada_horas_normales`); el regreso es la ida del grupo de salida invertida (misma
métrica en ambos sentidos). Pendiente: reutilizar un bus entre la ida de un turno y el regreso de otro (fase
opcional), el recargo por hora extra (no hay dato de tarifa) y qué mide la tarifa (viaje, día o mes).

Hoy solo hay ida a la finca y un turno. `Persona` no tiene jornada ni hora de salida. AGENTS.md dice
que el maestro trae turnos 1-4, pero `load_master.py` no los carga como columna: verificar en el
Excel dónde vienen.

1. Tabla `Jornada` (nombre, hora de entrada, hora de salida) y `Persona.jornada_id`; las horas extra
   por jornada o por conjunto de personas se guardan en el escenario.
2. La unidad de simulación pasa a ser (finca o cluster, jornada, sentido). En el regreso se invierte
   el orden: sale de la finca, deja gente en sus paraderos y el tiempo máximo cuenta desde la finca
   hasta cada persona.
3. Quienes salen tarde forman una ruta de regreso aparte, normalmente más chica (posible bus menor).
4. Fase opcional: reutilizar un bus (ida de un turno y regreso de otro); requiere programar
   vehículos por horario.
5. Costo: `TipoBus.costo` hoy es una tarifa fija; hay que saber qué mide (viaje, día o mes) y si hay
   recargo por hora extra. Ese dato no está en los archivos.
6. Indicadores nuevos: costo de ida contra regreso y costo atribuible a horas extra.

## 3. Orden de ejecución

1. **Fase 0**: C1–C10 y correr los tests con el entorno real.
2. **Fase 1**: escenarios (2.3), base de las demás y de menor riesgo.
3. **Fase 2**: paraderos (2.1), apoyados en los escenarios.
4. **Fase 3**: jornadas y regreso (2.4).
5. **Fase 4**: clusters multi-finca (2.2), el cambio más profundo al algoritmo.

Cada fase: actualizar el contrato, tests primero, implementar, revisar y commit. Si se toca el orden
de paradas, correr `evaluar_baseline.py` antes y después (referencia 2026-10-23: 12/14 rutas en el
óptimo, gap medio 0,38 %, máximo 4,38 %).

### Prioridad por esfuerzo (del más rápido al más complejo)

Horas de desarrollo de una persona, incluyendo tests, actualizar el contrato y la entrada en
`docs/BITACORA.md` (≈10 %). Son estimaciones sin datos reales del equipo: se recalibran con las
«horas reales» de la bitácora. Hay que sumarles el tiempo de respuesta a las preguntas abiertas.

| Orden | Ítem | Horas | Depende de |
|---|---|---|---|
| 1 | C5 mover docstring del MILP | 0,5 | — |
| 2 | C10 aclarar regla 1 de AGENTS.md | 0,5 | — |
| 3 | C4 corregir deuda desactualizada en docs | 1 | — |
| 4 | C6 diagnóstico del solver como valor devuelto | 2 | — |
| 5 | C2 conectar parámetros `milp_*` a la config, con tests | 3 | — |
| 6 | C7 actualizar contrato y `models.ts` | 3 | — |
| 7 | C9a cachear `km_de`/`costo_de` en Clarke-Wright | 5 | — |
| 8 | C1 migraciones (Alembic o `ALTER` idempotente) con copia previa | 10 | — |
| 9 | C9b ejecución en segundo plano con estado | 10 | 8 |
| 10 | **2.3 Escenarios** (modelo, factor determinista, línea base C8, API, comparación, UI) | 28 | 8 |
| 11 | **2.1 Paraderos** (incluir/fusionar por escenario, sugerencias, caminata, limpieza, UI; incluye C3) | 36 | 8, 10 |
| 12 | **2.4 Jornadas y regreso** (modelo, viajes ida/regreso, horas extra, indicadores) | 48 | 8, 10, preguntas de tarifa y turnos |
| 12b | 2.4 opcional: reutilizar buses entre turnos | +28 | 12 |
| 13 | **2.2 Clusters multi-finca** (clustering, tiempo por persona, capacidad por tramo, algoritmo, mapa) | 68 | 8, 10; conviene tras 12 |

Totales: correcciones ≈ 35 h; requerimientos ≈ 180 h (≈ 208 h con la opción 12b); en conjunto
≈ 215–245 h, es decir, unas 6 semanas de una persona a tiempo completo. El rango de error es
alto en 12 y 13 (cambian las reglas del modelo, no solo se añaden campos).

## 4. Preguntas abiertas

- ¿Qué mide la tarifa del bus (viaje, día o mes) y hay recargo por hora extra?
- ¿Dónde están los turnos 1-4 en el Excel y qué horarios reales tienen?
- ¿«Alto personal» puede superar la plantilla actual o solo se simula la baja?
- ¿Cuál es la caminata máxima aceptable al fusionar paraderos?
- ¿Qué fincas del KML entran en los clusters?
- ¿Los sectores de YARUMO asociados por nombre son correctos? Sigue pendiente de confirmar.
- Cobertura: el ETL carga solo el 35,8 % de las personas. Hasta que lleguen los paraderos faltantes
  de LAURELES y PAPIROS, cualquier ahorro que se muestre es orientativo.
