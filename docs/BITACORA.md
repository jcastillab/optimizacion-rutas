# Bitácora de cambios

Registro cronológico (el más reciente arriba) de cada mejora o modificación al proyecto: qué se
hizo, por qué y cómo se verificó. Política en `AGENTS.md` (regla 8). Una entrada por cambio, se
escribe en el mismo commit que el cambio.

## Plantilla (copiar y llenar)

```markdown
### BIT-NNN · AAAA-MM-DD · Título corto
- **Tipo:** mejora | corrección | refactor | datos | docs | infraestructura
- **Requerimiento / tarea:** (p. ej. C2 o 2.3 del plan, o el pedido original)
- **Qué se hizo:** (cambio concreto, en 2-5 líneas)
- **Por qué:** (problema o necesidad; decisión tomada y alternativas descartadas)
- **Archivos tocados:** `ruta` (qué cambió en cada uno)
- **Impacto:** (datos, API/contrato, esquema de la base, rendimiento, quién lo nota)
- **Verificación:** (tests nuevos o corridos, `evaluar_baseline.py` si tocó el orden de paradas, resultado)
- **Horas:** estimadas N · reales N
- **Pendientes / riesgos:** (lo que quedó fuera, deuda nueva, preguntas abiertas)
- **Commit:** (hash o PR)
```

## Entradas

### BIT-007 · 2026-12-07 · Sistema de migraciones de esquema (C1) y arreglo de `crear_admin`
- **Tipo:** infraestructura (+ corrección)
- **Requerimiento / tarea:** C1 del plan; prerrequisito de escenarios, paraderos, jornadas y clusters.
- **Qué se hizo:**
  - Nuevo `app/db/migraciones.py`: la versión del esquema vive en `PRAGMA user_version`.
    `preparar_base` crea y sella una base nueva; sella como v1 una base anterior que coincida con los
    modelos; si hay migraciones pendientes hace copia previa (API de respaldo de SQLite) y aplica cada
    una en su propia transacción `BEGIN IMMEDIATE` junto con el cambio de versión; rechaza bases de
    versión mayor y bases antiguas que no coinciden. `verificar_esquema` queda como red de seguridad.
  - `app/api/main.py` (arranque) y `scripts/crear_admin.py` usan `preparar_base`.
  - Regla 9 en `AGENTS.md`: todo cambio de columnas o tablas lleva una migración.
  - Contrato e informe actualizados.
  - Hallazgo y arreglo: `crear_admin.py` fallaba con «unable to open database file» si `data/` no
    existía, y `data/` no se versiona, así que el primer paso de la instalación se rompía en un clon
    limpio. Ahora crea la carpeta (`preparar_directorio`).
- **Por qué:** antes cualquier columna nueva dejaba inservible un `data/app.db` existente
  (`verificar_esquema` abortaba) y la única salida era borrar la base. Los 4 requerimientos añaden
  columnas y tablas, así que sin esto cada fase obligaba a perder datos.
  Alternativa descartada: Alembic. Aporta autogeneración y soporte multi-motor, pero añade una
  dependencia, un directorio de configuración y modo batch para casi todo `ALTER` en SQLite; el
  proyecto es de un solo motor, con esquema pequeño, evita dependencias (hashing con stdlib, UI sin
  librerías) y las migraciones se escriben a mano de todas formas. Se puede pasar a Alembic más
  adelante: el número de versión ya está definido.
- **Archivos tocados:** `app/db/migraciones.py` (nuevo), `app/api/main.py`, `scripts/crear_admin.py`,
  `tests/test_migraciones.py` (9 tests, nuevo), `tests/web/test_migraciones_arranque.py` (1),
  `tests/test_crear_admin.py` (2, nuevo), `docs/CONTRATO_API.md`, `docs/INFORME_CODIGO.md`, `AGENTS.md`.
- **Impacto:** una base existente sin versión se sella como v1 al primer arranque (no cambia datos ni
  tablas). Sin migraciones registradas hoy no hay copias ni cambios de esquema. El archivo SQLite
  queda con `user_version=1`. Bases más antiguas que el esquema vigente (por ejemplo sin columnas de
  snapshot) siguen rechazándose con el mismo mensaje que antes.
- **Verificación:** tests primero (fallaban por no existir el módulo). Cubren: base nueva; sellado sin
  tocar datos; rechazo de base incompatible sin sellarla; migración pendiente con datos y copia previa
  verificada (la copia conserva v1 y los datos); reversión completa si falla (el DDL parcial se
  deshace); orden, una sola vez y desordenadas; versión mayor; otro proceso ya migró; migraciones
  consecutivas; arranque de la app; `crear_admin` en carpeta inexistente (subproceso real).
  `pytest -q` → 295 pasan, 11 omitidos; `ruff` limpio en los archivos nuevos o tocados.
- **Horas:** estimadas 10 · reales ~2,5
- **Pendientes / riesgos:** no se probó contra un `data/app.db` real (no existe en este equipo) ni con
  dos procesos arrancando de verdad a la vez; la concurrencia se prueba solo simulando que otro
  proceso ya migró. Para otro motor distinto de SQLite solo hay `create_all`. Las copias `.bak` no se
  borran solas.
- **Commit:** pendiente.

### BIT-006 · 2026-12-07 · Clarke-Wright: memorizar km y costo por ruta (C9a)
- **Tipo:** mejora (rendimiento)
- **Requerimiento / tarea:** C9a del plan.
- **Qué se hizo:** en `construir_rutas` (`simulador_rutas.py`) `km_de` y `costo_de` guardan su
  resultado por secuencia de paraderos (`tuple(ruta)`), dentro de la propia llamada. Se añadieron
  4 tests de caracterización con los resultados fijados **antes** del cambio.
- **Por qué:** `_fusionar_mejor` y `_reubicar` reevalúan en cada iteración las mismas rutas y las
  mismas concatenaciones; el tiempo crecía de forma cúbica. Con clusters multi-finca y escenarios
  (plan 2.2 y 2.3) habrá más paraderos por corrida y varias corridas. Es el mismo cálculo con el
  mismo orden de suma, así que no cambia ningún resultado.
  Alternativas descartadas: reescribir con matriz de ahorros clásica de Clarke-Wright (cambia el
  algoritmo y obligaría a medir contra la línea base); caché global entre llamadas (estado
  compartido, mismo problema que C6).
- **Archivos tocados:** `app/services/simulador_rutas.py` (memo en `construir_rutas`),
  `tests/test_simulador_rutas.py` (+4 tests: n=15 con 3 semillas exactas y n=40 con costo, km y forma).
- **Impacto:** ninguno en resultados, API ni esquema. Memoria: crece con las concatenaciones
  evaluadas (≈ O(n²) tuplas por corrida de una finca, liberadas al terminar).
- **Verificación:** tests de caracterización verdes antes y después; comparación de salidas completas
  (rutas, orden y km) idéntica en n=15, 40 y 80 con 3 semillas cada una. Tiempos (3 corridas):
  n=40 0,27 s → 0,07 s; n=80 2,1 s → 0,34 s; una corrida n=160: 0,69 s. `pytest -q` → 283 pasan,
  11 omitidos. Hoy, con los datos reales (decenas de paraderos por finca), el simulador ya era rápido:
  la ganancia es para tamaños mayores.
- **Observación:** pasó de 12 a 11 omitidos porque `tests/web/test_seguridad.py:286` se omite si no
  hay build del frontend; al compilarlo (BIT-005) ahora corre y pasa (valida la CSP contra el build real).
- **Horas:** estimadas 5 · reales ~1,5
- **Pendientes / riesgos:** el voraz y el MILP no se tocaron. `ruff` marca 2 RUF007 en este archivo
  (`zip` → `pairwise`) que ya existían. La ejecución en segundo plano (C9b) sigue pendiente.
- **Commit:** pendiente.

### BIT-005 · 2026-12-07 · Contrato y modelos del frontend alineados con el código (C7)
- **Tipo:** docs
- **Requerimiento / tarea:** C7 del plan.
- **Qué se hizo:** se cotejó `docs/CONTRATO_API.md` con modelos, esquemas y servicios y se corrigió:
  carpetas (`esquema.py` en vez de `semilla.py`, y `limitador.py`, `seguridad_http.py`, `crud.py`,
  servicios nuevos); tablas `intentos_login` (clave, nivel, ultimo), `corrida_rutas` (snapshot de
  paraderos y `finca_nombre`) y `corrida_sin_servicio` (snapshots); parámetros guardados por el import
  (3 más); límites de `velocidad_kmh` y `tiempo_max_min`; ejemplo de respuesta con indicadores,
  `finca_nombre` y `sin_servicio` completos; `costo_red_actual` puede ser `null`; comportamiento de
  corridas viejas; aborto al arrancar si el esquema no coincide. En `models.ts`: `SinServicio` con
  los campos de snapshot, `finca_nombre` y `costo_red_actual` aceptan `null`.
- **Por qué:** el proyecto declara que el contrato manda sobre el código y que se cambia primero ahí.
  Con el contrato atrasado, los próximos cambios de esquema (escenarios, jornadas) partirían de una
  descripción falsa de las tablas. Los tipos de TS deben reflejar lo que la API realmente devuelve.
- **Archivos tocados:** `docs/CONTRATO_API.md`, `frontend/src/app/core/models.ts`,
  `docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md` (fila C11).
- **Impacto:** sin cambio de comportamiento ni de API; solo documentación y tipos opcionales/anulables.
- **Verificación:** cada afirmación nueva del contrato se contrastó con `app/db/modelos.py`,
  `schemas/simulador.py`, `services/simulacion.py`, `services/importar.py`, `repository/corridas.py` y
  `db/esquema.py`. Frontend: `npm ci` (respeta `package-lock.json`, sin modificarlo),
  `ng build` compila sin errores de tipos y `ng test --watch=false` → 8 archivos, 84 tests pasan.
  Python no se tocó, por lo que no se re-corrió `pytest`. Entorno: Node 22; `node_modules/` y
  `dist/` no se versionan. `npm ci` avisó que bloqueó 4 scripts de instalación (esbuild, lmdb, etc.);
  el build y los tests funcionan igual.
- **Horas:** estimadas 3 · reales ~1
- **Pendientes / riesgos:** nuevo hallazgo C11 (mapa con
  coordenadas nulas en corridas viejas; pantalla «sin servicio» muestra `#id` en vez del nombre).
- **Commit:** pendiente.

### BIT-004 · 2026-12-07 · MILP: parámetros desde config (C2) y diagnóstico sin estado global (C6)
- **Tipo:** corrección
- **Requerimiento / tarea:** C2 y C6 del plan.
- **Qué se hizo:**
  - C2: `construir_rutas_milp` ahora toma `tiempo_limite_s`, `semillas` y el nuevo `vecinos` de
    `settings.milp_*` cuando no se pasan; un argumento explícito gana. Antes había 60, 200 y 6 fijos
    en el código y la config no se leía (regla 5 incumplida).
  - C6: el estado/gap/columnas del solver ya no se guardan en `_resolver.diagnostico` (atributo de
    función compartido). Se devuelven llenando un `dict` opcional `diagnostico` que pasa el llamador.
  - `scripts/comparar_metodos.py` (único consumidor del atributo global) usa el nuevo dict.
- **Por qué:**
  - C2: cambiar el tiempo límite o el tamaño del banco exigía editar código, y el test de
    `test_revision.py:344` daba falsa seguridad al comprobar solo los valores por defecto.
  - C6: con dos corridas simultáneas (hilos de la API, o escenarios en paralelo más adelante) un
    atributo global se pisa y una corrida leería el diagnóstico de otra.
  - Alternativa descartada para C6: devolver una tupla `(rutas, sin, diagnostico)`; habría roto la
    firma que usan `simular()` y los tests. El parámetro opcional de salida no rompe a nadie.
- **Archivos tocados:** `app/services/optimizador_milp.py` (config, `vecinos`, `diagnostico`),
  `scripts/comparar_metodos.py` (usa el dict), `tests/test_optimizador_milp.py` (+5 tests),
  `AGENTS.md` y `docs/INFORME_CODIGO.md` (la deuda `milp_*` ya no existe).
- **Impacto:** sin cambio de resultados ni de valores por defecto (60, 200, 6 son los mismos). No
  toca API, esquema ni contrato. Quien llame a `_resolver.diagnostico` (ya no existe) debe pasar
  `diagnostico={}`.
- **Verificación:** tests escritos primero y vistos fallar (5 rojos por la causa esperada); luego
  `pytest -q` → 278 pasan, 12 omitidos (faltan `datos/`), 0 fallos. Los tests nuevos cubren: la
  config se usa, el argumento explícito gana, el diagnóstico se llena, dos llamadas no se mezclan y
  no queda atributo global.
- **Horas:** estimadas 5 (C6 2 + C2 3) · reales ~1
- **Pendientes / riesgos:** `ruff check` reporta 10 errores que ya existían (RUF007 `zip` →
  `pairwise`, F841/F401 en `build_tables.py` y `tests/test_simulador_rutas.py`); no se tocaron para no
  mezclar limpieza con corrección. Queda `max_desvio_metros` sin usar (2.1). Resultados del MILP con
  datos reales no re-medidos (sin `datos/`).
- **Commit:** pendiente.

### BIT-003 · 2026-12-07 · Entorno de desarrollo local y línea base de tests
- **Tipo:** infraestructura
- **Requerimiento / tarea:** Fase 0 del plan: correr los tests antes de tocar lógica.
- **Qué se hizo:** se creó `venv/` (Python 3.12) e instaló `requirements.txt` y `requirements-dev.txt`
  con las versiones fijadas; se corrió la suite completa para tener una línea base.
- **Por qué:** C2, C6 y C9 cambian lógica del simulador; sin tests corriendo no se puede saber si un
  cambio rompe algo. `venv/` está en `.gitignore`, no se versiona.
- **Archivos tocados:** ninguno versionado.
- **Impacto:** solo la máquina local. El proyecto declara Python 3.14 y aquí solo hay 3.12; las
  dependencias fijadas instalaron sin errores, pero no se probó en 3.14.
- **Verificación:** `pytest -q` → 273 pasan, 12 omitidos, 0 fallos. Los 12 omitidos son los que
  necesitan `datos/` (Excel y KML crudos, no versionados) o `data/processed`; no están disponibles
  en este equipo.
- **Horas:** estimadas — · reales ~0,3
- **Pendientes / riesgos:** los tests con datos reales (cobertura del simulador, importación, baseline)
  no se ejecutan aquí; cualquier cambio al algoritmo debe validarse además en un equipo con `datos/`.
- **Commit:** no aplica (sin archivos versionados).

### BIT-002 · 2026-12-07 · Fase 0: correcciones menores C5, C10 y C4
- **Tipo:** corrección
- **Requerimiento / tarea:** C5, C10 y C4 del plan (`docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md`).
- **Qué se hizo:**
  - C5: en `_banco_candidatas` el docstring quedó debajo de `max_km = ...`, así que Python lo trataba
    como una cadena suelta. Se movió a la primera línea.
  - C10: la regla 1 de `AGENTS.md` decía «heurística TSP, no LP» como si fuera todo el optimizador;
    ahora acota que eso es el orden de paradas de rutas existentes y menciona la variante MILP del
    simulador.
  - C4: `AGENTS.md` e `INFORME_CODIGO.md` citaban `UMBRAL_METROS`/`UMBRAL_NOMBRE` hardcodeados en
    `cruce_fincas.py`; ese script ya lee `settings.umbral_cruce_metros` y `umbral_cruce_nombre`
    (verificado con grep). Se retiró esa deuda y se anotó la real: `max_desvio_metros` y los `milp_*`
    de config no los lee ningún código.
- **Por qué:** una documentación que declara deuda inexistente (y omite la real) lleva a trabajar
  sobre un problema equivocado; el docstring mal ubicado no cambia el comportamiento pero engaña a
  quien lea o genere documentación. Se priorizaron por ser de riesgo casi nulo y rápidas (≈2 h en
  el plan).
- **Archivos tocados:** `app/services/optimizador_milp.py` (orden de dos líneas),
  `AGENTS.md` (regla 1 y deuda de la regla 5), `docs/INFORME_CODIGO.md` (tabla de scripts y sección 6).
- **Impacto:** ninguno en datos, API, esquema ni resultados; solo documentación y un docstring.
- **Verificación:** `python -m py_compile` sobre el módulo tocado; grep de `UMBRAL_` sin coincidencias
  en el código; `pytest -q`: 273 pasan, 12 omitidos (faltan `datos/` y `data/processed`, ver BIT-003).
- **Horas:** estimadas 2 · reales ~0,5
- **Pendientes / riesgos:** la deuda `milp_*`/`max_desvio_metros` se resuelve en C2 y 2.1.
- **Commit:** ver historial de la rama `fix/fase0-correcciones`.

### BIT-001 · 2026-12-07 · Política de bitácora y plan priorizado
- **Tipo:** docs
- **Requerimiento / tarea:** pedido del usuario: llevar bitácora de cada mejora o modificación.
- **Qué se hizo:** se creó esta bitácora, se añadió la regla 8 a `AGENTS.md` y se agregó al plan
  (`docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md`) la lista priorizada con horas estimadas.
- **Por qué:** hay cambios de esquema, algoritmo y contrato por venir; sin registro de decisiones
  es difícil auditar por qué el simulador da distintos resultados entre versiones.
- **Archivos tocados:** `docs/BITACORA.md` (nuevo), `AGENTS.md` (regla 8),
  `docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md` (sección 3, estimaciones).
- **Impacto:** solo documentación; no cambia código ni datos.
- **Verificación:** no aplica (sin código).
- **Horas:** estimadas 1 · reales 1
- **Pendientes / riesgos:** las horas son estimaciones sin datos reales del equipo; se recalibran
  con el campo «reales» de cada entrada.
- **Commit:** pendiente (no se ha hecho commit).

### BIT-000 · 2026-12-04 · Revisión del proyecto y plan inicial
- **Tipo:** docs
- **Requerimiento / tarea:** estructurar paraderos, clusters de fincas, escenarios y jornadas.
- **Qué se hizo:** revisión del código sin modificar nada y creación de
  `docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md` con correcciones C1–C10 y los 4 requerimientos.
- **Por qué:** definir alcance y prioridades antes de tocar el simulador.
- **Archivos tocados:** `docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md` (nuevo).
- **Impacto:** solo documentación.
- **Verificación:** los tests no se corrieron (el checkout no tenía `venv` ni `datos/`).
- **Horas:** estimadas — · reales —
- **Pendientes / riesgos:** ver sección «Preguntas abiertas» del plan.
- **Commit:** pendiente.
