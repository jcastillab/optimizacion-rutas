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

### BIT-028 · 2026-12-10 · Laboratorio: costo por minuto-persona por petición, minutos por ruta y mapa en el área de operación
- **Tipo:** mejora
- **Requerimiento / tarea:** que el laboratorio muestre cómo cambian las rutas al variar el costo por minuto-persona (la ruta con rodeos era "gratis" con el valor 0), y que el mapa de fondo use la zona donde corre el escenario.
- **Qué se hizo:**
  1. `costo_minuto_persona` entra en el cuerpo de `POST /api/laboratorio/ejecutar` (0 … 10 000 COP por minuto-persona, por defecto 0). Se aplica a todas las simulaciones de la petición con un override por contexto (`costo_minuto_forzado`, `ContextVar`, mismo patrón que `forzar_recta`). `settings` no cambia y el override no se filtra entre peticiones.
  2. El simulador lee el valor con `costo_minuto_persona_efectivo()`, que devuelve el override si existe y si no `settings.costo_minuto_persona`. Sin override, el comportamiento es el de antes.
  3. Por ruta: `minutos_persona` (suma de minutos de viaje de cada persona hasta su finca, con paradas) y `costo_minutos`. En la solución: `costo_minutos_total` y `costo_total_con_minutos`. `costo_total` sigue siendo solo buses.
  4. `laboratorio_zona_centro` pasa de (0, 0) a (4,80, -74,20), el área de operación, para que el mapa de fondo muestre el escenario. Revierte el punto neutro de BIT-024 (hallazgo E de la auditoría de privacidad): los puntos siguen siendo aleatorios con semilla y no son coordenadas de la base.
- **Por qué:** con el valor 0 el simulador no penaliza los rodeos, y el laboratorio no dejaba cambiarlo, así que el resultado parecía no tener sentido. Alternativa descartada: reconstruir `minutos_persona` dentro del laboratorio; la respuesta del simulador no trae la carga por (paradero, finca) y en rutas de clusters la reconstrucción es ambigua, así que el cálculo va en el simulador, con la misma suma que usa el costo. Alternativa descartada: mutar `settings` por petición, no es seguro con peticiones concurrentes.
- **Archivos tocados:** `app/services/simulador_rutas.py` (override, `costo_minuto_persona_efectivo`, `minutos_persona_ruta`, columna `minutos_persona` en `simular`); `app/services/optimizador_milp.py` (una línea, usa el getter); `app/services/laboratorio.py` (override en `ejecutar_escenario`, `barrer` y `fusionar_paraderos`; se quitan los avisos de config de costo por minuto); `app/schemas/laboratorio.py` (campo nuevo y campos de respuesta); `app/core/config.py` (`laboratorio_costo_minuto_persona_defecto`, `laboratorio_costo_minuto_persona_max`, `laboratorio_zona_centro`); `docs/CONTRATO_API.md` (sección del laboratorio); `tests/test_laboratorio.py`, `tests/web/test_laboratorio.py`.
- **Impacto:** contrato del laboratorio con campos nuevos (no rompe los anteriores). Sin cambio de esquema ni migración. La app real no cambia: con el valor 0 por defecto, `evaluar_baseline.py` da el mismo CSV (14/14 en el óptimo, gap 0 %), el simulador real da 13.168.000 COP en 30 rutas, igual que antes, y el laboratorio con valor 0 reproduce los costos de antes en las semillas probadas.
- **Verificación:** 19 pruebas nuevas, fallaron antes de implementar y pasan después; `pytest -q` 578 pasan. Cubre: costo 0 igual al de antes, `costo_minutos_total` = valor × suma de minutos, `minutos_persona` igual al `_Evaluador` en rutas de una finca, restauración del override aun con excepción, sin fuga entre peticiones, 422 en -1, -0,01, 10 000,01 y 10 001. Los valores de prueba salen del código anterior con `tiempo_parada_min = 0` (el entorno de pruebas lo fija); los de la app con 1,5 min no se usan en las pruebas.
- **Horas:** estimadas no registradas · reales no registradas
- **Pendientes / riesgos:**
  1. Con valor > 0 el simulador elige otras rutas, así que `costo_total` (solo buses) cambia; el trade-off no está medido sobre el laboratorio (se puede barrer con `scripts/barrer_costo_minuto.py`).
  2. Las tablas de barrido, curvas y agrupamiento siguen diciendo "Costo total (COP)" (son solo buses).
  3. La regla de la app (`costo_minuto_persona` en config) sigue siendo la del servidor para las corridas reales; el laboratorio la sobrescribe solo dentro de su petición.
- **Commit:** pendiente (sin commit)

### BIT-027 · 2026-12-10 · Laboratorio: costo por minuto-persona en la pantalla y flechas de sentido visibles
- **Tipo:** mejora
- **Requerimiento / tarea:** exponer en el laboratorio el `costo_minuto_persona` y los costos de minutos-persona del contrato, y corregir las flechas de sentido del mapa que no se veían.
- **Qué se hizo:**
  1. Control "Costo por minuto-persona (COP/min)" (0 … 10 000, por defecto 0) en Modelo; se envía en el cuerpo de `POST /api/laboratorio/ejecutar` y valida por campo.
  2. Resultado: "Costo de buses", "Costo de minutos-persona" y "Costo total con minutos" (de la respuesta; sin recalcular). Tabla de rutas con "Minutos-persona" y "Costo minutos (COP)". Nota fija: el costo por minuto-persona influye en qué rutas se eligen, así que el costo de buses puede cambiar.
  3. Flechas: el encuadre se hace con el mapa ya visible (`afterNextRender`), el umbral de 12 px se aplica con la vista final (se rehacen en cada `zoomend`), las flechas van en un panel propio bajo los marcadores y miden 16 px con borde blanco de 2 px.
- **Por qué:** `fitBounds` anima el zoom y el código calculaba el largo de cada tramo con la vista anterior, así que con rutas nuevas o al cambiar de ruta el umbral de 12 px descartaba todas las flechas y nunca se volvían a calcular al hacer zoom. Alternativa descartada: quitar el umbral (las flechas se apilarían en tramos cortos).
- **Archivos tocados:** `frontend/src/app/core/models.ts` (`LabParametros.costo_minuto_persona`, `LabRuta.minutos_persona`/`costo_minutos`, `LabSolucion.costo_minutos_total`/`costo_total_con_minutos`); `frontend/src/app/pages/laboratorio.ts` (rangos, controles, resultado, tabla, flechas); `frontend/src/app/pages/laboratorio.spec.ts` (pruebas nuevas y fixture actualizado).
- **Impacto:** solo frontend. Sin cambios de API ni de esquema. Los rangos de `costo_minuto_persona` se copian a mano del contrato.
- **Verificación:** `ng test` 129/129 y `npm run build` correcto. Las pruebas de flechas usan un tamaño de mapa fijo en jsdom; revisado después en navegador con base temporal: las flechas se ven y el control de costo por minuto-persona actualiza los costos separados.
- **Horas:** estimadas no registradas · reales no registradas
- **Pendientes / riesgos:** las tablas de barrido, curvas y agrupamiento todavía dicen "Costo total (COP)" (son solo buses; la nota fija lo aclara). Número reservado sin confirmar: si el backend abre otro BIT-027, renumerar.
- **Commit:** pendiente (sin commit)

### BIT-026 · 2026-12-09 · Límite de flota por tipo de bus
- **Tipo:** mejora
- **Requerimiento / tarea:** revisión del proyecto: el simulador suponía buses ilimitados y pedía 24 buses de 40 plazas cuando hoy hay 3.
- **Qué se hizo:**
  1. `tipos_bus.disponibles` (migración v7; `NULL` = sin límite), editable en la API y en la pantalla Tipos de bus.
  2. `app/services/flota.py`: `asignar` da a cada ruta un tipo y cantidad de buses con un problema exacto (HiGHS) al menor costo sin pasar
     de lo disponible; si no alcanza, minimiza el excedente (penalización por encima de cualquier ahorro) y la corrida termina igual.
     `uso_flota` reporta por tipo los buses usados a la vez (el mayor de un grupo hora+sentido), los disponibles y los que faltan.
  3. `simular(..., flota=)` arma las rutas como siempre y luego asigna los buses; `simular_por_jornada` y `simulacion.calcular` lo pasan.
  4. `resumen.flota` y una advertencia «faltan N bus(es) de TIPO»; el front muestra la tabla de flota.
- **Por qué:** sin límite la cifra de costo no se puede ejecutar. Descartado: fallar cuando la flota no alcanza (no dice cuánto falta);
  rediseñar las rutas con el límite dentro de la construcción (el límite se aplica sobre rutas ya armadas: puede haber una solución mejor
  con otros paraderos, queda como mejora); reutilizar un bus entre ida y regreso o entre horas cercanas (cada grupo cuenta aparte, y entre
  grupos se reutiliza sin chequear que el tiempo alcance).
- **Archivos tocados:** `app/services/{flota,simulador_rutas,jornadas,simulacion}.py`, `app/db/{modelos,migraciones}.py`,
  `app/schemas/recursos.py`, frontend (`tipos-bus.ts`, `corrida-resultado.ts`, `models.ts`), `tests/{test_flota,test_migraciones}.py`,
  `tests/web/test_flota_api.py`, contrato y manual del administrador.
- **Impacto:** esquema v6 → v7 (copia previa automática); contrato: `disponibles` y `resumen.flota`; por defecto nada cambia (sin límites).
- **Verificación:** pruebas nuevas (asignación sin límite, con límite, costo mínimo, flota insuficiente, uso por grupo, simulador, migración v7
  desde v0 y v6 con datos, API), `ruff`, `ng test`/`ng build`. Datos reales (973 personas): sin límite 27 buses / 12,00 M (24 de 40 plazas);
  con la flota actual (3 de 40, 9 de 25, 6 de 19 = 459 asientos) 33 buses / 13,54 M y faltan 15 buses de 40 plazas; agrupando fincas 32 buses /
  13,16 M. La flota de 18 buses de la red actual no alcanza para 973 personas en un viaje: o hay más buses de los que muestran las 18 filas
  de tarifa o cada bus hace varios viajes.
- **Pendiente:** el límite real de flota (dato del proveedor); modelar viajes múltiples por bus; que el límite entre en la construcción de rutas.
- **Horas:** estimadas 5 · reales ~2.
- **Commit:** 8ab5567

### BIT-025 · 2026-12-09 · Laboratorio: página Angular y manual para personas
- **Tipo:** mejora
- **Requerimiento / tarea:** parte frontend y documentación del laboratorio de simulación (BIT-023), que no tenían entrada propia.
  Cierra en la práctica el pendiente 1 de BIT-024 (el front consume `tendencia`/`saltos` en lugar de `monotono`).
- **Qué se hizo:**
  1. `frontend/src/app/core/models.ts`: tipos `Lab*` del contrato (`LabParametros`, `LaboratorioRespuesta`, `LabBarrido` con
     `tendencia` y `saltos`, etc.). Sin `monotono`.
  2. `frontend/src/app/pages/laboratorio.ts`: página `Laboratorio` (controles con validación de rangos del contrato, barrido,
     mapa esquemático en SVG, cuatro curvas, tablas de rutas, sin servicio, agrupamiento, fusión y propuesta, marcadas como
     experimentales) y gráfica `LabGrafica`. Funciones puras exportadas para validar, parsear, describir la tendencia y dibujar.
  3. `frontend/src/app/pages/laboratorio.spec.ts`: 13 pruebas de esas funciones y de la página (avisos del servidor tal cual,
     tendencia sin generalizar, 422 con mensaje por campo, no envía si hay un campo fuera de rango, `costo_minuto_persona`
     fuera del cuerpo).
  4. `frontend/src/app/app.routes.ts` (ruta `laboratorio` bajo `sesionGuard`, sin `adminGuard`) y `frontend/src/app/app.ts`
     (enlace de menú visible para todos los roles).
  5. `manual/MANUAL_LABORATORIO.md` (nuevo): qué es, para qué sirve y no sirve, cada control con su rango, cómo leer cada
     gráfica y tabla, advertencias (sintético, línea recta, buses de ejemplo, fusión y propuesta experimentales, barrido no
     garantizado, caminata sin costo, costo por minuto-persona del servidor), mensajes literales y anexo técnico. Sin capturas:
     los lugares están marcados como pendientes.
- **Por qué:** la página y el manual son el único punto de entrada del laboratorio para personas; sin manual, la advertencia
  de que es sintético y de línea recta solo estaba en el código y el contrato. Alternativas descartadas: añadir esta página a
  BIT-024 (mezcla correcciones de backend ya auditadas con una pantalla nueva); generar una versión HTML del manual en esta
  entrada (no se pidió; se deja para cuando lo pidan).
- **Archivos tocados:** `frontend/src/app/core/models.ts`, `frontend/src/app/pages/laboratorio.ts` y `laboratorio.spec.ts`
  (nuevos), `frontend/src/app/app.routes.ts`, `frontend/src/app/app.ts`, `manual/MANUAL_LABORATORIO.md` (nuevo).
- **Impacto:** sin cambios de API, esquema, datos ni migración. El laboratorio es de solo lectura y no genera corridas ni eventos.
  Un lector ve un menú nuevo «Laboratorio».
- **Verificación:** comprobado que los mensajes literales del manual existen en `laboratorio.ts` y `app/services/laboratorio.py`
  o en el router; que las claves de config citadas existen en `app/core/config.py`; que los archivos citados existen. La suite
  de Angular de `laboratorio.spec.ts` no se corrió en esta entrada (pendiente de corrida antes del commit).
- **Horas:** estimadas — · reales —
- **Pendientes / riesgos:** (1) capturas del laboratorio (cuatro marcadas en el manual; piden levantar la app y `capturar.py` solo
  si lo pide la persona). (2) `DEFECTOS` y `RANGOS` en `laboratorio.ts` están copiados a mano del contrato: si cambian en
  `config.py`, la página no se entera; el comentario dice que vienen de config y no es cierto. (3) La leyenda del mapa no
  describe el paradero gris («sin ruta asignada»). (4) El separador decimal del barrido es punto mientras la salida usa coma;
  puede confundir. (5) Al cambiar un control se corta la petición en la página, pero el servidor sigue calculando hasta
  terminar la etapa (el hilo queda ocupado; ver contrato). (6) El veredicto de la fusión afirma «bajó el costo» para una sola
  corrida; la nota fija lo matiza, pero conviene revisarlo cuando haya más ejemplos. (7) Al hacer commit de esta entrada,
  marcar como resuelto el pendiente 1 de BIT-024.
- **Commit:** pendiente (sin commit en este turno).

### BIT-024 · 2026-12-09 · Laboratorio: correcciones de las auditorías de rigor y privacidad
- **Tipo:** corrección
- **Requerimiento / tarea:** hallazgos A-G de las auditorías de rigor y privacidad sobre el laboratorio (BIT-023).
- **Qué se hizo:**
  - A. Si `costo_minuto_persona` de la config es distinto de 0, `avisos` añade dos textos: que el laboratorio lo aplica
    tal cual, y que las cifras de costo suman solo buses (el término de minutos guía la elección de rutas pero no aparece
    en el costo reportado: `simulador_rutas._fila` informa solo `elegir_bus`). No se muta `settings`.
  - B. `barrido.monotono` se retira. Sustituido por `tendencia` (`baja`/`sube`/`mixta`/`constante`) sobre los valores
    ordenados ascendentes, con tolerancia `laboratorio_tolerancia_costo_cop`, y `saltos[]` (pares donde el costo sube,
    con `subida`). Motivo: `monotono` era `false` en el caso normal para velocidad, tiempo y radio, así que no decía nada.
    Alternativa descartada: mantener `monotono` con otro nombre; el significado nuevo describe los valores calculados sin
    prometer monotonía.
  - C. Contrato: costo_despues puede variar por la heurística; la caminata no suma costo. Código sin cambios de cálculo
    (solo docstring).
  - D. El router convierte `ValueError` en 422 `VALIDACION` con mensaje genérico y `detalle` nulo; la traza va al log
    (`exc_info`). Efecto secundario: un `ValueError` por fallo interno también llega como 422 (queda en el log).
  - E. `laboratorio_zona_centro` pasa de (4.80, -74.20) a (0.0, 0.0), punto neutro en el mar, con motivo en config.
  - F. Contrato y config: el tope de 20 s se comprueba entre etapas, no interrumpe una llamada en curso. Sin cambio de
    mecanismo.
  - G. Contrato y docstring: la cota (1 − 1/e) del greedy no está garantizada; la prueba la comprueba en una semilla fija
    (renombrada `test_greedy_en_semilla_fija_...`).
- **Por qué:** cada hallazgo cambiaba lo que el usuario lee sin avisar (resultados con costo por minuto, una bandera
  engañosa, cifras de cobertura o costo presentadas como garantías, un centro de escenario sobre la operación real).
- **Archivos tocados:** `app/services/laboratorio.py` (avisos, `_tendencia`, `_barrer`, docstrings de fusión y cobertura),
  `app/schemas/laboratorio.py` (`SaltoOut`, `BarridoOut.tendencia/saltos`), `app/api/routers/laboratorio.py` (ValueError ->
  422), `app/core/config.py` (zona neutra, tolerancia, comentario del tope), `docs/CONTRATO_API.md` (sección laboratorio),
  `tests/test_laboratorio.py`, `tests/web/test_laboratorio_limites.py` (pruebas de tendencia, saltos, aviso de costo,
  422 sin detalle, cota en semilla fija).
- **Impacto:** contrato del laboratorio cambia (`monotono` fuera; `tendencia` y `saltos` dentro): **rompe el frontend**
  actual (`frontend/src/app/core/models.ts` y `frontend/src/app/pages/laboratorio.ts` aún usan `monotono`; los actualiza el
  agente de frontend). Sin datos, sin esquema de base, sin migración; no escribe nada.
- **Verificación:** `pytest -q tests/test_laboratorio.py tests/web/test_laboratorio.py tests/web/test_laboratorio_limites.py`
  82 pasan; `pytest -q` completo 543 pasan.
- **Horas:** estimadas 3 · reales 2
- **Pendientes / riesgos:** (1) frontend debe consumir `tendencia`/`saltos` en lugar de `monotono`. (2) El costo por
  minuto-persona no entra en las cifras de costo ni en `costo_total` del simulador (`simulador_rutas._fila`): decidir si el
  simulador debe reportarlo; es ruteo y no se tocó. (3) El tope de tiempo no corta una llamada en curso; si hace falta un
  corte duro, va en `app/services/trabajos.py` (proceso aparte), no en esta petición.
- **Commit:** pendiente (sin commit en este turno).

### BIT-023 · 2026-12-09 · Laboratorio de simulación: API (POST /api/laboratorio/ejecutar)
- **Tipo:** mejora
- **Requerimiento / tarea:** especificación del laboratorio (escenario sintético con semilla, curvas, barrido, agrupamiento, fusión y nuevos paraderos, experimentales), parte backend.
- **Qué se hizo:**
  1. Contrato: sección «Laboratorio de simulación» (cuerpo, rangos, respuesta por sección, errores 401/403/422/503/500, notas de datos sintéticos, línea recta y experimental).
  2. `app/api/routers/laboratorio.py`: `POST /api/laboratorio/ejecutar` para cualquier sesión. Llama a `ejecutar_escenario` (módulo ya existente, sin cambios) y convierte `TiempoExcedido` en 503 `TIEMPO_EXCEDIDO`.
  3. `app/schemas/laboratorio.py`: cuerpo con rangos de config y salida tipada por sección.
  4. Config: claves `laboratorio_semilla_*`, `laboratorio_n_*_defecto`, `laboratorio_radio_*`, `laboratorio_k_nuevos_*` (límites y valores por defecto del cuerpo).
  5. `app/core/errores.py`: `TiempoAgotado` (503, `TIEMPO_EXCEDIDO`).
- **Por qué:** el contrato manda; el endpoint es síncrono por decisión de la especificación (tope de 20 s, sin guardar nada), no pasa por `trabajos.py`. Alternativa descartada: un trabajo en segundo plano, que exigiría consultar estado sin aportar nada, porque no se guarda corrida.
- **Archivos tocados:** `docs/CONTRATO_API.md` (sección nueva), `app/core/config.py`, `app/core/errores.py`, `app/api/main.py` (registro del router), `app/api/routers/laboratorio.py` y `app/schemas/laboratorio.py` (nuevos), `tests/web/test_permisos.py` (fila de la nueva ruta en la tabla ruta × rol), `tests/web/test_laboratorio_limites.py` (nuevo: 503, rangos de barrido, NaN).
- **Impacto:** API nueva; sin cambios de esquema ni migración; no escribe en `data/app.db`, no crea corridas ni eventos.
- **Verificación:** `tests/web/test_laboratorio.py` 31/31; `test_laboratorio_limites.py` 8/8; `pytest -q` completo 529 pasan. Peor caso medido (60 paraderos, 400 personas, 4 fincas, agrupar y barrido de 12 valores): unos 6 s, bajo el tope de 20 s.
- **Horas:** estimadas — · reales —
- **Pendientes / riesgos:** frontend (`frontend/src/app/pages/laboratorio.ts`) y manual; `personas_por_finca` sale como texto `"finca:personas"` (decidido por el módulo, sin cambiar); el cómputo bloquea un hilo del servidor hasta 20 s; `costo_minuto_persona` fuera del laboratorio (según la corrección 2 de la especificación).
- **Commit:** pendiente

### BIT-022 · 2026-12-09 · Recuperar personas del maestro por municipio y nombre de paradero
- **Tipo:** mejora (datos)
- **Requerimiento / tarea:** revisión del proyecto: solo 415 de 1.160 personas (35,8 %) entraban al cálculo.
- **Qué se hizo:**
  1. ETL (`build_tables`): si la ruta del maestro no está en el catálogo (FACA2, MADRID4, ROSAL1...), se busca el paradero del mismo
     nombre en el mismo municipio (`municipio_de_ruta`: primeras `cruce_municipio_letras`=4 letras de la ruta) entre las variantes LABORAL
     con coordenada. Si el nombre tiene dos coordenadas distintas en el municipio es ambiguo y no se usa. `cruce_por_municipio` lo apaga.
  2. `empleados.cruce` ('ruta' | 'municipio'): las tarifas solo cubren las rutas del catálogo. `costo_red_actual` y `red_actual_filas`
     se calculan solo con las personas de cruce 'ruta' y se guarda `red_actual_personas`.
  3. Simulación: si hay más personas simuladas que las cubiertas por la red actual, `diferencia_pct` es null con una advertencia
     (antes habría comparado 6,6 M contra el costo de 2,4 veces más gente). El aviso del maestro se reescribió.
  4. El reporte de reconciliación cuenta las recuperadas y las que siguen fuera.
- **Por qué:** 616 de las 778 filas fuera tenían un paradero con nombre ya conocido y ningún nombre del catálogo tiene dos coordenadas
  (0 de 130). Descartado: cruzar solo por nombre sin municipio (+49 filas, pero con riesgo de nombres genéricos como CENTRO en otro
  pueblo); inventar tarifas para las rutas FACA2/MADRID4 (no hay dato: no se compara).
- **Archivos tocados:** `app/etl/{build_tables,normalize}.py`, `app/services/{importar,simulacion}.py`, `app/core/config.py`,
  `tests/test_recuperar_personas.py`, `tests/web/{test_importar_simular,test_revision}.py`, `docs/CONTRATO_API.md`, `AGENTS.md`,
  `manual/MANUAL_ADMINISTRADOR.md`.
- **Impacto:** el ETL pasa de 473 a 1.052 filas (415 → 973 personas, 83,9 %); sin cambio de esquema ni migración. Quien ya tenga
  `data/app.db` debe volver a importar (crea las personas y paraderos que faltan sin pisar nada; la `red_actual_*` se refresca).
- **Verificación:** 460 pruebas pytest (6 nuevas: municipio, otro municipio, parada desconocida, reporte, apagado), `ruff`. Datos reales
  (calles, 1,5 min de parada, 60 min): 973 personas en 79 paraderos; ida 27 buses / 12,00 M (24 de 40 plazas, ocupación 94,4 %, máx. 59,5
  min); agrupando fincas 26 rutas / 27 buses / 11,98 M (−0,1 %: con más gente casi no ayuda). 7 personas sin servicio (PUENTE CARTAGENITA).
  Hay paraderos con 81 (OBANDO), 71 y 64 personas.
- **Pendiente:** el costo de la red actual de las 973 personas (hace falta la tarifa de las rutas FACA2, MADRID4...); los 206 que siguen
  fuera (Suba, La Punta y ~18 nombres); el límite de flota (la simulación pide 24 buses de 40 plazas y hoy hay 3); el front aún no
  muestra cuántas personas son recuperadas.
- **Horas:** estimadas 4 · reales ~2.
- **Commit:** 81ce1d1 (incluido en el commit del laboratorio)

### BIT-021 · 2026-12-09 · Tiempo de parada y claridad de la velocidad en modo carretera
- **Tipo:** corrección
- **Requerimiento / tarea:** revisión del proyecto (validez del modelo): el tiempo de viaje no contaba el tiempo que el bus se detiene
  a recoger gente, y el campo «Velocidad» de la pantalla parecía influir cuando en carretera no cambia nada.
- **Qué se hizo:**
  1. `tiempo_parada_min` (config, 1,5 por defecto): `Metrica` suma esos minutos a cada tramo entre puntos distintos, en `min`, `d` (en km
     equivalentes) y `recorrido`; los km reales no cambian. Una ruta de n paraderos suma n × tiempo (n-1 tramos entre paraderos + el
     último hacia la finca). Es una constante por tramo, así que no altera el orden óptimo de las paradas.
  2. La corrida guarda `parametros.tiempo_parada_min` y, en carretera, `factor_tiempo`.
  3. Front: la velocidad se rotula «solo en línea recta» y el resultado de una corrida en carretera dice que la velocidad no interviene
     y cuántos minutos de parada se contaron.
- **Por qué:** sin parada, una ruta de 12 paraderos no gasta un minuto subiendo gente y el tope de 60 min se cumple con un modelo
  optimista. El valor por defecto es 1,5 min, un SUPUESTO sin medir (~30 s de detención + ~6 personas por paradero × ~10 s; en los datos hay 5,8 personas por paradero): dejarlo en 0 daba rutas que no gastan un minuto en recoger gente. Debe calibrarlo el negocio cronometrando una ruta real. Las pruebas lo fijan en 0 (conftest).
  Alternativas descartadas: parámetro por corrida (obliga a pasarlo por todos los `metrica()` y la API; es de calibración, no de uso
  diario); parada solo en el origen del tramo (asimétrico, rompe el supuesto de ahorros y 2-opt).
- **Archivos tocados:** `app/core/config.py`, `app/services/{distancia,simulacion}.py`, `frontend/src/app/{core/models.ts,pages/simulador.ts,shared/corrida-resultado.ts}`,
  `docs/CONTRATO_API.md`, `tests/test_tiempo_parada.py`, `tests/web/{test_importar_simular,test_revision}.py`.
- **Impacto:** con 1,5 min la base sigue en 14 buses / 5,84 M pero la ruta más larga llega a 58,4 de 60 min; contrato: dos claves nuevas en `parametros`; sin migración (no toca el esquema).
- **Verificación:** 454 pruebas pytest, 94 del front, `ruff`. Datos reales (calles, 413 personas, 60 min, base 14 buses / 5,84 M):
  parada 1 min → 14 / 5,84 M (máx. 58,3 min); 2 min → 15 / 6,16 M (+5,4 %); 3 min → 15 / 6,22 M (+6,5 %). Con factor de tiempo 1,3:
  0 min → 15 / 6,16 M; 3 min → 18 / 7,08 M (+21 % sobre la base). Con 1 min la ruta más larga ya llega a 58,3 de 60: el costo sube en
  cuanto el tiempo de parada real sea mayor.
- **Pendiente:** el valor real de la parada y el factor de tiempo (medir una ruta real con reloj o GPS); ocultar la velocidad según el
  modo cuando la API lo exponga.
- **Horas:** estimadas 3 · reales ~1,5.
- **Commit:** 81ce1d1 (incluido en el commit del laboratorio)

### BIT-020 · 2026-12-09 · Equipo de agentes del proyecto y protocolo matemático
- **Tipo:** docs
- **Requerimiento / tarea:** montar el equipo de agentes (plugin `equipo`) para este proyecto y el protocolo de rigor matemático, a partir del grafo de conocimiento y la checklist compartida.
- **Qué se hizo:**
  1. `docs/PROTOCOLO_MATEMATICO.md`: la checklist `equipo:protocolo-matematico` (sección optimización combinatoria) aplicada a este repositorio: qué componentes optimizan qué métrica, las seis verificaciones con sus comandos y config, el mínimo de tests y los límites de datos que acompañan cualquier cifra.
  2. `.claude/agents/` (versionado): `optimizador-rutas`, `rigor-numerico`, `escritor-tests`, `backend-fastapi`, `frontend-angular` y `auditor-datos`. Los de auditoría solo leen (`rigor-numerico`, `auditor-datos`); el resto escribe, sin commits.
  3. `AGENTS.md`: sección "Cómo se trabaja aquí" lista el equipo y enlaza el protocolo. Las reglas de oro no cambian.
- **Por qué:** el plugin `equipo` es de usuario y no conoce las reglas de este repositorio (baseline en minutos, distancia solo en `distancia.py`, migraciones, datos no versionados). Los agentes de proyecto las llevan en su prompt. Alternativas descartadas: usar los agentes genéricos del plugin sin cambios (no sabrían las reglas 1-9) y meter el protocolo solo en `AGENTS.md` (sería demasiado largo para leerlo en cada sesión).
- **Archivos tocados:** `docs/PROTOCOLO_MATEMATICO.md` (nuevo), `.claude/agents/*.md` (6 nuevos), `AGENTS.md` (sección de equipo), `docs/BITACORA.md`.
- **Impacto:** ninguno en código, datos, API ni esquema. Los agentes nuevos quedan disponibles al abrir una sesión del proyecto.
- **Verificación:** las claves de config citadas (`milp_tiempo_limite_s`, `tiempo_max_viaje_min`, `tolerancia_gap_pct`) y los nombres de tests existen en el repositorio; `.gitignore` cubre `datos/`, `data/`, `logs/` y `venv/`. No se corrieron pruebas porque no hay cambios de código.
- **Horas:** estimadas 2 · reales ~1.
- **Pendientes / riesgos:** los agentes no se han probado en una tarea real; falta decidir si se añade un agente de documentación (`manual/`) y si `/desarrollar` debe llamar a `optimizador-rutas` en vez de `equipo:desarrollar` para cambios de ruteo.
- **Commit:** pendiente (sin commit, según lo pedido).

### BIT-019 · 2026-12-07 · Jornadas, horas extra y regreso del personal (2.4)
- **Tipo:** mejora
- **Requerimiento / tarea:** 2.4 del plan: considerar horas extras y diferencias de jornada para el regreso del personal.
- **Qué se hizo:**
  1. Los turnos están en la hoja `Asistencia_14-18` (no se cargaba): `load_master` la lee y `jornada_por_persona` toma la jornada
     más frecuente de cada persona (solo asistencias confirmadas; empate: la menor).
  2. Tabla `jornadas` + `personas.jornada_id` + `corrida_rutas.sentido/hora` (migración v6); CRUD `/api/jornadas`; la importación
     crea las jornadas y asigna la de cada persona sin pisar la existente.
  3. `app/services/jornadas.py`: `simular_por_jornada` corre el simulador por (hora, sentido). La ida agrupa por entrada, el regreso por
     salida y el regreso recorre la ida del grupo al revés. `jornada_espera_max_min` junta horas cercanas.
  4. `sentido` (`ida`/`regreso`/`ambos`) y `jornadas` en el simulador y los trabajos; indicadores `costo_ida`, `costo_regreso`,
     `horas_extra_personas`, `personas_hora_extra`, `costo_regreso_hora_extra`, `personas_sin_jornada`.
  5. Front: página Jornadas, jornada en Personas, selectores de sentido y jornada en el simulador, columna «Sentido y hora», indicadores
     y mapa del regreso (sale de la finca).
- **Por qué:** quienes salen tarde (15:30, 16:45) no pueden compartir el bus de las 14:00; hasta ahora solo se simulaba la ida de un turno.
  Alternativas descartadas: inventar un recargo por hora extra (no hay dato: se reportan horas y el costo de esos regresos); resolver
  el regreso con un modelo propio (con la métrica simétrica sería la ida invertida, solo cambia la composición de los grupos); fijar
  la jornada por día (la fuente es una semana; se usa la más frecuente).
- **Archivos tocados:** `app/services/{jornadas,simulacion,importar,escenarios,trabajos}.py`, `app/etl/load_master.py`,
  `app/api/routers/{recursos,simulador}.py`, `app/api/main.py`, `app/db/{modelos,migraciones}.py`, `app/schemas/{recursos,simulador}.py`,
  `app/repository/corridas.py`, `app/core/config.py` (`jornada_horas_normales`, `jornada_espera_max_min`), frontend (`jornadas.ts`,
  `personas.ts`, `simulador.ts`, `corrida-resultado.ts`, `mapa-ruta.ts`, `catalogos.service.ts`, `models.ts`, rutas y menú), pruebas, contrato, plan, `AGENTS.md`.
- **Impacto:** esquema v5 → v6 (copia previa automática); contrato nuevo (`/api/jornadas`, `sentido`, `jornadas`, `jornada_id`); importar crea
  6 jornadas y asigna 384 personas (31 quedan sin jornada); por defecto nada cambia (ida sin jornadas).
- **Verificación:** 446 pruebas pytest (nuevas: horas extra, jornada típica, simulación por jornada y sentido, API, migración v6 desde
  bases v0 y v5 con datos, importación idempotente, sintéticas con jornada), 94 del front, `ruff`, `ng build`. Datos reales (calles, 25 km/h,
  60 min, 413 personas): ida de siempre 14 buses / 5,84 M; ida por jornada 17 / 6,64 M (+13,7 %; 19 personas entran a las 02:00); regreso por
  jornada 23 buses / 8,39 M, de los cuales 2,21 M son regresos con horas extra (56 personas, 114,25 personas-hora); con espera de 30 min el
  regreso baja a 21 buses / 7,76 M (−7,5 %); ida y regreso con fincas agrupadas 36 buses / 13,77 M (30 min: 13,14 M).
- **Horas:** estimadas 30 · reales ~4.
- **Pendientes / riesgos:** la jornada es la más frecuente de una sola semana (14-18 de septiembre) y 31 personas no tienen jornada (forman su
  propio grupo y suben el costo); la espera máxima no mide cuánto espera cada persona; reutilizar un bus entre ida y regreso queda fuera;
  qué mide la tarifa (viaje, día o mes) y el recargo por hora extra siguen sin respuesta; `ambos` no se compara con la red actual.
- **Commit:** `14af078`

### BIT-018 · 2026-12-07 · Clusters de fincas y rutas de varias fincas (2.2)
- **Tipo:** mejora
- **Requerimiento / tarea:** 2.2 del plan: clusterizar las fincas del KML y permitir rutas de varios paraderos a varias fincas.
- **Qué se hizo:**
  1. `app/services/clusters.py`: `agrupar_fincas` (enlace completo: diámetro ≤ `cluster_radio_km`, hasta `cluster_max_fincas`; determinista).
  2. `simulador_rutas.simular(..., clusters=)`: cada finca se resuelve primero sola; luego `_Fusionador` une rutas de fincas
     distintas del cluster si baja el costo y nadie pasa del tiempo máximo (por persona, de su paradero a su finca; orden de
     descarga por fuerza bruta, paraderos con `orden_hacia_destino`). Columnas nuevas `finca_ids` y `personas_por_finca`.
  3. `agrupar_fincas` en `/simulador/ejecutar` y `/trabajos`; `GET /api/clusters`; migración v5 (`corrida_rutas.fincas`).
  4. La importación crea las demás fincas del KML (67 más) sin personas.
  5. Front: casilla «Agrupar fincas cercanas», columna Finca con «A (36) → B (1)» y mapa con todas las fincas de la ruta.
- **Por qué:** YARUMO y sus dos sectores están a ~1 km y se simulaban por separado: buses a medio llenar. Alternativas
  descartadas: extender Clarke-Wright con paradas de descarga (mucho código y no garantiza no subir el costo); k-medoides
  (exige fijar k); capacidad por tramo (aquí todos suben antes de que baje alguien, el tramo de mayor carga es el total).
- **Archivos tocados:** `app/services/{clusters,simulador_rutas,simulacion,importar,trabajos}.py`, `app/api/routers/{clusters,simulador}.py`,
  `app/api/main.py`, `app/db/{modelos,migraciones}.py`, `app/schemas/simulador.py`, `app/repository/corridas.py`, `app/core/config.py`,
  frontend (`simulador.ts`, `corrida-resultado.ts`, `mapa-ruta.ts`, `models.ts`), pruebas, `docs/CONTRATO_API.md`, plan, `AGENTS.md`.
- **Impacto:** esquema v4 → v5 (copia previa automática); `GET /api/clusters`; `parametros` de un trabajo trae `agrupar_fincas`.
  Importar ahora crea 70 fincas en vez de 3 (las demás sin personas; no cambian ninguna simulación).
- **Verificación:** 407 pruebas pytest (nuevas: agrupación, fusión multi-finca contra casos armados, API, migración v5 desde bases v0 y v4
  con datos), 92 del front, `ruff` limpio, `ng build`. Datos reales (calles, 25 km/h, 60 min), sin agrupar → agrupando:
  14 → 12 buses, costo 5.840.000 → 5.210.000 (−10,8 %), ocupación 86,8 → 94,3 %, minutos promedio 27,8 → 29,0, máximo 51,3 → 59,3
  (límite 60), 2 rutas con varias fincas (clusters `[[YARUMO, LAURELES, PAPIROS]]`). Tiempo de cálculo 0,7 s → 3,2 s.
- **Horas:** estimadas 24 · reales ~4.
- **Pendientes / riesgos:** fusionar con reubicación de paraderos entre fincas; rutas de más de 12 paraderos no se fusionan;
  modo MILP multi-finca; otras fincas del KML no tienen personas, así que solo YARUMO y sus sectores se benefician hoy.
  Los minutos máximos suben (acercándose al tope): es el costo de compartir bus. El ahorro compara contra simulación por finca, no contra la red actual.
- **Commit:** `1a97cff`

### BIT-017 · 2026-12-07 · Revisión del simulador y del orden: minutos, orden exacto por ruta y variante con tiempo de viaje
- **Tipo:** mejora + corrección
- **Requerimiento / tarea:** revisión a detalle del modelo (criterio del orden, Clarke-Wright, costo sin distancia, validación de heurísticas contra MILP y del óptimo de 12 paradas). Pedido por el usuario en cinco puntos.
- **Qué se hizo:**
  1. **Orden de paradas en minutos** (`orden_paradas.py`, `distancia.py`): la heurística y el óptimo exacto (`baseline_orden.py`) minimizan `Metrica.d` (minutos), no km. Razón: el límite de la ruta y el tiempo del pasajero son minutos. `evaluar_orden` mide gap y mejora en minutos y reporta km reales.
  2. **Orden exacto por ruta en el simulador** (`simulador_rutas._secuenciar`, `optimizador_milp.py`): Clarke-Wright, voraz y MILP devuelven cada ruta con el orden Held-Karp hacia la finca (`orden_hacia_destino`, hasta `max_paradas_secuencia_exacta` = 12). Antes salía en el orden de concatenación. La factibilidad durante la construcción sigue con ese orden, que es una cota superior: no se rompe nada, pero puede rechazar fusiones que con el orden exacto cabrían.
  3. **Variante con tiempo de viaje** (`simulador_rutas._Evaluador`, `costo_objetivo`): costo = buses + `costo_minuto_persona` × minutos-persona (cada pasajero, desde su paradero hasta la finca). Config `costo_minuto_persona` = 0 por defecto: el modelo original queda idéntico. Se usa en Clarke-Wright, en la selección de `construir_rutas_mejor` y en las columnas del MILP. El voraz construye por cercanía y no optimiza costo, así que solo participa en la comparación final.
  4. **`comparar_metodos.py`**: la columna `km` era km equivalentes en modo carretera; ahora son km reales y `minutos_max` son minutos reales.
  5. **Nuevo `scripts/barrer_costo_minuto.py`**: barrido de λ para elegir el valor.
- **Por qué:**
  - Minutos y no km: con `d` como criterio, el gap en minutos de las 14 rutas con óptimo exacto baja de medio 0,64 % (máx. 3,72 %) a 0 %. El costo en km sube solo 0,8 km en LABORAL (480,3 → 481,1) y 0,7 km en FESTIVO.
  - Orden exacto: Clarke-Wright dejaba rutas con orden mejorable. Ejemplo: la ruta de finca 86 con paraderos 241, 415, 459, 462, 438 pasa de 57,3 a 44,0 min solo reordenando. Partición y costo de buses no cambian. En la instancia de referencia de 40 paraderos el km baja de 286,6 a 267,4 (−6,7 %).
  - Variante λ: alternativa al costo de buses que mide el tiempo del pasajero. Alternativas descartadas: penalizar km totales (no representa el tiempo del pasajero) y restringir el tiempo por pasajero (cambia la regla de factibilidad, decisión que no tomó el usuario).
- **Archivos tocados:** `app/services/{distancia,orden_paradas,baseline_orden,simulador_rutas,optimizador_milp}.py`, `app/core/config.py` (`max_paradas_secuencia_exacta`, `costo_minuto_persona`), `scripts/{comparar_metodos,barrer_costo_minuto}.py`, `tests/{test_orden_paradas,test_simulador_rutas}.py`, `AGENTS.md` (reglas 1-2, simulador, referencia de verificación), `data/simulador/{mejor_propuesta,rutas_simuladas}.csv` (regenerados; `mejor_propuesta_dedup.csv` quedó sin regenerar).
- **Impacto:** sin cambio de esquema ni de API (no hay migración). El simulador web muestra rutas con orden exacto y km reales; los totales de costo no cambian con λ = 0. `costo_minuto_persona` no se expone en la API.
- **Verificación:**
  - `pytest`: 387 pruebas verdes (incluye orden exacto contra fuerza bruta, la fórmula de minutos-persona, referencias de Clarke-Wright reescritas: misma partición y costo, km ≤ antiguo).
  - `ruff`: limpio.
  - `evaluar_baseline.py`: 14/14 rutas en el óptimo, gap 0 % (en minutos).
  - `comparar_metodos.py` (60 s): voraz sin tope 7.197.000 (17 buses); voraz con tope 6.361.000; Clarke-Wright 6.613.000; MILP 6.298.000 con gap de HiGHS 3,8 % (no probado óptimo). Con 300 s: misma solución, gap 3,3 %.
  - Cota del óptimo para rutas de 13 a 44 paradas (MTZ con HiGHS, 60 s, 14 variantes únicas): solo la de 14 paradas se prueba óptima (gap 0 %). En las demás la cota inferior es débil y el gap de la heurística queda **acotado por arriba**, no medido: entre 4,8 % (43 paradas), 27 % (42 paradas) y 27,8 % (19-20 paradas). Además, en las rutas de 42 paradas el MTZ no halla una solución mejor que la heurística en 60 s.
  - Barrido λ (`barrer_costo_minuto.py`): ver tabla en esta entrada.
- **Barrido λ (COP por minuto-persona), totales de los 3 buses de la red actual:**

  | λ | CW buses | CW min-persona | voraz buses | voraz min-persona | mejor objetivo |
  |---|---|---|---|---|---|
  | 0 | 6.613.000 | 12.338 | 6.361.000 | 10.267 | voraz 6.361.000 |
  | 25 | 6.126.000 | 9.932 | 6.361.000 | 10.267 | CW 6.374.302 |
  | 100 | 6.424.000 | 9.816 | 6.361.000 | 10.267 | voraz 7.387.652 |
  | 400 | 6.298.000 | 9.620 | 6.361.000 | 10.267 | CW 10.146.160 |

  Lectura: el costo de buses domina; los minutos-persona solo bajan 2 % (9.816 → 9.620) aunque λ pase de 100 a 400. Con λ = 25 la solución de Clarke-Wright cuesta menos en buses **y** en minutos que cualquier resultado con λ = 0. La ruta más larga en todas las corridas: 58,5 min (límite 60).
- **Horas:** estimadas no registradas · reales no registradas.
- **Pendientes / riesgos:**
  1. Factibilidad de Clarke-Wright con el orden exacto dentro de la construcción (hoy es cota superior: puede perder fusiones). Medir cuántas se ganan antes de implementarlo.
  2. El MILP no prueba optimalidad con 300 s en la finca 86 (72 paraderos): el "óptimo" es sobre el banco y no está probado. Cota inferior ≈ 6,09 M con el gap de HiGHS.
  3. La cota MTZ para 13–44 paraderos es débil; certificar el gap exige un método más fuerte (o más tiempo).
  4. λ es una decisión de negocio (valor de un minuto de trabajador): sin dato, el valor por defecto es 0. No se expone en la API.
  5. Cambio de criterio del orden: en carretera los km de cada ruta pueden subir levemente (+0,8 km en LABORAL) a cambio de minutos.
  6. Pendiente de verificación: el MILP con λ > 0 no se barrió.
- **Commit:** `35b6623`

### BIT-016 · 2026-12-07 · Escenarios de personal alto y bajo (2.3)
- **Tipo:** mejora
- **Requerimiento / tarea:** 2.3 del plan (`docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md`) y C8 (línea base escalada).
  Incluye la corrección C11 del front (nombres guardados en «Sin servicio»), sin entrada propia hasta ahora.
- **Qué se hizo:**
  1. `app/services/escenarios.py`: `escalar_empleados` (por finca-paradero `n × factor`, parte decimal redondeada al
     azar con semilla propia de la celda; quita personas al azar o agrega sintéticas `SINT-…`) y `costo_red_escalada`.
  2. Modelo `Escenario` + `corridas.escenario_id` + migración v4 (idempotente) + `escenario_factor_max` en config.
  3. API `/api/escenarios` (CRUD admin; lectura para todos) y `/{id}/comparar`; `escenario_id` en
     `/simulador/ejecutar` y `/simulador/trabajos`; snapshot en `parametros.escenario`.
  4. La importación guarda `red_actual_filas` (personas, capacidad, tarifa y finca por fila REGULAR) para escalar la red.
  5. Frontend: página Escenarios (lista, alta con factor por finca, comparación con `ocupacion_pct` primero) y
     selector de escenario en el simulador (`?escenario=<id>` desde la lista).
- **Por qué:** comparar un año de personal alto o bajo contra la red actual. Alternativas descartadas: redondeo fijo
  (sesga todas las celdas igual), solo permitir factor ≤ 1 (el usuario quiere probar crecimiento), escenario con
  FK desde la corrida (rompería el histórico al borrar: se guarda snapshot).
- **Archivos tocados:** `app/services/{escenarios,simulacion,importar,trabajos}.py`, `app/db/{modelos,migraciones}.py`,
  `app/api/routers/{escenarios,simulador}.py`, `app/api/main.py`, `app/schemas/{escenarios,simulador}.py`,
  `app/repository/corridas.py`, `app/core/config.py`, `frontend/src/app/{pages/escenarios.ts,pages/simulador.ts,
  core/models.ts,app.ts,app.routes.ts,shared/corrida-resultado.ts}`, pruebas, `docs/CONTRATO_API.md`, `AGENTS.md`.
- **Impacto:** esquema v3 → v4 (copia previa automática); contrato: `escenario_id`, `/api/escenarios`, parámetro
  `red_actual_filas`. Hay que reimportar los datos locales para que un escenario compare con la red actual; sin
  eso `costo_red_actual` queda en `null` con aviso. `parametros` de un trabajo ahora incluye `escenario_id`.
- **Verificación:** 378 pruebas pytest (incluye 12 del escalado, 12 de la API, migración v4 desde bases v0 y v3 con
  datos), 90 pruebas del front, `ruff` limpio, `ng build` sin errores. Con los datos reales (base temporal) `red_actual_filas` trae 18 filas, suma 6.604.600 (igual a `costo_red_actual`) y 399 personas.
- **Horas:** estimadas 28 · reales ~6.
- **Pendientes / riesgos:** modo `lista` diferido; la red escalada es una aproximación (un bus por fila); si una ruta
  tiene varias filas REGULAR cada una cuenta las personas de la ruta; sin probar en el navegador con datos reales.
- **Commit:** `fb0221c`

### BIT-015 · 2026-12-07 · Orden de paradas para calles: Or-opt, 2-opt con inicio libre y varios inicios
- **Tipo:** mejora (algoritmo)
- **Requerimiento / tarea:** consecuencia de BIT-014: con distancias de calles el gap de la heurística subió
  de 0,38 % a 1,08 % (máximo 14,47 %).
- **Qué se hizo** (`app/services/orden_paradas.py`):
  1. **2-opt con inicio libre:** antes no podía invertir el prefijo del camino, pero en un camino abierto el
     primer paradero también es libre.
  2. **Or-opt:** mueve tramos de 1 a 3 paradas a otra posición, con o sin invertirlos; alterna con 2-opt hasta
     que ninguno acorte el camino.
  3. **Varios inicios:** vecino más cercano desde los `orden_inicios_max` (8, config) paraderos más alejados
     del centroide; se queda el camino más corto (empate por índices: determinista).
  Nueva `ordenar_por_matriz(dist)` (función pura, probada con matrices tipo calles).
- **Por qué:** la métrica de calles no es euclídea y 2-opt desde un solo inicio se queda en óptimos locales
  malos. Alternativas descartadas: Held-Karp para todo (no escala: 44 paradas), solver MILP para el orden
  (desproporcionado), Lin-Kernighan completo (más código sin necesidad aparente: ya se llega al óptimo).
- **Medición (regla 2), `scripts/evaluar_baseline.py`, 14 variantes con óptimo exacto (≤12 paradas):**
  | | Antes | Ahora |
  |---|---|---|
  | Línea recta | 12/14 · medio 0,38 % · máx 4,38 % | **14/14 · 0 % · 0 %** |
  | Carretera | 12/14 · medio 1,08 % · máx 14,47 % | **14/14 · 0 % · 0 %** |
  Km totales de la heurística (variantes sin duplicar): carretera LABORAL 486,0 → 480,3 km (−1,2 %),
  FESTIVO 198,3 → 191,8 km (−3,3 %); recta LABORAL 324,2 → 322,4 km, FESTIVO 113,9 → 112,6 km.
  Convergencia en las 28 variantes (hasta 44 paradas, carretera): 1 inicio 1783,67 km · 3 inicios 1782,58 ·
  8 inicios 1782,58 · 30 inicios 1782,20 (8 ya está a 0,02 % de lo que da probar 30); tiempo total 0,4 s.
- **Archivos tocados:** `app/services/orden_paradas.py`, `app/services/baseline_orden.py` (docstring),
  `app/core/config.py` (`orden_inicios_max`), `tests/test_orden_paradas.py` (+7 pruebas), `AGENTS.md`.
- **Impacto:** cambia el orden de visita calculado (ETL/mapa estático/baseline). No toca esquema ni API.
  Las rutas del simulador no cambian: su orden sale de Clarke-Wright/MILP, no de esta heurística.
- **Verificación:** pytest verde, ruff limpio; en matrices aleatorias tipo calles (n=8, 60 instancias) el
  nuevo método tiene menor gap medio y máximo que NN+2-opt y cae en el óptimo en ≥54 de 60.
- **Horas:** estimadas 4 · reales ~1,5
- **Pendientes / riesgos:** (1) no se puede probar contra el óptimo en rutas de más de 12 paradas (hay hasta
  44): solo se sabe que más inicios mejoran apenas (0,02 %), lo que sugiere que está cerca pero no lo prueba;
  una cota inferior (árbol de expansión mínima) lo acotaría. (2) El orden usa km promedio de ambos sentidos.
- **Commit:** `50796d0`

### BIT-014 · 2026-12-07 · Distancia por carretera con motor propio (Valhalla) en el optimizador y el mapa
- **Tipo:** mejora (algoritmo, datos, esquema, API, frontend)
- **Requerimiento / tarea:** pedido del usuario: rutas por carreteras reales, con motor propio, y que el
  optimizador use esas distancias (las rectas podían estar sesgando los resultados).
- **Qué se hizo:**
  - **Motor:** `pyvalhalla` (Valhalla dentro de Python, sin Docker ni servidor) con el extracto de Colombia de
    Geofabrik (335,6 MB en `datos/osm/`), mapas construidos en `data/valhalla/tiles/` (~450 MB, 72 s) con
    `scripts/construir_mapa_vial.py`. Perfil `bus`.
  - `app/services/carretera.py`: matriz km/segundos y polilínea; cache SQLite (`data/cache/carretera.db`,
    regenerable) con huella del mapa (si se reconstruye, la cache se descarta sola); promedia los dos
    sentidos de cada par (los algoritmos asumen simetría); par sin ruta = inalcanzable.
  - `app/services/distancia.py`: nueva `Metrica` (modo `carretera` o `haversine`). El optimizador mide en
    «km equivalentes» = minutos del motor × velocidad configurada, así sus límites no cambian de forma y en
    carretera significan «los minutos del motor caben en el tiempo máximo». Los km y minutos reportados son
    los reales. `simulador_rutas`, `optimizador_milp`, `orden_paradas`, `baseline_orden` y `recorrido` ya no
    llaman a haversine para medir rutas (siguen usándolo para geometría pura: centroide y atípicos).
  - Si no hay mapa vial o el motor falla: línea recta + advertencia en la corrida; nunca falla por eso.
  - Esquema **v3**: `corrida_rutas.geometria` (JSON, NULL en corridas viejas); `parametros.modo_distancia`.
    La migración es idempotente y las bases sin versión se aceptan aunque les falte la columna que una
    migración agrega (`Migracion.agrega`; antes habrían sido rechazadas).
  - Mapa: dibuja el trazado por calles de la corrida; sin geometría, líneas rectas como antes.
- **Por qué (y alternativas):** motor propio = sin límites de uso, sin enviar coordenadas a terceros y sin
  internet. Docker/OSRM descartado: no está instalado y pide WSL/admin. Cambiar solo el dibujo descartado: el
  optimizador decidía con distancias irreales.
- **Resultados con datos reales (los 3 fincas, 471 personas):**
  | | Línea recta | Carretera |
  |---|---|---|
  | Rutas / buses | 15 / 15 | 15 / 15 |
  | Costo total | 6.361.000 | 6.361.000 |
  | Km medio por ruta | 15,5 | 25,5 (×1,7; entre ×0,83 y ×2,37) |
  | Minutos medios / máximo | 37,3 / 58,4 | 31,7 / 58,5 |
  | Rutas con el mismo conjunto de paraderos | 5 de 15 | 5 de 15 |
  El costo y el número de buses **no cambian**, así que la conclusión económica se mantiene; **la composición
  de 10 de 15 rutas sí cambia**. Otros hallazgos: (1) los km reales son ~70 % mayores que los rectos; (2) el
  motor da tiempos más cortos que los 25 km/h supuestos (Valhalla usa velocidades de vía), así que ese
  supuesto absorbía el rodeo: conviene calibrar `carretera_factor_tiempo` con tiempos reales de los buses;
  (3) la heurística de orden de paradas empeora con la métrica de calles: gap medio 0,38 % → 1,08 %, máximo
  4,38 % → 14,47 %, aunque sigue en el óptimo en 12/14 rutas. La referencia de AGENTS.md ahora trae ambas.
- **Archivos tocados:** `app/services/{carretera,distancia,simulador_rutas,optimizador_milp,orden_paradas,
  baseline_orden,simulacion}.py`, `app/db/{modelos,migraciones,esquema}.py`, `app/schemas/simulador.py`,
  `app/repository/corridas.py`, `app/core/config.py`, `scripts/construir_mapa_vial.py`, `requirements.txt`,
  `frontend/src/app/{core/models.ts,shared/mapa-ruta.ts,shared/mapa-ruta.spec.ts}`, `docs/CONTRATO_API.md`,
  `AGENTS.md`, `tests/{conftest,test_carretera,test_migraciones}.py`, `tests/web/{test_carretera_api,
  test_importar_simular,test_revision}.py`.
- **Impacto:** esquema v2 → v3 (copia previa automática); contrato ampliado (`modo_distancia`, `geometria`);
  por defecto la app usa carretera. Las pruebas fuerzan línea recta (`tests/conftest.py`) y prueban carretera
  con un motor falso; el modo línea recta sigue dando resultados idénticos (pruebas de caracterización).
- **Verificación:** pytest verde y ruff limpio; frontend con pruebas y build; baseline en línea recta
  reproduce 12/14, 0,38 %, 4,38 %; en el navegador, con una base desechable, el mapa dibuja el recorrido por
  calles sobre el terreno.
- **Horas:** estimadas 20 a 28 · reales ~4
- **Pendientes / riesgos:** (1) calibrar el factor de tiempo con datos reales; (2) mejorar la heurística de
  orden de paradas para calles (p. ej. Or-opt) y medir contra el baseline; (3) OSM rural puede tener vías
  faltantes: un paradero sin calle cercana (radio 300 m) queda inalcanzable y sale «sin servicio»; (4) sin
  tráfico ni hora pico; (5) sentidos únicos promediados; (6) `data/valhalla/` pesa ~450 MB y hay que
  reconstruirlo para actualizar calles; (7) `data/app.db` no se tocó en este cambio.
- **Commit:** `1cb3a78`

### BIT-013 · 2026-12-07 · Mapa de rutas con fondo de terreno (Leaflet + teselas gratuitas)
- **Tipo:** mejora (frontend + seguridad)
- **Requerimiento / tarea:** pedido del usuario: ver el terreno de fondo bajo las rutas, con algo gratuito.
- **Qué se hizo:** el mapa de la ruta (`shared/mapa-ruta.ts`), que era un SVG sin fondo, usa ahora Leaflet
  (BSD, gratuito). Tres fondos conmutables con el control de la esquina: **Terreno** (OpenTopoMap, curvas de
  nivel y relieve; por defecto), **Satélite** (Esri World Imagery) y **Calles** (OpenStreetMap). Paraderos
  numerados en orden de visita, línea de recorrido, tramo punteado a la finca, zoom, escala y atribución.
  `Parada` en `models.ts` admite `null` (como dice el contrato en corridas viejas) y los paraderos sin
  coordenadas no se dibujan pero se avisan (cierra la parte de mapa de C11).
- **Seguridad:** el CSP solo permitía imágenes propias; `img-src` se abre únicamente a los servidores de
  teselas, que viven en `mapa_tiles_hosts` (config; regla 5, lo lee `construir_csp`). `connect-src` y
  `script-src` no cambian. Prueba nueva en `test_seguridad.py`.
- **Por qué estas fuentes:** no piden llave ni cuenta. Alternativas descartadas: Mapbox/Google/MapTiler
  (llave y cuota), Stamen/Stadia (llave), teselas propias (cientos de MB, innecesario hoy).
- **Archivos tocados:** `frontend/src/app/shared/{mapa-ruta.ts,mapa-ruta.spec.ts,corrida-resultado.ts}`,
  `frontend/src/{styles.css,app/core/models.ts}`, `frontend/{angular.json,package.json,package-lock.json}`
  (leaflet y @types/leaflet), `app/core/{config,seguridad_http}.py`, `app/api/main.py`,
  `tests/web/test_seguridad.py`, `docs/CONTRATO_API.md`.
- **Impacto:** sin cambios de esquema ni de API. Requiere internet para ver el fondo; sin red el mapa
  muestra igualmente rutas y paraderos sobre gris.
- **Verificación:** pytest 320 pasadas, ruff limpio; frontend 86 pruebas y build; en el navegador, con una
  base desechable y un usuario de prueba, el mapa cargó terreno y, al cambiar, satélite, sin errores de CSP.
- **Horas:** estimadas — · reales ~2
- **Pendientes / riesgos:** (1) **Condiciones de uso:** OpenTopoMap y OpenStreetMap piden uso moderado
  (válido para uso interno; si se publica la app a muchos usuarios conviene un proveedor con plan propio) y
  Esri exige mostrar la atribución, que Leaflet ya muestra. (2) Las teselas se piden a terceros: les revelan
  qué zona se mira, no datos de personas. (3) El mapa estático `data/mapa_rutas.html` (build_map) sigue sin
  fondo; se puede dar el mismo tratamiento si se quiere. (4) Zoom máximo del terreno: 17.
- **Commit:** `796f6c8`

### BIT-012 · 2026-12-07 · `iniciar.bat`: arranque de un clic con recarga
- **Tipo:** mejora (herramienta de uso diario)
- **Requerimiento / tarea:** pedido del usuario: un script que arranque la app, abra el navegador y
  reconstruya el frontend en cada inicio; lo mismo para el backend.
- **Qué se hizo:** `iniciar.bat` (raíz) compila el frontend (`npm install` solo si falta `node_modules`;
  si la compilación falla se detiene en vez de servir una versión vieja) y llama a
  `scripts/iniciar_app.py --abrir --recargar`. Ese script gana dos opciones: `--abrir` (abre el navegador
  cuando `/api/salud` responde; si ya hay una app en el puerto, solo la abre) y `--recargar` (uvicorn
  reinicia el servidor al cambiar archivos de `app/`).
- **Por qué:** los cambios del backend se ven al guardar y los del frontend al volver a ejecutar el .bat.
  Alternativa descartada: `ng build --watch` en paralelo (segunda ventana y más complejidad; se puede
  añadir si se quiere recarga del frontend sin reiniciar).
- **Archivos tocados:** `iniciar.bat`, `scripts/iniciar_app.py`, `AGENTS.md`, `docs/BITACORA.md`.
- **Impacto:** ninguno en datos ni contrato. Solo escucha en 127.0.0.1.
- **Verificación:** servidor con `--recargar` en el puerto 8123: `/api/salud` 200 y `/` sirve el frontend.
  El .bat completo (incluida la compilación y la apertura del navegador) no se ejecutó de punta a punta.
  Efecto colateral: ese arranque aplicó la migración v2 a `data/app.db` real (copia previa
  `data/app.db.v1.20261207-193706.bak`; es lo esperado al arrancar la app tras BIT-011).
- **Horas:** estimadas — · reales ~0,5
- **Pendientes / riesgos:** con `--recargar` el servidor se reinicia al guardar `app/`; un trabajo de
  simulación en curso queda como interrumpido (BIT-011). Para uso sin desarrollo, `iniciar_app.py` sin opciones.
- **Commit:** `796f6c8`

### BIT-011 · 2026-12-07 · Simulación en segundo plano con estado (C9b)
- **Tipo:** mejora (API, esquema, frontend)
- **Requerimiento / tarea:** C9b del plan: que la simulación no bloquee la petición y se pueda ver su estado.
- **Qué se hizo:**
  - Tabla `trabajos` (modelo `Trabajo`, migración **v2**) y `app/services/trabajos.py`: crea el trabajo, lo
    ejecuta en un hilo (`pendiente → ejecutando → terminado | error`), guarda la corrida y la auditoría
    `simular` con el usuario que la pidió.
  - API: `POST /api/simulador/trabajos` (202) y `GET /api/simulador/trabajos/{id}`. `POST /ejecutar` se
    conserva síncrono (scripts y pruebas).
  - Un solo trabajo activo a la vez (409 si hay otro); al arrancar, los trabajos que quedaron activos pasan
    a `error` («El servidor se reinició…») para no bloquear para siempre.
  - Errores de validación llegan al usuario tal cual; los inesperados se registran en el log y llegan como
    mensaje genérico (no se filtran detalles internos).
  - Frontend: la pantalla del simulador pide el trabajo y lo consulta cada segundo hasta que termina
    (se cancela al salir de la pantalla); muestra el error del trabajo si falla.
  - `migraciones.py` importa `app.db.modelos`: sin esa importación, `preparar_base` llamado desde un script
    que no la hiciera vería un `Base.metadata` vacío y sellaría la base sin crear ni verificar nada.
- **Por qué:** con datos reales y el MILP o bancos grandes el cálculo puede pasar de unos segundos; una
  petición HTTP larga se corta en proxies y bloquea la pantalla. Alternativas descartadas: cola externa
  (Celery/RQ: dependencia y proceso extra para un servidor de un solo uso), `BackgroundTasks` de FastAPI
  (sin estado consultable) y un `multiprocessing` (SQLite y el estado compartido no lo justifican hoy).
- **Error encontrado en la verificación (y corregido):** probando la migración sobre una copia de la
  `data/app.db` real (versión 0) falló: la rama «sin versión» ejecuta `create_all`, que ya crea `trabajos`,
  y luego la migración 2 chocaba con «table already exists». Ahora usa `CREATE TABLE IF NOT EXISTS`, hay
  prueba para base sin versión y para base en versión 1, y queda anotado en el docstring de `_v2`.
  Toda migración que cree una tabla debe tolerar que exista.
- **Archivos tocados:** `app/db/{modelos,migraciones}.py`, `app/services/trabajos.py`,
  `app/schemas/simulador.py`, `app/api/routers/simulador.py`, `app/api/main.py`, `docs/CONTRATO_API.md`,
  `frontend/src/app/{core/models.ts,pages/simulador.ts,app.spec.ts,render.spec.ts}`,
  `tests/web/{test_trabajos,test_permisos}.py`, `tests/test_migraciones.py` (las pruebas del mecanismo
  ahora parten de la lista de migraciones vacía y solo las de la v2 usan la real).
- **Impacto:** esquema v1 → v2 (tabla nueva, copia previa automática); contrato ampliado, nada roto.
- **Verificación:** pytest 319 pasadas (+12: 8 de trabajos, 2 de migración, 2 filas de permisos); ruff limpio;
  frontend 85 pruebas y `npm run build` sin errores; migración probada sobre una copia de `data/app.db`
  (versión 2, tabla creada); pruebas de trabajos repetidas 3 veces sin intermitencias.
- **Horas:** estimadas 10 · reales ~3
- **Pendientes / riesgos:** el hilo vive en el proceso: con varios workers de uvicorn el «un solo activo»
  seguiría valiendo (se decide en la base) pero un reinicio de uno marcaría como interrumpidos los trabajos
  de todos; hoy se corre con un solo proceso. No hay cancelación ni progreso porcentual. No se probó en el
  navegador contra datos reales (solo pruebas automáticas).
- **Commit:** `796f6c8`

### BIT-010 · 2026-12-07 · Descompresión de `datos.zip`, organización de `datos/` y `data/` y verificación con datos reales
- **Tipo:** datos (organización) + corrección
- **Requerimiento / tarea:** pedido del usuario: descomprimir el zip, organizar las carpetas para el flujo de
  trabajo y eliminar el zip.
- **Qué se hizo:**
  - `datos/` (insumos): `fincas_sunshine.kml`, `info de rutas a 19-09-2026.xlsx`,
    `rutas y paradas con posicion.xlsx` y `orden_paradas.xlsx` (plantilla manual, solo evaluación, regla 4).
  - `data/`: `app.db` (+`-shm`/`-wal`), `cobertura/`, `cruce/`, `demo/`, `processed/` (7 CSV),
    `reporte_reconciliacion.md`, `simulador/` (3 CSV), `mapa_rutas.html`, `mapa_rutas_excel.html`,
    `mapa_ruta_ejemplo.html`. Se omitió `node_modules` de `demo/` (regenerable, no es parte del flujo).
  - Se comprobó el CRC de los 136 archivos extraídos en su destino final y solo entonces se borró `datos.zip`.
  - `scripts/cruce_fincas.py` escribía junto al script; ahora escribe en `data/cruce/` (crea la carpeta).
  - `app/etl/build_tables.py`: el reporte de reconciliación listaba las variantes fuera del catálogo
    iterando un `set`, así que el orden cambiaba entre ejecuciones; ahora va ordenado. Prueba nueva
    `test_reporte_lista_las_variantes_fuera_del_catalogo_en_orden_estable`.
  - `AGENTS.md`: regla 7 (qué de `data/` no se regenera), estructura de `datos/` y `data/`, scripts, y el
    ejemplo de `mapa_rutas.py` con el nombre exacto (`"PAPIROS"` coincide con varias rutas y sale con error).
- **Por qué:** el flujo necesita insumos reales para validar; `data/app.db` es dato vivo de la app, no salida
  regenerable, y la regla anterior («`data/` es regenerable») era engañosa.
- **Archivos tocados:** `AGENTS.md`, `app/etl/build_tables.py`, `scripts/cruce_fincas.py`,
  `tests/test_build_tables_festivo.py`, `docs/BITACORA.md`.
- **Impacto:** sin cambios de contrato ni de esquema. El reporte solo cambia en el orden de ítems.
- **Verificación con datos reales:** el ETL regenera exactamente los 7 CSV del zip; el simulador da el mismo
  resultado (costo total 6.361.000); `run_etl`, `build_map`, `mapa_rutas`, `cruce_fincas`, `simular_rutas` y
  `evaluar_baseline` terminan en 0; reporte idéntico con tres `PYTHONHASHSEED`; suite 307 pasadas, 0 omitidas.
- **Horas:** estimadas — · reales ~2
- **Pendientes / riesgos:** `data/app.db` no se regenera: respaldarla antes de probar migraciones. La nota de
  cobertura de AGENTS.md («72 filas») contradice `data/cobertura/` (764 personas) y se corrige al integrar.
  El reporte indexa por nombre de ruta: si un nombre existiera en LABORAL y FESTIVO, una variante se ocultaría
  (no ocurre con los datos actuales).
- **Commit:** `a2af4c8`

### BIT-009 · 2026-12-07 · Revisión de `datos.zip` y protección de datos personales
- **Tipo:** datos (análisis) + infraestructura
- **Requerimiento / tarea:** pedido del usuario: revisar la data disponible y decir si se puede avanzar.
- **Qué se hizo:** se extrajo `datos.zip` en una carpeta aislada fuera del proyecto (ruta temporal de la
  sesión, no dentro del repo) y se analizó con Python aislado (`-I`). Se añadió `*.zip` a `.gitignore`.
- **Hallazgos (cifras comprobadas sobre los archivos):**
  - Contenido: `datos/` (4 Excel, KML, diccionario) y `data/` (salidas del ETL y del simulador, `app.db`,
    material de presentaciones con `node_modules`). Sin rutas peligrosas en el zip.
  - **Nueva hoja `Asistencia_14-18`** en el maestro: 2.763 filas, 5 días (14 a 18 sep 2026), 558 personas,
    solo YARUMO (cod 86). Trae `nombre_turno`, `hora_inicio` y `hora_fin`; la marcación del reloj es solo de
    entrada. Salidas: 11:30/12:00 (turno madrugada, entrada 02:00), 13:30/14:00 (base) y 15:30/16:45
    (extendida). La salida base varía por día (14:00 lun/mar/vie, 13:30 mié/jue); la extendida aparece lun a
    jue (60-76 personas/día) y no el viernes. 454 de las 491 filas de YARUMO tienen turno; las 767 de
    LAURELES y PAPIROS no tienen asistencia.
  - Maestro: 1.258 filas, 1.160 personas únicas; solo 476 filas tienen ruta en el catálogo
    (`Rutas_y_Paradas`, 18 rutas); el ETL carga 473 (35,8 %), como ya se sabía.
  - `data/cobertura/paraderos_a_resolver.csv`: 170 combinaciones ruta/paradero con 764 personas que el
    ETL deja fuera; 169 tienen coordenada por nombre de paradero en otra ruta (759 personas por nombre en
    otra ruta, 4 con ruta y paradero) y 1 sin coordenada. Comprobación de plausibilidad: mediana 1,8 km al
    centro del municipio de la ruta; solo 8 paraderos (18 personas) a más de 12 km, uno claramente erróneo
    (PUENTE CARTAGENITA, 93 km, 5 personas); 13 personas de la ruta `LAPUNTA` sin referencia de municipio.
    Esto contradice la nota de AGENTS.md («un mapeo de nombres solo recupera 72 filas»): hay que revisarla
    cuando se integre esta cobertura.
  - `orden_paradas.xlsx` es una plantilla para anotar el orden real: 1.228 filas, ninguna llena.
  - Tarifas: 19 filas (solo 1 FESTIVOS), sin recargo por hora extra ni unidad de la tarifa.
  - KML: 139 elementos (70 puntos, 69 polígonos); incluye Yarumo, Laureles y Papiros.
  - `app.db` del zip: `user_version` 0, 415 personas, 72 paraderos, 4 corridas, 3 fincas, 1 administrador
    activo; probada sobre una copia: `preparar_base` la sella en versión 1 sin tocar datos (BIT-007).
- **Por qué `*.zip` en `.gitignore`:** el zip contiene nombres y cédulas de 1.160 personas; `git add -A`
  lo habría incluido en el siguiente commit.
- **Archivos tocados:** `.gitignore`, `docs/BITACORA.md`. Nada se copió al proyecto (`datos/` y `data/`
  siguen sin existir aquí).
- **Impacto:** ninguno en código ni resultados.
- **Verificación:** lectura directa de cada archivo; `git check-ignore` confirma que `datos.zip` se ignora.
- **Horas:** estimadas — · reales ~1
- **Pendientes / riesgos:** ver las preguntas abiertas del plan; falta decidir si se descomprime en
  `datos/` y `data/` del proyecto y qué hacer con las 764 personas con paraderos resueltos por nombre.
- **Commit:** `a2af4c8`

### BIT-008 · 2026-12-07 · Limpieza del proyecto: código muerto, dependencias, scripts y documentos
- **Tipo:** refactor / limpieza
- **Requerimiento / tarea:** pedido del usuario: «dejar una sola versión funcional», revisar bases de
  datos, scripts y documentación, y dejar solo lo que funciona.
- **Qué se hizo:**
  - Lint: los 10 avisos de `ruff` que arrastraba el proyecto (`zip(x, x[1:])` → `itertools.pairwise`,
    una variable y un import sin usar, un bucle sobre diccionario) y 4 de orden de imports. `ruff`
    queda limpio en `app`, `scripts` y `tests`.
  - Código muerto: `parada_id_por_route_stop` en `build_tables.py` (se calculaba y no se leía) y la
    opción `max_desvio_metros` de config (sin uso; se reintroduce en 2.1 junto con su código).
  - Dependencias sin uso, comprobado con grep y con los tests tras desinstalarlas: `folium`,
    `python-multipart` (no hay formularios ni subidas) y `pillow`; y `playwright` al retirar sus scripts.
  - `scripts/mapa_rutas.py` escribía sus salidas en `datos/` (carpeta de insumos crudos, contra la regla 7)
    y su archivo `mapa_rutas.html` chocaba en nombre con el de `build_map.py`. Ahora escribe en `data/`
    como `mapa_rutas_excel.html` y `mapa_ruta_ejemplo.html`.
  - Por decisión del usuario: se sacaron de git (siguen en disco) `presentacion_avances.pptx` y
    `presentacion_gerencia.pptx` (`.gitignore` ya ignoraba `*.pptx` y nada los referenciaba); se
    eliminaron `docs/presentacion_primera_version.html`, `scripts/generar_presentacion.py` y
    `scripts/capturar_demo.py` (no eran reproducibles: dependían de `data/demo/*.json`, no versionado) y
    los dos `manual/*.fuente.html` (el `.html` es exactamente la fuente con el logo incrustado).
  - Documentación (`AGENTS.md`, `INFORME_CODIGO.md`, plan) actualizada para no citar nada de lo retirado.
- **Por qué:** cada archivo o dependencia sin uso es mantenimiento y confusión: dos mapas con el mismo
  nombre, scripts que no se pueden correr desde el repo, tres copias de cada manual, librerías
  instaladas sin importarse. Todo lo retirado sigue en el historial de git.
- **Revisado y dejado igual:** no existe ninguna base de datos que limpiar (ni `data/app.db` ni otra
  versionada; la única `.db` es la caché de Angular, ignorada). El esquema queda gobernado por las
  migraciones (BIT-007). Los dos scripts de mapas se conservan: `build_map.py` dibuja el recorrido
  calculado del ETL y `mapa_rutas.py` el orden del Excel con las fincas del KML. Los 3 scripts sin
  `--help` (`run_etl`, `build_map`, `cruce_fincas`) ejecutan directamente al invocarlos.
  Las 4 páginas que un análisis simple marcaba como «sin importar» se cargan con `import()` en las rutas.
- **Archivos tocados:** `app/etl/build_tables.py`, `app/core/config.py`, `app/services/{distancia,optimizador_milp,simulador_rutas}.py`,
  `scripts/mapa_rutas.py`, `tests/test_{simulador_rutas,optimizador_milp}.py`, `requirements.txt`,
  `requirements-dev.txt`, `AGENTS.md`, `docs/INFORME_CODIGO.md`, `docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md`;
  eliminados los 5 archivos citados; 2 `.pptx` fuera del índice de git.
- **Impacto:** sin cambio de comportamiento ni de resultados de la app. Quien use el mapa del Excel lo
  encontrará en `data/mapa_rutas_excel.html`. Quien tenga el entorno viejo puede desinstalar las 4 librerías.
- **Verificación:** `pytest -q` → 295 pasan, 11 omitidos; `ruff check` limpio; `pip check` sin conflictos;
  `pip install --dry-run` de ambos requirements resuelve; los 6 scripts con `--help` lo imprimen y los 9
  scripts restantes compilan. **No verificado:** `run_etl`, `build_map`, `cruce_fincas` y `mapa_rutas` de punta
  a punta, porque exigen `datos/` y `data/processed`, que no existen en este equipo (fallan solo por
  eso: `FileNotFoundError` del primer archivo). Frontend sin cambios.
- **Horas:** estimadas — (no estaba en el plan) · reales ~1,5
- **Pendientes / riesgos:** las ramas quedan sin unir (decisión del usuario). `run_etl.py`, `build_map.py`
  y `cruce_fincas.py` no aceptan `--help`. Correr ETL, mapas y baseline en un equipo con `datos/` antes
  de dar la limpieza por validada.
- **Commit:** `a2af4c8`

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
- **Commit:** `b87cf21`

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
- **Commit:** `21cac0b`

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
- **Commit:** `b9927d3`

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
- **Commit:** `63f6f07`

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
- **Commit:** `63f6f07`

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
- **Commit:** `c75f3e5`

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
- **Commit:** `c75f3e5`
