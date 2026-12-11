# Contrato de la aplicación web (backend ↔ frontend)

Fuente única para backend (FastAPI + SQLite) y frontend (Angular). Si algo cambia,
se cambia aquí primero.

## Arquitectura

```text
app/                   Backend Python (paquete existente)
  core/                config.py, logging_config.py, errores.py, seguridad.py, seguridad_http.py,
                       limitador.py (límite de login por IP, en memoria)
  db/                  base.py (engine/sesión), modelos.py, migraciones.py (versión del esquema),
                       esquema.py (verifica que la base coincida con los modelos)
  schemas/             pydantic: entrada/salida por recurso
  repository/          acceso a datos por recurso (auditoria, corridas, intentos, usuarios, base)
  api/                 main.py (create_app), deps.py, crud.py (fábrica de CRUD), routers/*.py
  services/            simulador_rutas.py (heurística), optimizador_milp.py (variante MILP),
                       simulacion.py (adapta DB -> simulador), importar.py (ETL -> base),
                       orden_paradas.py, recorrido.py, baseline_orden.py, distancia.py
frontend/              Angular (standalone components, signals)
data/app.db            SQLite (no versionado)   logs/app.log   Logs en JSON por línea
```

- API bajo `/api`. El backend sirve el build de Angular en `/` si existe.
- Dev: `ng serve` con proxy `/api` → `http://127.0.0.1:8000`.
- Zona horaria: fechas en UTC ISO-8601 (`2026-10-26T14:03:00Z`).

## Autenticación y roles

- `POST /api/auth/login` crea una sesión en el servidor (token aleatorio; en
  `sesiones` solo se guarda su SHA-256, por eso se puede revocar) y la entrega en una
  **cookie** `sesion` (`HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` si hay HTTPS).
  El frontend nunca ve el token: usa `withCredentials: true`. Expira en 12 h.
  `POST /api/auth/logout` borra la sesión y la cookie; `GET /api/auth/yo` devuelve
  el usuario actual (`401` si no hay sesión). Sin `Authorization` header.
- Las rutas de escritura rechazan peticiones con `Origin` distinto al del servidor (`403`).
- Contraseñas: `hashlib.scrypt` con sal (stdlib). Nunca se devuelven ni se registran.
- Roles: **admin** (todo) y **lector** (ver datos y correr/consultar simulaciones).
- No hay usuario por defecto. El primer admin se crea con
  `python scripts/crear_admin.py <usuario>` (la clave se pide por `getpass`).
- Usuarios en minúsculas (único sin distinguir mayúsculas), 3-40 caracteres
  `[a-z0-9._-]`. Claves de al menos 10 caracteres y no triviales.
- Login fallido: misma respuesta (y mismo bloqueo) para usuario inexistente o clave
  mala, sin revelar si el usuario existe. Bloqueo **progresivo** por usuario
  (5 fallos → 1 min, luego 2, 4… hasta 15 min) y límite por IP (`429`,
  `DEMASIADOS_INTENTOS`). Los intentos de usuarios inexistentes no se guardan en
  `eventos` (sí en el log de archivo).
- Cambiar la propia clave conserva la sesión actual y revoca las demás.
- Escrituras con cookie exigen `Origin` (o `Referer`) del mismo origen o de
  `origenes_permitidos`; sin ninguno `403`. Se valida `Host` (`hosts_permitidos`).
  Cabeceras: `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy: same-origin` y `Content-Security-Policy`. Swagger
  (`/api/docs`) apagado salvo `TRANSPORTE_DOCS=1`. El CSP solo abre `img-src` a los servidores de
  teselas del mapa (`mapa_tiles_hosts`: OpenTopoMap, Esri, OpenStreetMap); `connect-src` y
  `script-src` siguen cerrados. Los datos del usuario no viajan a esos servidores: el navegador solo
  pide imágenes por zona y zoom (eso sí les revela qué área se está mirando).
- No se puede desactivar ni degradar al último admin activo (`409`).

## Formato de errores (todas las rutas)

```json
{"error": {"codigo": "NO_ENCONTRADO", "mensaje": "La persona 12 no existe.",
           "detalle": null, "request_id": "9f1c2a7e"}}
```

| HTTP | codigo | Cuándo |
|---|---|---|
| 401 | `NO_AUTENTICADO` | falta token, vencido o inválido |
| 403 | `SIN_PERMISO` | rol insuficiente |
| 404 | `NO_ENCONTRADO` | id inexistente |
| 409 | `CONFLICTO` | duplicado único o borrado con dependencias; puede traer `detalle` con el campo |
| 422 | `VALIDACION` | `detalle` = `[{"campo": "lat", "mensaje": "..."}]` |
| 429 | `DEMASIADOS_INTENTOS` | bloqueo de login |
| 500 | `ERROR_INTERNO` | mensaje genérico; el detalle queda en el log con `request_id` |

Mensajes en español. Todas las respuestas llevan el header `X-Request-ID`.

## Listas

`GET` de lista acepta `?pagina=1&por_pagina=50&q=texto` y responde
`{"items": [...], "total": 123, "pagina": 1, "por_pagina": 50}`.
`por_pagina` máximo 200.

## Recursos (CRUD)

Escritura (`POST`, `PATCH`, `DELETE`) solo **admin**; lectura admin y lector.
`PATCH` parcial. Todo `DELETE` devuelve `204`.

| Recurso | Ruta | Campos | Filtros extra | Reglas |
|---|---|---|---|---|
| Fincas | `/api/fincas` | `id, nombre*, cod_nivel2, lat*, lon*, activo` | `activo` | `nombre` único; no se borra con personas (`409`: desactivar) |
| Paraderos | `/api/paraderos` | `id, nombre*, lat*, lon*, activo` | `activo` | (nombre, lat, lon) único; no se borra con personas |
| Personas | `/api/personas` | `id, identificacion*, nombre*, paradero_id, finca_id*, activo` | `paradero_id, finca_id, activo` | `identificacion` única; `finca_id` debe existir |
| Tipos de bus | `/api/tipos-bus` | `id, tipo*, capacidad*, costo*, activo, disponibles` | — | `tipo` único; `capacidad > 0`, `costo >= 0`; `disponibles` (0 a 10.000, `null` = sin límite) son los buses de ese tipo que se pueden usar a la vez |
| Usuarios | `/api/usuarios` | `id, usuario*, nombre*, rol*, activo`, `clave` (solo entrada) | — | solo admin (también lectura); sin `DELETE` (se desactiva) |

`lat` entre -90 y 90, `lon` entre -180 y 180 (`422` si no).

## Importar datos

`POST /api/importar/datos-locales` (admin). Lee los Excel/KML locales con el ETL
existente (`construir_tablas`) y **crea lo que falta, sin modificar lo que ya existe**
(las ediciones del administrador se conservan; idempotente). Fincas se emparejan por
`cod_nivel2`; paraderos físicos únicos por nombre+lat+lon (6 decimales); tipos de bus
con la mediana REGULAR por tipo; personas por identificación (si se repite, rige
`regla_duplicados`: `ultima` por defecto o `primera`). Con `?sobrescribir=true` se
pisan los existentes a propósito. Guarda en `parametros` (se refrescan siempre):
`costo_red_actual` (suma de tarifas REGULAR), `maestro_personas_total`,
`maestro_personas_simuladas`, `duplicados_filas`, `duplicados_paraderos_distintos` y
`regla_duplicados`.
Respuesta: `{"fincas": {"creadas": 3, "actualizadas": 0}, "paraderos": {...},
"personas": {...}, "tipos_bus": {...}, "avisos": ["..."]}`. `avisos` informa, entre
otras cosas, cuántos registros difieren del Excel y no se modificaron, cuántas filas
repiten identificación (y cuántas con paraderos distintos) y cuántas personas del
maestro no cruzan con el catálogo de rutas.

## Simulador

- `POST /api/simulador/ejecutar` (admin y lector), cuerpo opcional
  `{"velocidad_kmh": 25, "tiempo_max_min": 60, "escenario_id": 3, "agrupar_fincas": false, "sentido": "ida", "jornadas": false}` (por defecto, de configuración; sin
  `escenario_id` se simula el personal actual; `agrupar_fincas` ver «Clusters de fincas»; `sentido` y `jornadas` ver «Jornadas y regreso»). Con `escenario_id` inexistente: `404`; ver «Escenarios».
  `velocidad_kmh` debe estar en (0, `velocidad_max_kmh`=150] y `tiempo_max_min` en
  (0, `tiempo_max_limite_min`=600]; si no, `422`. `parametros` de la respuesta trae los
  valores efectivos usados. Usa solo registros `activo`. Guarda y devuelve la corrida:

```json
{"id": 7, "creada": "...", "usuario": "ana",
 "parametros": {"velocidad_kmh": 25, "tiempo_max_min": 60, "modo_distancia": "carretera"},
 "resumen": {"rutas": 14, "buses": 14, "personas": 413, "costo_total": 5840000,
             "costo_red_actual": 6604600, "diferencia_pct": -11.6,
             "personas_sin_servicio": 2, "personas_sin_paradero": 0,
             "ocupacion_pct": 91.3, "costo_por_persona": 14143, "km_total": 301.5,
             "minutos_prom": 38.2, "minutos_max": 58.9, "cobertura_pct": 99.5,
             "advertencias": ["Comparación orientativa: la red actual ..."]},
 "rutas": [{"ruta_simulada": 1, "finca_id": 1, "finca_nombre": "YARUMO",
            "paraderos": [{"id": 3, "nombre": "A", "lat": 4.7, "lon": -74.2}],
            "personas": 40, "km": 18.2, "minutos_max": 43.7,
            "tipo_bus": "BUS", "capacidad": 40, "buses": 1, "costo_total": 458000,
            "geometria": [[4.7, -74.2], [4.71, -74.19]]}],
 "sin_servicio": [{"finca_id": 1, "finca_nombre": "YARUMO", "paradero_id": 9,
                   "paradero_nombre": "B", "lat": 4.9, "lon": -74.0, "personas": 2}]}
```

- **Distancia (`parametros.modo_distancia`).** `carretera`: calles reales con el motor local
  (Valhalla sobre OpenStreetMap, perfil de bus, sin tráfico; `scripts/construir_mapa_vial.py`). El tiempo de
  cada tramo lo da el motor (× `carretera_factor_tiempo`) y **reemplaza** a km ÷ `velocidad_kmh`: en este modo
  `velocidad_kmh` solo fija la escala interna y no cambia qué rutas caben; `tiempo_max_min` sí. `tiempo_parada_min` (config, 1,5 por defecto: supuesto sin medir) suma esos minutos a cada tramo entre puntos
  distintos —una ruta de n paraderos suma n × tiempo—, en ambos modos, y `parametros` lo devuelve junto con
  `factor_tiempo` (solo carretera). Los sentidos
  únicos se promedian (A→B y B→A) para el optimizador. `km` y `minutos_max` son los reales del recorrido y
  `rutas[].geometria` es el trazado por calles `[[lat, lon], ...]` hasta la finca. `haversine`: línea recta,
  `geometria` es `null`. Si el motor no existe o falla, la corrida se calcula en línea recta
  (`modo_distancia: "haversine"`) y una `advertencia` lo explica; nunca falla por eso. Corridas anteriores:
  `modo_distancia` ausente y `geometria` `null`.
- `costo_red_actual` es `null` si no se importaron los datos (no hay tarifas). `rutas[].paraderos`
  va en orden de visita.
- Indicadores en `resumen` (corridas nuevas; `null` si no hay personas servidas):
  `ocupacion_pct` (personas / asientos de los buses), `costo_por_persona`, `km_total`
  (km de la ruta × buses), `minutos_prom` (ponderado por personas), `minutos_max`,
  `cobertura_pct` (servidas / servidas + sin servicio + sin paradero). Son sobre las
  personas simuladas, no sobre el maestro completo.
- **Flota.** `resumen.flota` = `[{"tipo", "disponibles" (null = sin límite), "usados", "excedidos"}]`: `usados` es el mayor
  número de buses de ese tipo que un mismo grupo (hora y sentido) necesita a la vez (los de grupos distintos se reutilizan). Con
  `disponibles` en algún tipo activo, cada grupo de rutas se asigna a tipos de bus con un problema exacto (HiGHS) al menor costo sin
  pasar del límite; las rutas ya armadas no cambian de paraderos. Si la flota no alcanza, la corrida termina igual con el menor
  excedente, `excedidos > 0` y una advertencia «faltan N bus(es) de TIPO».
- `diferencia_pct` es `null` cuando no es comparable (0 rutas, o la red actual cubre menos personas que las simuladas —parámetro `red_actual_personas` del import—, sin `costo_red_actual`, o
  el conjunto simulado difiere del importado por registros inactivos). **La cifra es
  orientativa:** `costo_red_actual` supone un bus por fila de tarifa (no confirmado con
  el proveedor) y la simulación cubre solo a las personas que cruzan con el catálogo de
  rutas; `advertencias` lo dice siempre y la pantalla debe mostrarlas junto al resultado.
- Las corridas son **inmutables**: cada ruta guarda un snapshot de sus paraderos
  (`id, nombre, lat, lon`) y de la finca (`finca_nombre`), y cada paradero sin servicio el suyo
  (`paradero_nombre, lat, lon, finca_nombre`); editar o borrar paraderos, fincas o buses después
  no cambia una corrida ya guardada. Las corridas del formato viejo (solo ids, sin snapshot) se
  completan al leerlas con la tabla viva; si el paradero o la finca ya no existe, `nombre`,
  `lat` y `lon` (o `finca_nombre`) llegan en `null`.
- **Simulación en segundo plano** (la que usa la pantalla). `POST /api/simulador/trabajos` (admin y
  lector), mismo cuerpo y validación que `/ejecutar`: crea el trabajo, lanza el cálculo en un hilo del
  servidor y responde `202` al instante:

```json
{"id": 12, "estado": "pendiente", "parametros": {"velocidad_kmh": 25.0, "tiempo_max_min": null},
 "creado": "...", "iniciado": null, "terminado": null, "corrida_id": null, "error": null}
```

  `GET /api/simulador/trabajos/{id}` devuelve el mismo objeto con el estado actual (`404` si no existe).
  `estado`: `pendiente` → `ejecutando` → `terminado` (con `corrida_id`: se lee en `GET /api/corridas/{id}`)
  o `error` (con `error`: el mensaje para el usuario). Reglas: solo un trabajo activo a la vez (`409`
  `CONFLICTO` si ya hay uno `pendiente` o `ejecutando`, de cualquiera); los errores de validación (sin
  buses o personas) llegan tal cual en `error`, cualquier otro falla con un mensaje genérico y el detalle
  va a `logs/app.log`; al arrancar, los trabajos que quedaron activos por un reinicio pasan a `error`
  («El servidor se reinició…»). La auditoría registra `simular` con el usuario que lo pidió.
  `POST /api/simulador/ejecutar` sigue siendo síncrono y queda para scripts y pruebas.
- `GET /api/corridas` (lista paginada, solo `id, creada, usuario, resumen`),
  `GET /api/corridas/{id}` (completa), `DELETE /api/corridas/{id}` (admin).
- Sin personas o sin tipos de bus activos: `422` `VALIDACION` con mensaje claro.

## Escenarios (personal alto y bajo)

Un escenario escala la demanda de cada paradero con un factor (0,8 = 20 % menos; 1,2 = 20 % más). Todo
usuario con sesión lee; solo admin crea, edita y borra.

- `GET /api/escenarios` (paginado), `GET /api/escenarios/{id}`, `POST /api/escenarios`,
  `PATCH /api/escenarios/{id}`, `DELETE /api/escenarios/{id}` (`204`).
- Cuerpo: `{"nombre": "Alto", "factor_global": 1.2, "factor_por_finca": {"3": 1.5}, "semilla": 0}`.
  `factor_global` y cada factor por finca en (0, `escenario_factor_max`=3]; las claves de
  `factor_por_finca` son ids de finca existentes (`422` si no); el factor de la finca **reemplaza** al
  global; `semilla` entera ≥ 0. Nombre repetido: `409`. Respuesta: los mismos campos más `id` y `creado`.
- Escalado determinista (`app/services/escenarios.py`): por (finca, paradero) con `n` personas se piden
  `n × factor`, la parte decimal se redondea al azar con la semilla (mismo escenario, mismo resultado).
  Si sobran se quitan personas; si faltan (factor > 1) se agregan **personas sintéticas** `SINT-…` (demanda
  hipotética) y la corrida lo avisa en `advertencias`.
- Una corrida con escenario guarda `corridas.escenario_id` y el snapshot
  `parametros.escenario = {id, nombre, factor_global, factor_por_finca, semilla}` (editar o borrar el
  escenario no cambia el histórico) y `resumen.personas_sinteticas`.
- **Línea base escalada (C8):** `costo_red_actual` y `diferencia_pct` de una corrida con escenario usan la red
  actual escalada (un bus por fila de tarifa, más buses solo si las personas escaladas superan lo que la fila
  ya llevaba), a partir del parámetro `red_actual_filas` que guarda la importación. Si falta (importación
  anterior) quedan en `null` con una advertencia que pide reimportar.
- `GET /api/escenarios/{id}/comparar` → `{"escenario": {corrida_id, creada, parametros, resumen} | null,
  "base": {…} | null, "diferencias": {personas, personas_sinteticas, rutas, buses, costo_total,
  costo_por_persona, ocupacion_pct, km_total, minutos_prom, minutos_max, cobertura_pct,
  personas_sin_servicio} | null, "avisos": [...]}`: última corrida del escenario contra la última sin
  escenario (la base); `diferencias` = escenario − base (`null` si falta un lado o un dato). `avisos` lista los
  parámetros (velocidad, tiempo máximo, modo de distancia) que difieren entre ambas.
- `POST /api/simulador/trabajos` acepta también `escenario_id` (`404` si no existe).

## Clusters de fincas

Fincas cercanas pueden compartir ruta: la ruta recoge en varios paraderos y cada persona baja en **su** finca.

- `GET /api/clusters?radio_km=&max_fincas=` (cualquier usuario con sesión; no guarda nada). Agrupa las fincas
  `activo` por distancia en línea recta con enlace completo (diámetro del cluster ≤ `radio_km`, hasta
  `max_fincas` fincas; por defecto `cluster_radio_km`=3 y `cluster_max_fincas`=4 de configuración; `422` si
  `radio_km` no está en (0, 100] o `max_fincas` en [1, 50]). Respuesta:
  `{"radio_km": 3, "max_fincas": 4, "clusters": [{"cluster": 1, "personas": 413, "fincas": [{id, nombre, lat, lon, personas}]}]}`.
- `POST /api/simulador/ejecutar` y `/trabajos` con `"agrupar_fincas": true`: se agrupan las fincas con demanda;
  cada finca se resuelve primero por separado y luego se fusionan rutas de fincas distintas del mismo cluster
  mientras **baje el costo** y **nadie pase del tiempo máximo** (tiempo por persona: de su paradero hasta bajar
  en su finca). El costo nunca sube frente a rutas separadas y un cluster de una finca da el mismo resultado
  que sin agrupar. Todos suben antes de que baje alguien, así que la capacidad es contra el total de la ruta.
- En la corrida: `parametros.agrupar_fincas = true`, `parametros.clusters` (solo los de 2+ fincas),
  `resumen.rutas_multifinca`. Cada ruta trae `fincas: [{id, nombre, personas}]` en orden de descarga
  (`null` en corridas anteriores); `finca_id`/`finca_nombre` son los de la finca con más personas;
  `minutos_max` es el mayor tiempo de viaje de una persona; `geometria` recorre paraderos y fincas en orden.
- La importación de datos locales ahora crea también las demás fincas del KML (sin `cod_nivel2` ni personas):
  entran a `GET /api/clusters` y quedan listas para recibir personas.

## Jornadas y regreso

Cada persona tiene una jornada (hora de entrada y de salida, `HH:MM`). La ida agrupa a quienes entran a la misma
hora; el regreso, a quienes salen a la misma hora, así que quienes salen tarde forman una ruta de regreso aparte.

- `GET/POST /api/jornadas`, `GET/PATCH/DELETE /api/jornadas/{id}` (lectura para todos, escritura admin; lista con
  `q` y `activo`). Cuerpo: `{"nombre": "06:00-14:00", "hora_entrada": "06:00", "hora_salida": "14:00", "activo": true}`.
  Las horas deben ser `HH:MM` (`422`); el par (entrada, salida) es único (`409`); borrar una jornada con personas es `409`.
- `personas.jornada_id` (opcional, `null` permitido, `422` si no existe) en el alta y la edición de personas; filtro `?jornada_id=`.
- La importación de datos locales lee la hoja `Asistencia_14-18` del maestro: la jornada de cada persona es la que
  más veces marcó con asistencia confirmada (empate: la menor), crea las jornadas que falten y **no pisa** la ya asignada.
- `POST /api/simulador/ejecutar` y `/trabajos` aceptan `"sentido": "ida" | "regreso" | "ambos"` (por defecto `ida`) y
  `"jornadas": true|false`. Sin `jornadas` la ida es idéntica a antes. Con ellas, la ida se separa por hora de entrada y el
  regreso por hora de salida; quien no tiene jornada forma su propio grupo. Con `jornada_espera_max_min` (config, 0 por
  defecto) se juntan horas a menos de N minutos (la ida llega a la primera hora del grupo; el regreso sale en la última).
- El regreso es la ida del grupo recorrida al revés (el bus sale de la finca y deja a cada persona en su paradero; la
  métrica del optimizador promedia los dos sentidos de cada tramo, así que el tiempo por persona es el mismo): cambia quién
  comparte bus, no el trazado. Cada ruta trae `sentido` (`ida`/`regreso`) y `hora` (`HH:MM` o `null`); `paraderos` y
  `fincas` van en el orden de recorrido de ese sentido y `geometria` sale de la finca en el regreso.
- `resumen` con jornadas o regreso: `costo_ida`, `costo_regreso`, `personas_hora_extra`, `horas_extra_personas`,
  `costo_regreso_hora_extra` (regresos de las horas de salida con horas extra) y `personas_sin_jornada`. Horas extra =
  lo que la jornada pasa de `jornada_horas_normales` (8); **no hay recargo de tarifa** (el dato no está en los archivos).
- Con `ambos`: `personas` cuenta cada persona una vez, `ocupacion_pct` y `minutos_prom` usan los dos sentidos y
  `diferencia_pct` es `null` (la red actual es de un solo sentido). `parametros` guarda `sentido` y `jornadas` si no son los
  valores por defecto. Los paraderos sin servicio salen una vez.
- Escenarios: las personas sintéticas heredan la jornada en ciclo entre las personas de su paradero.

## Laboratorio de simulación

Página para entender el modelo con un escenario **sintético**. Cualquier usuario con sesión (admin y lector).
Código: `app/services/laboratorio.py` (puro, sin base de datos) y `app/api/routers/laboratorio.py`.

- **Datos sintéticos:** el escenario sale de una semilla (`random.Random`). No usa ni muestra datos de la base ni de
  `datos/`: ni personas, ni fincas, ni paraderos reales, ni cédulas. Los buses y tarifas son de ejemplo
  (`laboratorio_buses`), no tarifas reales. Las coordenadas se generan alrededor de `laboratorio_zona_centro`
  = (4,80, -74,20), el área de operación, para que el mapa de fondo muestre el escenario en su lugar. Son puntos
  aleatorios con semilla, no coordenadas de la base ni lugares reales.
- **Línea recta:** las distancias son en línea recta aunque `modo_distancia` sea `carretera`; el laboratorio no
  consulta el mapa vial (`distancia.forzar_recta()`).
- **Experimental:** la fusión de paraderos y la propuesta de paraderos nuevos son análisis de lo que pasaría; no
  se aplican a la base.
- **Solo lectura:** no escribe en la base, no crea corridas, no genera eventos de auditoría. No hay `GET` ni
  historial: cada petición recalcula todo.
- **Cómputo:** la petición corre en el hilo del servidor (no pasa por `/api/simulador/trabajos`) y ocupa ese hilo
  mientras dura. El tope `laboratorio_tiempo_max_s` (20 s) **se comprueba entre etapas** (antes y después de cada
  simulación), **no interrumpe una llamada en curso**: una simulación que dura más de 20 s no se corta y la
  respuesta `503` llega solo al terminar esa etapa. Es un límite de cortesía, no un tiempo de respuesta garantizado.

### `POST /api/laboratorio/ejecutar`

Cuerpo JSON. Todos los campos son opcionales; sin cuerpo (`{}`) corre con los valores por defecto. Los valores por
defecto y los límites salen de `app/core/config.py`.

| Campo | Por defecto (config) | Rango / valores |
|---|---|---|
| `semilla` | 7 (`laboratorio_semilla_defecto`) | entero 0 … `laboratorio_semilla_max` (999 999) |
| `n_fincas` | 3 (`laboratorio_n_fincas_defecto`) | 1 … `laboratorio_max_fincas` (4) |
| `n_paraderos` | 12 (`laboratorio_n_paraderos_defecto`) | 2 … `laboratorio_max_paraderos` (60) |
| `n_personas` | 60 (`laboratorio_n_personas_defecto`) | 1 … `laboratorio_max_personas` (400) |
| `velocidad_kmh` | `velocidad_bus_kmh` (25) | > 0 … `velocidad_max_kmh` (150) |
| `tiempo_max_min` | `tiempo_max_viaje_min` (60) | > 0 … `tiempo_max_limite_min` (600) |
| `agrupar` | `false` | booleano; si es `true`, `solucion` usa clusters de fincas |
| `radio_cluster_km` | `cluster_radio_km` (3) | 0 … `laboratorio_radio_cluster_max_km` (20) |
| `max_fincas` | mínimo entre `cluster_max_fincas` (4) y `laboratorio_max_fincas` | 1 … `laboratorio_max_fincas` (4) |
| `radio_fusion_m` | 300 (`laboratorio_radio_fusion_defecto_m`) | 0 … `laboratorio_radio_max_m` (2000) |
| `k_nuevos` | 3 (`laboratorio_k_nuevos_defecto`) | 0 … `laboratorio_k_nuevos_max` (20) |
| `radio_cobertura_m` | 300 (`laboratorio_radio_cobertura_defecto_m`) | `laboratorio_radio_cobertura_min_m` (50) … `laboratorio_radio_max_m` (2000) |
| `costo_minuto_persona` | 0 (`laboratorio_costo_minuto_persona_defecto`) | número finito, 0 … `laboratorio_costo_minuto_persona_max` (10 000) COP por minuto-persona. Solo para esta petición (ver abajo) |
| `barrido` | `null` | objeto `{"parametro": ..., "valores": [...]}` (ver abajo) |

`barrido`: `parametro` en `velocidad_kmh`, `tiempo_max_min` o `radio_cluster_km` (cualquier otro: `422`).
`valores` es una lista de 1 a `laboratorio_max_valores_barrido` (12) números, cada uno dentro del rango de su
parámetro (los de la tabla). Se corre la simulación completa por cada valor, con el resto de los campos del cuerpo.
`costo_minuto_persona` no es parámetro de barrido: es un valor fijo de la petición que se aplica a **todas** las
simulaciones de la respuesta (`solucion`, `curvas`, `agrupamiento`, `fusion_paraderos` y `barrido`). Se pasa por un
contexto del módulo (`costo_minuto_forzado`), **no** modifica la config del servidor y no se filtra a la siguiente
petición: el laboratorio no lee `costo_minuto_persona` de la config, así que el resultado no depende de ella. Con 0
(por defecto) el resultado es el del modelo original (solo buses).

Ejemplo de cuerpo:

```json
{"semilla": 7, "n_fincas": 3, "n_paraderos": 12, "n_personas": 60, "velocidad_kmh": 25, "tiempo_max_min": 60,
 "agrupar": true, "radio_cluster_km": 3, "max_fincas": 4, "radio_fusion_m": 300, "k_nuevos": 3,
 "radio_cobertura_m": 300, "barrido": {"parametro": "tiempo_max_min", "valores": [30, 45, 60]}}
```

Respuesta `200`:

```json
{
  "escenario":  {"paraderos": [...], "fincas": [...]},
  "solucion":   {...},
  "curvas":     {...},
  "barrido":    null,
  "agrupamiento": {...},
  "fusion_paraderos": {...},
  "nuevos_paraderos": {...},
  "avisos":     ["Escenario sintético generado con semilla; no representa datos reales", "..."]
}
```

- `escenario.paraderos[]`: `parada_id`, `nombre` (`"Paradero n"`), `lat`, `lon`, `personas` (cuántas suben ahí).
  `escenario.fincas[]`: `cod_nivel2` (1 … n_fincas), `lat`, `lon`.
- `solucion`: la simulación elegida (con clusters solo si `agrupar`). `costo_total` (COP) es **solo buses**, como en
  `curvas`, `agrupamiento`, `fusion_paraderos` y `barrido`, que también suman solo buses. Los minutos-persona van
  aparte (`costo_minuto_persona` de la petición × minutos de viaje de todas las personas):
  - `costo_total` (COP): suma de `rutas[].costo_total`. Solo buses, con o sin `costo_minuto_persona`.
  - `costo_minutos_total` (COP): suma de `rutas[].costo_minutos`. Es 0 si `costo_minuto_persona` es 0.
  - `costo_total_con_minutos` (COP) = `costo_total` + `costo_minutos_total`.
  - `buses`, `personas_servidas`, `personas_sin_servicio` (suman `n_personas`), `rutas[]` y `sin_servicio[]`.
  Con `costo_minuto_persona > 0` el simulador elige las rutas minimizando buses + minutos-persona, así que `costo_total`
  puede ser distinto del de 0; el término de minutos se muestra aparte y no se mezcla en `costo_total`.
  - `rutas[]`: `ruta` (número), `finca` (la finca con más personas de la ruta), `fincas` (ids en orden de
    descarga, lista de enteros), `paraderos` (ids de paradero en orden de recorrido hacia la finca), `personas`,
    `personas_por_finca` (**texto** `"finca:personas"` separado por espacios, p. ej. `"1:12 3:4"`), `tipo_bus`,
    `capacidad`, `buses`, `costo_total` (COP, solo buses), `minutos_max` (minutos reales del mayor viaje de una
    persona, incluido el tiempo de parada), `minutos_persona` (minutos de viaje, sin redondear: suma sobre cada
    persona de la ruta de sus minutos desde su paradero hasta bajar en su finca; incluye las paradas, igual que
    `minutos_max`), `costo_minutos` (COP = `costo_minuto_persona` × `minutos_persona`; 0 si el costo es 0) y `km`
    (km reales del recorrido). `minutos_persona` sale de `simulador_rutas.minutos_persona_ruta` (la misma suma que
    usa el costo del simulador), no de una fórmula nueva del laboratorio.
  - `sin_servicio[]`: `finca`, `parada_id`, `personas`. Un paradero queda sin servicio si ninguna ruta puede
    recogerlo dentro de `tiempo_max_min`.
- `curvas` (siempre; no dependen de `agrupar`):
  - `costo_bus_por_personas[]`: `personas` (1 … el mayor entre `n_personas` y 2 × la capacidad del bus más grande),
    `tipo_bus`, `buses`, `costo`. Es escalonada: el bus y la cantidad se eligen por costo mínimo con **un solo
    tipo de bus** por grupo (no se mezclan tipos).
  - `costo_por_persona[]`: `personas`, `costo_por_persona` (= `costo` / `personas`).
  - `tiempo_vs_distancia[]`: `km` (0 … `laboratorio_curva_km_max`, paso `laboratorio_curva_paso_km`), `minutos`
    (a `velocidad_kmh` más el tiempo de parada por paradero; sin parada en `km` = 0).
- `barrido`: `null` si no se pidió. Si no: `{"parametro": ..., "filas": [...], "tendencia": ..., "saltos": [...]}`.
  - `filas[]`: una por valor, **en el orden pedido**. Cada una: `valor`, `costo_total` (COP), `buses`,
    `personas_sin_servicio`, `rutas` (número de rutas).
  - `tendencia`: `"baja"` | `"sube"` | `"mixta"` | `"constante"`. Se calcula con los valores **ordenados de menor a
    mayor** (el orden de `valores` no importa). Se comparan pares consecutivos con valores distintos (los valores
    repetidos no cuentan). Un cambio de costo de a lo sumo `laboratorio_tolerancia_costo_cop` (0,01 COP) no cuenta.
    `"sube"` = ningún paso baja y hay al menos una subida; `"baja"` = ningún paso sube y hay al menos una bajada;
    `"mixta"` = hay subidas y bajadas; `"constante"` = ningún paso supera la tolerancia (incluye un solo valor).
    Es una descripción de los valores calculados, **no una garantía**: la heurística no es monótona en general.
  - `saltos[]`: los pares consecutivos (en orden ascendente de valor) donde el costo **sube** al aumentar el valor.
    Cada uno: `desde` y `hasta` (valores), `costo_desde` y `costo_hasta` (COP) y `subida` = `costo_hasta − costo_desde`
    (> 0). Lista vacía si no hay subidas.
- `agrupamiento` (siempre): `radio_km`, `max_fincas`, `clusters` (lista de listas de `cod_nivel2`; enlace
  completo: el diámetro de cada cluster ≤ `radio_km`), `fincas[]` (`cod_nivel2`, `lat`, `lon`, `cluster` = índice
  base 0 en `clusters`), `costo_sin_clusters`, `costo_con_clusters` (COP) y `ahorro` = sin − con (≥ 0, por
  construcción del simulador).
- `fusion_paraderos` (**experimental**): fusiona paraderos de una misma finca dentro de `radio_fusion_m`, absorbidos
  por el paradero más demandado (el ancla no se absorbe). Campos: `paraderos_antes`, `paraderos_despues` (≤ antes),
  `personas_que_caminan`, `caminata_media_m`, `caminata_max_m` (línea recta, metros), `absorbidos[]` (`finca`,
  `parada_id`, `ancla`, `personas`, `metros`), `costo_antes` y `costo_despues` (COP; re-simulación con los mismos
  parámetros y la demanda fusionada). **La caminata no suma costo**: la re-simulación solo cambia el paradero de
  cada persona. `costo_despues` puede subir o bajar respecto de `costo_antes` por la heurística del simulador (no
  por la caminata), así que no mide el ahorro de fusionar.
- `nuevos_paraderos` (**experimental**): greedy de cobertura. Una persona queda cubierta si su **residencia** está a
  ≤ `radio_cobertura_m` del punto propuesto. Los candidatos son residencias de personas aún no cubiertas. Campos:
  `propuestas[]` (`lat`, `lon`, `personas_nuevas`, `cubierto_pct_acum`), `cubierto_pct` (final) y `personas`.
  Limitaciones: no optimiza una ubicación continua; no es la cobertura óptima. **La cota clásica (1 − 1/e) del greedy
  no está garantizada aquí**: las candidatas se restringen a residencias de no cubiertos y el óptimo puede usar una
  residencia ya cubierta. Para `k = 1` el greedy es exacto sobre las residencias. La prueba de la cota solo la
  comprueba en una semilla fija.
- `avisos`: siempre son los cuatro textos fijos: "Escenario sintético generado con semilla; no representa datos
  reales", "Distancias en línea recta: el laboratorio no usa el mapa vial", "Buses y tarifas de ejemplo
  (laboratorio_buses), no tarifas reales" y "Fusión de paraderos y propuesta de paraderos son experimentales y no se
  aplican a la base". No dependen de la config del servidor: el laboratorio usa el `costo_minuto_persona` de la
  petición, así que ya no hay aviso sobre la config.

Errores (formato único, ver arriba):

| HTTP | codigo | Cuándo |
|---|---|---|
| 401 | `NO_AUTENTICADO` | sin sesión |
| 403 | `SIN_PERMISO` | `Origin` ajeno en una escritura con cookie (igual que el resto de los `POST`) |
| 422 | `VALIDACION` | campo fuera de rango o de tipo, `barrido.parametro` no permitido, o más de `laboratorio_max_valores_barrido` valores; `detalle` nombra el campo. Si el módulo rechaza una combinación que el esquema no detecta, responde 422 con mensaje genérico y `detalle` nulo (la causa va al log) |
| 503 | `TIEMPO_EXCEDIDO` | al comprobar el tope entre etapas, el cómputo supera `laboratorio_tiempo_max_s` (20 s); no interrumpe una etapa en curso. Mensaje: reducir el tamaño del escenario |
| 500 | `ERROR_INTERNO` | fallo inesperado; la traza va al log con `request_id` |

Sin permisos por rol: admin y lector tienen el mismo acceso.

## Logs y auditoría

- Archivo `logs/app.log`: una línea JSON por evento
  (`fecha, nivel, mensaje, request_id, usuario, metodo, ruta, estado, ms`), rotación 5 × 2 MB.
- Tabla `eventos` (auditoría): `login`, `login_fallido`, `logout`, `crear`, `editar`,
  `borrar`, `importar`, `simular`, con `usuario, entidad, entidad_id, detalle`
  (qué cambió: antes → después, sin claves).
- `GET /api/eventos` (admin): filtros `accion, usuario, entidad, desde, hasta`, paginado.

## Salud

`GET /api/salud` (público) → `{"estado": "ok", "version": "...", "base_datos": "ok"}`.

## Base de datos (SQLite, SQLAlchemy 2)

| Tabla | Columnas |
|---|---|
| `usuarios` | id, usuario único (sin distinguir mayúsculas), nombre, clave_hash, rol (`admin`/`lector`), activo, creado |
| `intentos_login` | clave (usuario normalizado) PK, fallos, nivel (bloqueos seguidos; el retardo se duplica por nivel), bloqueado_hasta, ultimo (cualquier nombre, exista o no) |
| `sesiones` | token_hash PK, usuario_id FK, creada, expira |
| `fincas` | id, nombre único, cod_nivel2 (único si no es NULL), lat, lon, activo |
| `paraderos` | id, nombre, lat, lon, activo; único (nombre, lat, lon a 6 decimales) |
| `personas` | id, identificacion único, nombre, paradero_id FK null, finca_id FK, jornada_id FK null, activo |
| `jornadas` | id, nombre, hora_entrada (`HH:MM`), hora_salida, activo; único (hora_entrada, hora_salida) |
| `tipos_bus` | id, tipo único, capacidad, costo, activo |
| `corridas` | id, usuario_id FK, creada, escenario_id (sin FK: histórico; NULL = sin escenario), parametros (JSON), resumen (JSON) |
| `escenarios` | id, nombre único, factor_global, factor_por_finca (JSON `{finca_id: factor}`), semilla, creado, usuario_id FK null |
| `corrida_rutas` | id, corrida_id FK, ruta_simulada, finca_id (sin FK: histórico; la de más personas), finca_nombre (snapshot, null en corridas viejas), fincas (JSON `[{id, nombre, personas}]` en orden de descarga; NULL en corridas anteriores), sentido (`ida`/`regreso`; NULL en corridas anteriores = ida), hora (`HH:MM`, NULL sin jornada), paraderos (JSON: `[{id, nombre, lat, lon}]` en orden de visita; corridas viejas: solo ids), personas, km, minutos_max, tipo_bus, capacidad, buses, costo_total, geometria (JSON `[[lat, lon], ...]` por calles; NULL en línea recta y en corridas viejas) |
| `corrida_sin_servicio` | id, corrida_id FK, finca_id, paradero_id, personas, paradero_nombre, lat, lon, finca_nombre (snapshots, null en corridas viejas) |
| `trabajos` | id, usuario_id FK, tipo (`simulacion`), estado (`pendiente`/`ejecutando`/`terminado`/`error`), parametros (JSON), creado, iniciado, terminado, corrida_id (sin FK: la corrida puede borrarse), error |
| `eventos` | id, fecha, usuario, accion, entidad, entidad_id, detalle, request_id |
| `parametros` | clave PK, valor |

Claves foráneas activas (`PRAGMA foreign_keys=ON`).

**Versión del esquema y migraciones** (`app/db/migraciones.py`, sin Alembic): la versión vive en el
`PRAGMA user_version` del archivo SQLite. `1` es el esquema sin `trabajos`; `2` añade `trabajos` (C9b); `3` añade `corrida_rutas.geometria`; `4` añade `escenarios` y `corridas.escenario_id`; `5` añade `corrida_rutas.fincas`; `6` añade `jornadas`, `personas.jornada_id` y `corrida_rutas.sentido/hora`; `7` añade `tipos_bus.disponibles`. Al arrancar
(`preparar_base`, también desde `scripts/crear_admin.py`):

- base nueva: se crean las tablas y se sella con la última versión;
- base existente sin versión (anterior a este sistema): si coincide con los modelos se sella como `1`;
  si no (falta una columna, o sobra una obligatoria sin valor por defecto) la app no arranca y explica por qué;
- base con versión menor: copia previa `<base>.v<N>.<fecha>.bak` (API de respaldo de SQLite) y migraciones
  pendientes en orden, cada una en su propia transacción junto con el cambio de versión (si falla, se
  revierte y la app no arranca);
- base con versión mayor que la app: no arranca (no hay migraciones hacia atrás).

`esquema.verificar_esquema` sigue comparando la base con los modelos al final como red de seguridad.
Todo cambio de columnas o tablas = una migración nueva con versión consecutiva (regla 9 de AGENTS.md).

## Pantallas del frontend

Login · Inicio (resumen y última corrida) · Personas · Paraderos · Fincas ·
Tipos de bus · Escenarios (lista, alta por admin, comparación contra la base) · Jornadas · Simulador (parámetros, selector de escenario, sentido (ida/regreso/ambos), «Separar por jornada», casilla «Agrupar fincas cercanas», ejecutar, resultados, comparación orientativa
con la red actual y sus `advertencias`) · Corridas (historial y detalle) ·
Importar (admin; con casilla «sobrescribir existentes» y confirmación) ·
Usuarios (admin) · Eventos (admin).
Guards: sesión (todo menos login) y admin (Usuarios, Eventos, edición).
Errores del API se muestran con el `mensaje` del contrato; `401` redirige al login.
