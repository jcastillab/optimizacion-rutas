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
| Tipos de bus | `/api/tipos-bus` | `id, tipo*, capacidad*, costo*, activo` | — | `tipo` único; `capacidad > 0`, `costo >= 0` |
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
  `velocidad_kmh` solo fija la escala interna y no cambia qué rutas caben; `tiempo_max_min` sí. Los sentidos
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
- `diferencia_pct` es `null` cuando no es comparable (0 rutas, sin `costo_red_actual`, o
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
`PRAGMA user_version` del archivo SQLite. `1` es el esquema sin `trabajos`; `2` añade `trabajos` (C9b); `3` añade `corrida_rutas.geometria`; `4` añade `escenarios` y `corridas.escenario_id`; `5` añade `corrida_rutas.fincas`; `6` añade `jornadas`, `personas.jornada_id` y `corrida_rutas.sentido/hora`. Al arrancar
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
