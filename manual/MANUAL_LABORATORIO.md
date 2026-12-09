<img src="img/logo_sunshine_bouquet.png" alt="Sunshine Bouquet" width="240">

# Manual del laboratorio de simulación — Transporte Sunshine

> **Para quién es:** cualquier persona con usuario de la aplicación (lector o administrador) que quiera entender cómo reacciona el modelo de rutas a cambios de velocidad, tiempo máximo, tamaño del grupo o agrupación de fincas, o enseñarlo a otros. No hace falta saber de informática.
> **Qué NO cubre:** el simulador real con los datos de la operación (ver `manual/MANUAL_USUARIO.md`, sección 5); la base de datos, las tarifas reales ni cómo se guardan las corridas; el detalle matemático del algoritmo (ver `AGENTS.md` y `docs/CONTRATO_API.md`).
> Última revisión: 2026-12-09.

> **Estado de las capturas:** este manual aún no tiene capturas de pantalla. Cada lugar donde irá una está marcado como *(captura pendiente)*.

## Índice

0. [¿Qué es esto?](#0-qué-es-esto)
1. [Antes de empezar](#1-antes-de-empezar)
2. [Abrir el laboratorio](#2-abrir-el-laboratorio)
3. [Los controles](#3-los-controles)
4. [Leer el resultado](#4-leer-el-resultado)
5. [Advertencias: lo que no se puede concluir](#5-advertencias-lo-que-no-se-puede-concluir)
6. [Mensajes y qué hacer](#6-mensajes-y-qué-hacer)
7. [Problemas comunes](#7-problemas-comunes)
8. [Anexo técnico](#8-anexo-técnico)

---

## 0. ¿Qué es esto?

El **laboratorio de simulación** es una página de la aplicación para jugar con el modelo de rutas sobre **personas inventadas**. Cada vez que pulsas **Ejecutar** (o cambias un control), la aplicación:

1. Crea un escenario sintético a partir de una **semilla**: fincas, paraderos y personas ficticias.
2. Corre el mismo simulador de rutas que usa la pantalla **Simulador**, en línea recta.
3. Muestra el resultado: rutas, buses, costo, curvas, una tabla de barrido y dos análisis experimentales.

Sirve para **entender el modelo** (qué pasa con el costo si la gente camina más o si el bus es más lento) y para **enseñarlo**. **No reemplaza al simulador real**: no usa los datos de la operación, no tiene tarifas reales y no guarda nada. Para decidir rutas, usa el Simulador con los datos cargados y lee sus advertencias.

### Palabras que vas a ver

| Palabra | Qué significa |
|---|---|
| **Sintético** | Inventado: las personas, paraderos y fincas salen de un generador de números aleatorios. No son personas ni lugares reales. |
| **Semilla** | Número que fija el escenario. La misma semilla y los mismos valores dan siempre el mismo escenario. |
| **Línea recta** | Distancia en línea directa entre dos puntos, sin calles. El laboratorio siempre la usa. |
| **Cluster** | Grupo de fincas cercanas que comparten una ruta. Cada persona baja en su finca. |
| **Barrido** | Repetir la simulación para varios valores de un mismo parámetro y comparar el costo. |
| **Experimental** | Análisis que muestra lo que pasaría, sin aplicarse a la base. La fusión de paraderos y la propuesta de paraderos nuevos son experimentales. |
| **Costo (COP)** | Suma del costo de los buses. No incluye el costo por minuto-persona de la configuración del servidor (ver [sección 5](#5-advertencias-lo-que-no-se-puede-concluir)). |

## 1. Antes de empezar

- [ ] La aplicación está abierta en **http://127.0.0.1:8000** y tienes sesión iniciada (ver `manual/MANUAL_USUARIO.md`, sección 2).
- [ ] Sabes que el laboratorio **no cambia nada**: no crea corridas, no aparece en **Corridas** y no deja registros de auditoría.

> 💡 **Tip:** el laboratorio está disponible para lectores y administradores por igual. No necesitas permisos especiales.

> ⚠️ **Cuidado:** un resultado del laboratorio no es una cifra de la operación. No lo copies a un informe como ahorro real.

## 2. Abrir el laboratorio

1. En el menú de arriba, pulsa **Laboratorio**.
2. La página se calcula sola al abrir, con los valores por defecto. Verás el aviso **Sintético** junto al título.

(captura pendiente)
<!-- CAPTURA PENDIENTE: página Laboratorio al abrir (img/laboratorio-abrir.webp). Marcas: 1 etiqueta Sintético junto al título, 2 aviso de entorno de pruebas, 3 bloque Controles, 4 botón Ejecutar. -->

✅ **Listo cuando** ves el bloque **Resultado** con el aviso **Antes de leer las cifras** y las cinco cifras principales.

## 3. Los controles

Los cambios se recalculan solos a medio segundo de dejar de escribir. **Ejecutar** calcula de inmediato. Los rangos son los del contrato: si escribes algo fuera de rango, el campo queda marcado como inválido, aparece el mensaje debajo del campo y no se envía nada al servidor.

(captura pendiente)
<!-- CAPTURA PENDIENTE: bloque Controles con un campo marcado en error (img/laboratorio-controles.webp). Marcas: 1 campo Semilla, 2 campo Velocidad (km/h), 3 casilla Usar clusters en la solución, 4 selector Parámetro del barrido, 5 botón Ejecutar. -->

### Escenario sintético

| Control | Qué hace | Valor por defecto | Rango |
|---|---|---|---|
| **Semilla** | Fija el escenario. Cambiarla genera otro grupo de personas, paraderos y fincas con el mismo tamaño. | 7 | entero de 0 a 999 999 |
| **Fincas** | Cuántas fincas sintéticas hay. | 3 | entero de 1 a 4 |
| **Paraderos** | Cuántos puntos de subida hay. | 12 | entero de 2 a 60 |
| **Personas** | Cuántas personas inventadas hay. | 60 | entero de 1 a 400 |

### Modelo

| Control | Qué hace | Valor por defecto | Rango |
|---|---|---|---|
| **Velocidad (km/h)** | Velocidad del bus para convertir kilómetros en minutos. Aquí sí cuenta, porque el laboratorio mide en línea recta. | 25 | mayor que 0 y como máximo 150 |
| **Tiempo máximo (min)** | Cada ruta debe caber en este tiempo, incluido el tramo final hasta la finca. Las personas atendidas no pasan de este tiempo. | 60 | mayor que 0 y como máximo 600 |

### Agrupar fincas

| Control | Qué hace | Valor por defecto | Rango |
|---|---|---|---|
| **Usar clusters en la solución** | Si está marcada, la tabla de rutas y las cifras de **Solución** usan fincas agrupadas. Si no, cada finca va por separado. La tabla de agrupamiento muestra siempre los dos costos. | desmarcada | sí / no |
| **Radio de clusters (km)** | Dos fincas pueden compartir ruta si el grupo no mide más que este radio de punta a punta. | 3 | de 0 a 20 |
| **Máx. fincas por cluster** | Cuántas fincas como máximo puede tener un grupo. | 4 | entero de 1 a 4 |

### Experimental: fusión y propuesta de paraderos

| Control | Qué hace | Valor por defecto | Rango |
|---|---|---|---|
| **Radio de fusión (m)** | Dentro de una misma finca, los paraderos a menos de este radio se absorben en el más demandado. | 300 | de 0 a 2 000 |
| **Nuevos paraderos (k)** | Cuántos puntos nuevos propone el análisis de cobertura. | 3 | entero de 0 a 20 |
| **Radio de cobertura (m)** | Una persona queda cubierta si su residencia está a no más de este radio del punto propuesto. | 300 | de 50 a 2 000 |

### Barrido de un parámetro

| Control | Qué hace | Valor por defecto |
|---|---|---|
| **Parámetro** | Sin barrido, o uno de: Velocidad (km/h), Tiempo máximo (min) o Radio de clusters (km). | Sin barrido |
| **Valores (máx. 12, separados por ;)** | Lista de valores para el parámetro elegido. Se separan con `;` o espacios. Los decimales van con **punto** (`1.5`, no `1,5`). | `30; 45; 60` |

El barrido solo se calcula si eliges un parámetro. Como máximo 12 valores. El resto de los controles se aplica igual a cada valor.

## 4. Leer el resultado

El bloque **Resultado** aparece después de la primera ejecución y se rehace con cada cálculo. Va en este orden:

### 4.1 Antes de leer las cifras

Un recuadro con los avisos del escenario. Siempre incluye estos cuatro textos:

- "Escenario sintético generado con semilla; no representa datos reales"
- "Distancias en línea recta: el laboratorio no usa el mapa vial"
- "Buses y tarifas de ejemplo (laboratorio_buses), no tarifas reales"
- "Fusión de paraderos y propuesta de paraderos son experimentales y no se aplican a la base"

Si el servidor tiene un costo por minuto-persona distinto de cero, aparecen dos avisos más (ver [sección 5](#5-advertencias-lo-que-no-se-puede-concluir)).

### 4.2 Cifras principales

| Cifra | Qué significa |
|---|---|
| **Rutas** | Número de rutas de la solución (con clusters solo si marcaste la casilla). |
| **Buses** | Suma de buses de todas las rutas. |
| **Costo total (COP)** | Suma del costo de los buses. Solo buses. |
| **Personas atendidas** | Personas que alguna ruta recoge. |
| **Personas sin servicio** | Personas en paraderos que ninguna ruta puede atender dentro del tiempo máximo. La suma con las atendidas es el número de personas del escenario. |

### 4.3 Mapa esquemático

Un dibujo plano del escenario. **No tiene calles ni mapa de fondo** y sus posiciones no son lugares reales (el escenario se genera alrededor de un punto neutro).

(captura pendiente)
<!-- CAPTURA PENDIENTE: mapa esquemático del resultado (img/laboratorio-mapa.webp). Marcas: 1 un paradero de color (en ruta), 2 un paradero con contorno rojo (sin servicio), 3 una finca cuadrada con su código, 4 una propuesta en rombo magenta, 5 la leyenda bajo el mapa. -->

Cómo leerlo:

- **Círculo de color**: paradero dentro de una ruta. El tamaño crece con el número de personas. El color identifica la ruta.
- **Círculo con contorno rojo**: paradero sin servicio.
- **Círculo punteado y translúcido**: paradero absorbido en la fusión (experimental).
- **Cuadrado oscuro con F y un número**: finca.
- **Rombo magenta con P y un número**: propuesta de paradero nuevo (experimental).
- **Línea de color**: recorrido de una ruta, en orden de visita, que termina en su finca.

Pasa el cursor sobre un punto para ver su texto (nombre, personas, estado).

### 4.4 Curvas

Cuatro gráficas. Cada una tiene sus ejes con unidades y su nota:

| Gráfica | Qué muestra | Cómo se lee |
|---|---|---|
| **Costo del bus según personas** | Costo total del grupo al crecer el número de personas, con un solo tipo de bus por grupo. | Escalonada: el costo sube por tramos cada vez que hace falta otro bus. Los tramos planos son lugares donde la capacidad aún alcanza. |
| **Costo por persona** | El costo de la gráfica anterior dividido entre personas. | Baja cuando los buses van llenos y sube cuando sobran asientos. |
| **Minutos de viaje según distancia** | Minutos para recorrer una distancia en línea recta, a la velocidad elegida, más el tiempo de parada. | Crece en línea recta con la distancia; la pendiente depende de la velocidad. A distancia 0 vale 0. |
| **Barrido: parámetro contra costo total** | Solo aparece si hay barrido. Costo total de la solución para cada valor pedido. | Cada punto es un valor del barrido. Ver la advertencia de la [sección 5](#5-advertencias-lo-que-no-se-puede-concluir). |

### 4.5 Barrido

Solo aparece si elegiste un parámetro.

1. Una frase de **tendencia** describe los valores calculados: que el costo baja, sube, sube y baja (mixta) o no cambia.
2. Si el costo sube en algún paso, aparece **Hay subidas en**: el valor de inicio y de fin del paso, los costos y cuánto sube.
3. Una nota recuerda que es una descripción de los valores calculados, no una garantía.
4. La tabla lista cada valor, en el orden que escribiste, con costo total, buses, personas sin servicio y número de rutas.

### 4.6 Rutas

Una fila por ruta de la solución:

| Columna | Qué significa |
|---|---|
| **Ruta** | Número de ruta. |
| **Finca** | La finca con más personas de la ruta. |
| **Paraderos (orden de recorrido)** | Paraderos en el orden en que el bus los visita, con flechas. |
| **Personas** y **Por finca** | Personas de la ruta y cuántas bajan en cada finca (si hay clusters). |
| **Bus** y **Buses** | Tipo de bus y capacidad, y cuántos buses se usan. |
| **Costo (COP)** | Costo de la ruta (solo buses). |
| **Minutos máx.** | Minutos del viaje más largo de una persona, con el tiempo de parada incluido. |
| **Km** | Kilómetros reales del recorrido en línea recta. |

Si no hay rutas, aparece *"No hay rutas en este escenario."*

### 4.7 Sin servicio

Solo aparece si hay paraderos sin servicio: la finca, el paradero y las personas que no se atienden.

### 4.8 Agrupamiento de fincas

- Tres cifras: **Costo sin clusters**, **Costo con clusters** y **Ahorro en este escenario**. El ahorro es la resta y no es negativo por construcción.
- Una tabla con cada finca, su **Grupo** (el número de grupo empieza en 1), latitud y longitud.

Estas cifras existen siempre, marques o no la casilla de clusters.

### 4.9 Fusión de paraderos (experimental)

- Una frase de veredicto sobre el costo en este escenario: si después de fusionar el costo bajó, no cambió o no bajó (subió). Es **lo que pasó en este escenario**, sin atribuir la causa.
- Una nota fija: la caminata no suma costo, y el costo después puede variar por la heurística del simulador. No mide el ahorro de fusionar.
- Cifras de paraderos antes y después, personas que caminan, caminata media y máxima en metros, y costos antes y después.
- Tabla de paraderos absorbidos: finca, paradero absorbido, a qué paradero se absorbe, personas y metros. Si no se absorbió ninguno, aparece *"No se absorbió ningún paradero con el radio elegido."*

### 4.10 Propuesta de paraderos nuevos (experimental)

- La **cobertura final**: porcentaje de personas cubiertas por los k puntos propuestos.
- Una nota: los candidatos son residencias de personas que aún no están cubiertas, y el método es voraz. **No es la ubicación óptima.**
- Tabla de propuestas: en cada fila, la latitud, la longitud, las personas nuevas que cubre y la cobertura acumulada. Si no hay propuestas, aparece *"No hay propuestas en este escenario."*

## 5. Advertencias: lo que no se puede concluir

Lee esta sección antes de citar una cifra del laboratorio.

1. **Todo es sintético.** Personas, paraderos y fincas se inventan con la semilla. No corresponden a la operación, no tienen cédulas ni nombres reales, y las coordenadas caen alrededor de un punto neutro en el mar. Sirve para entender el modelo, no para medir la operación.

2. **Solo línea recta.** Aunque la aplicación mida por carretera en el simulador, el laboratorio siempre usa línea recta. Los kilómetros y minutos no reflejan calles ni tráfico, así que no sirven para estimar tiempos de viaje reales.

3. **Buses y tarifas de ejemplo.** Hay tres tipos: Buseta (19 personas, 60 000 COP), Microbús (25 personas, 75 000 COP) y Bus (40 personas, 120 000 COP). No son las tarifas del contrato. Cada grupo de personas usa un solo tipo de bus, así que el costo no mezcla tipos.

4. **Fusión de paraderos: experimental.**
   - La caminata **no suma costo**: la re-simulación solo cambia el paradero de cada persona.
   - El costo después de fusionar **puede subir o bajar** por la heurística del simulador, no por la caminata. Por eso la diferencia no mide el ahorro de fusionar.
   - Nada de esto se aplica a la base.

5. **Propuesta de paraderos: experimental y no óptima.** El método elige puntos en orden voraz y no garantiza el mejor conjunto de k puntos. Tampoco hay garantía de una proporción mínima del óptimo. Para k = 1 el resultado es el mejor entre las residencias.

6. **El barrido no es una garantía.** La tendencia describe los valores que se calcularon, no el comportamiento general: la heurística no es monótona, así que un valor vecino puede costar más o menos de lo que la tendencia sugiere. Si aparecen subidas, están marcadas en la lista de saltos.

7. **Costo por minuto-persona del servidor.** La configuración del servidor trae el costo por minuto-persona en 0 por defecto. Si alguien lo cambió a otro valor:
   - el laboratorio lo aplica tal cual, sin modificar la configuración;
   - el valor influye en la elección de rutas;
   - pero las cifras de **costo (COP)** suman solo buses, y el aviso de la pantalla lo dice.
   Por eso el costo que ves puede no reflejar todo el costo que usa el modelo.

8. **No es una comparación con la red actual.** El laboratorio no compara con las rutas ni con los costos reales de hoy.

9. **Nada se guarda.** Cada cálculo se rehace desde cero. No hay historial del laboratorio ni una lista de ejecuciones anteriores: si cambias un valor y vuelves atrás, tendrás que volver a escribirlo. Con la misma semilla y los mismos valores, el escenario es el mismo.

10. **Límite de tiempo de cómputo.** El cálculo corre en el servidor. Si una ejecución tarda más de 20 segundos, la aplicación responde con un error al terminar la etapa en curso; no corta el cálculo a la mitad (ver [sección 6](#6-mensajes-y-qué-hacer)).

## 6. Mensajes y qué hacer

Estos son los textos que la pantalla muestra. Los que están en *cursiva* son textos fijos de la página.

| Mensaje | Dónde aparece | Qué hacer |
|---|---|---|
| *Escribe un número.* | Debajo de un campo vacío o con texto. | Escribe un número. |
| *Debe ser un número entero.* | Debajo de Semilla, Fincas, Paraderos, Personas, Máx. fincas, Nuevos paraderos. | Quita los decimales. |
| *Debe estar entre X y Y.* | Debajo del campo, con los límites del rango. | Ajusta el valor al rango. |
| *Debe ser mayor que 0 y como máximo X.* | Velocidad y Tiempo máximo. | Usa un valor mayor que cero. |
| *Revisa los valores marcados; no se calculó nada.* | Debajo del formulario, en rojo. | Corrige los campos marcados. Nada se envió al servidor. |
| *Escribe al menos un valor.* | Debajo de Valores, con un parámetro elegido. | Escribe al menos un número, o elige *Sin barrido*. |
| *Como máximo 12 valores.* | Debajo de Valores. | Quita valores. |
| *"x" no es un número (usa punto para decimales).* | Debajo de Valores. | Escribe los decimales con punto: `1.5`. |
| *Valor X: Debe estar entre …* | Debajo de Valores. | Ajusta ese valor a su rango. |
| *Calculando el escenario en el servidor…* | Arriba del resultado. | Espera. Los cambios nuevos reemplazan al cálculo en curso. |
| *el laboratorio superó 20 s de cómputo; reduzca el tamaño del escenario* | Error (código TIEMPO_EXCEDIDO). Los números que ves son del último cálculo que sí terminó. | Reduce paraderos, personas, fincas o el número de valores del barrido. |
| *Parámetros no válidos para el laboratorio; revise los rangos del contrato* | Error (código VALIDACION) cuando el servidor rechaza una combinación que la página no detectó. | Revisa los campos y vuelve a intentar. Si se repite, avisa al administrador. |
| Mensaje general de error interno | Error (código ERROR_INTERNO). | Anota la hora y avisa al administrador: busca el `request_id` en `logs\app.log`. |
| *Lo que se muestra abajo es del último cálculo que sí terminó.* | Debajo de un error, si ya había resultado. | No hay nada que corregir: lo de abajo sigue siendo válido para la configuración anterior. |
| Sesión vencida | Al intentar calcular, la aplicación te lleva a la pantalla de entrada. | Vuelve a entrar. |

Textos que aparecen en lugar de una tabla o un gráfico vacío:

- *No hay puntos para dibujar.* — el mapa no tiene nada que dibujar.
- *No hay rutas en este escenario.*
- *No se absorbió ningún paradero con el radio elegido.*
- *No hay propuestas en este escenario.*

## 7. Problemas comunes

- **El resultado no cambia al escribir.** Espera un segundo. Si el campo está marcado en rojo, el cálculo no se hace hasta que lo corrijas.
- **Los decimales no se aceptan en Valores.** Usa punto (`1.5`). En el resto de la pantalla los números se muestran con coma decimal y puntos de miles (`120.000` son 120 000 pesos), así que no te confundas.
- **Tarda mucho.** El tamaño del escenario manda: 60 paraderos, 400 personas, 4 fincas, clusters y un barrido de 12 valores son el caso más pesado. Reduce alguno y vuelve a ejecutar.
- **Veo un paradero gris en el mapa.** Es un paradero sin ruta asignada. La leyenda no lo nombra; no es un error del escenario ni de la aplicación, pero avisa si aparece con frecuencia.
- **Quiero los datos de la operación.** Este laboratorio no los usa. Ve a la pantalla **Simulador** (ver `manual/MANUAL_USUARIO.md`, sección 5).

## 8. Anexo técnico

- **Pantalla:** `frontend/src/app/pages/laboratorio.ts` (página `Laboratorio`, gráfica `LabGrafica`; funciones puras de validación, mapa y textos). Ruta `/laboratorio` en `frontend/src/app/app.routes.ts`; enlace de menú en `frontend/src/app/app.ts` (visible para todos los roles).
- **Endpoint:** `POST /api/laboratorio/ejecutar` (cualquier sesión). Contrato en `docs/CONTRATO_API.md`, sección «Laboratorio de simulación».
- **Código del cálculo:** `app/services/laboratorio.py` (puro, sin base de datos) y `app/api/routers/laboratorio.py`.
- **Parámetros y límites:** todos en `app/core/config.py`, con prefijo `laboratorio_` (por ejemplo `laboratorio_buses`, `laboratorio_tiempo_max_s`, `laboratorio_max_personas`). La página tiene sus propios rangos y valores por defecto, copiados del contrato: si cambian en la configuración, hay que cambiarlos también en la página.
- **Pruebas:** `tests/test_laboratorio.py`, `tests/web/test_laboratorio.py`, `tests/web/test_laboratorio_limites.py` y `frontend/src/app/pages/laboratorio.spec.ts`.
- **Lo que no toca:** la base de datos, `data/`, las corridas, los eventos de auditoría y el mapa vial.
