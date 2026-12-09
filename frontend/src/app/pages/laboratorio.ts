import { Component, DestroyRef, OnInit, computed, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription } from 'rxjs';
import { ApiError, ApiService } from '../core/api.service';
import { LabBarrido, LabParametros, LaboratorioRespuesta, LabFusion, LabSalto, ParametroBarrido } from '../core/models';

/**
 * Rangos copiados a mano de docs/CONTRATO_API.md ("Laboratorio de simulación"). El backend no los expone:
 * si cambian en el contrato, hay que actualizarlos aquí a mano. El servidor valida igual y su 422 se muestra por campo.
 */
export interface Rango { min: number; max: number; entero?: boolean; abierto?: boolean; }
export const RANGOS = {
  semilla: { min: 0, max: 999999, entero: true },
  n_fincas: { min: 1, max: 4, entero: true },
  n_paraderos: { min: 2, max: 60, entero: true },
  n_personas: { min: 1, max: 400, entero: true },
  velocidad_kmh: { min: 0, max: 150, abierto: true },
  tiempo_max_min: { min: 0, max: 600, abierto: true },
  radio_cluster_km: { min: 0, max: 20 },
  max_fincas: { min: 1, max: 4, entero: true },
  radio_fusion_m: { min: 0, max: 2000 },
  k_nuevos: { min: 0, max: 20, entero: true },
  radio_cobertura_m: { min: 50, max: 2000 },
} satisfies Record<string, Rango>;
export type Clave = keyof typeof RANGOS;
const CLAVES = Object.keys(RANGOS) as Clave[];

/** Valores por defecto copiados a mano de docs/CONTRATO_API.md (no vienen del servidor): si cambian allí, actualízalos aquí a mano. */
export const DEFECTOS: Record<Clave, number> = {
  semilla: 7, n_fincas: 3, n_paraderos: 12, n_personas: 60, velocidad_kmh: 25, tiempo_max_min: 60,
  radio_cluster_km: 3, max_fincas: 4, radio_fusion_m: 300, k_nuevos: 3, radio_cobertura_m: 300,
};

const MAX_VALORES_BARRIDO = 12;
const DEMORA_MS = 500;
const NOMBRE_PARAMETRO: Record<ParametroBarrido, string> = {
  velocidad_kmh: 'Velocidad (km/h)', tiempo_max_min: 'Tiempo máximo (min)', radio_cluster_km: 'Radio de clusters (km)',
};
const COLORES = ['#00afaa', '#b3226f', '#2a6fdb', '#d9480f', '#7b3fbf', '#1d7a4a', '#c99700', '#3b5b5b'];

/** Modelo de formulario: números (null si el campo está vacío) más los campos de barrido y agrupación. */
export type Campos = Record<Clave, number | null> & {
  agrupar: boolean; barridoParametro: ParametroBarrido | ''; barridoValores: string;
};

export function formularioInicial(): Campos {
  return { ...DEFECTOS, agrupar: false, barridoParametro: '', barridoValores: '30; 45; 60' };
}

export function fmt(v: number | null | undefined, dec = 0): string {
  return v == null || !Number.isFinite(v) ? '—' : v.toLocaleString('es-CO', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

function textoRango(r: Rango): string {
  return r.abierto ? `Debe ser mayor que ${r.min} y como máximo ${r.max}.` : `Debe estar entre ${r.min} y ${r.max}.`;
}

function fueraDeRango(v: number, r: Rango): boolean {
  return r.abierto ? v <= r.min || v > r.max : v < r.min || v > r.max;
}

/** Valida un campo numérico contra su rango. Devuelve el mensaje o null. */
export function validarCampo(clave: Clave, v: number | null): string | null {
  const r: Rango = RANGOS[clave];
  if (v === null || !Number.isFinite(v)) return 'Escribe un número.';
  if (r.entero && !Number.isInteger(v)) return 'Debe ser un número entero.';
  return fueraDeRango(v, r) ? textoRango(r) : null;
}

/**
 * Lee el barrido escrito como "30; 45; 60" (separado por espacios o punto y coma). Acepta coma o punto como
 * separador decimal ("30,5" = 30.5) y convierte a número antes de validar.
 */
export function parsearBarrido(parametro: ParametroBarrido | '', texto: string): { barrido: LabParametros['barrido']; error: string | null } {
  if (!parametro) return { barrido: null, error: null };
  const tokens = texto.split(/[\s;]+/).filter(Boolean);
  if (tokens.length === 0) return { barrido: null, error: 'Escribe al menos un valor.' };
  if (tokens.length > MAX_VALORES_BARRIDO) return { barrido: null, error: `Como máximo ${MAX_VALORES_BARRIDO} valores.` };
  const r = RANGOS[parametro];
  const valores: number[] = [];
  for (const t of tokens) {
    const v = Number(t.replace(',', '.'));
    if (!Number.isFinite(v)) return { barrido: null, error: `"${t}" no es un número.` };
    if (fueraDeRango(v, r)) return { barrido: null, error: `Valor ${t}: ${textoRango(r)}` };
    valores.push(v);
  }
  return { barrido: { parametro, valores }, error: null };
}

/** Arma el cuerpo del POST. Si algo no cuadra, devuelve los errores por campo y no hay cuerpo. */
export function construirCuerpo(f: Campos): { cuerpo: LabParametros | null; errores: Record<string, string> } {
  const errores: Record<string, string> = {};
  for (const c of CLAVES) {
    const e = validarCampo(c, f[c]);
    if (e) errores[c] = e;
  }
  const b = parsearBarrido(f.barridoParametro, f.barridoValores);
  if (b.error) errores['barrido'] = b.error;
  if (Object.keys(errores).length) return { cuerpo: null, errores };
  const cuerpo: LabParametros = { agrupar: f.agrupar, barrido: b.barrido };
  Object.assign(cuerpo, Object.fromEntries(CLAVES.map((c) => [c, f[c] as number])));
  return { cuerpo, errores };
}

/** "1:12 3:4" -> [{finca: "1", personas: 12}, ...]. Null si el texto no tiene esa forma. Solo para mostrar. */
export function parsearPersonasPorFinca(texto: string): { finca: string; personas: number }[] | null {
  const partes = texto.trim().split(/\s+/).filter(Boolean);
  if (!partes.length) return null;
  const salida: { finca: string; personas: number }[] = [];
  for (const p of partes) {
    const m = /^([^:]+):(\d+)$/.exec(p);
    if (!m) return null;
    salida.push({ finca: m[1], personas: Number(m[2]) });
  }
  return salida;
}

export function textoPorFinca(texto: string): string {
  const partes = parsearPersonasPorFinca(texto);
  return partes ? partes.map((p) => `Finca ${p.finca}: ${p.personas}`).join(' · ') : texto;
}

/** La fusión es experimental: se dice lo que pasó en este escenario, sin atribuir causa. */
export function veredictoFusion(fu: LabFusion): string {
  if (fu.costo_despues > fu.costo_antes) return 'En esta corrida la fusión no bajó el costo: el costo después es mayor que el antes.';
  if (fu.costo_despues === fu.costo_antes) return 'En esta corrida la fusión no cambió el costo.';
  return 'En esta corrida la fusión bajó el costo.';
}

/** Nota fija de la fusión: la caminata no suma costo y el costo después puede variar por la heurística. */
export const NOTA_FUSION = 'La caminata no suma costo: la re-simulación solo cambia el paradero de cada persona. '
  + 'El costo después puede variar por la heurística del simulador, así que no mide por sí solo el ahorro de fusionar. '
  + 'Es un análisis experimental; no se aplicó a la base.';

const numero = (v: number) => v.toLocaleString('es-CO', { maximumFractionDigits: 2 });

/** Describe la tendencia de los valores calculados, sin generalizar. */
export function textoTendencia(tendencia: LabBarrido['tendencia']): string {
  switch (tendencia) {
    case 'baja': return 'En estos valores el costo baja al aumentar el valor: ningún paso sube.';
    case 'sube': return 'En estos valores el costo sube al aumentar el valor: ningún paso baja.';
    case 'mixta': return 'En estos valores el costo sube en algunos pasos y baja en otros.';
    case 'constante': return 'En estos valores el costo no cambia de forma apreciable al aumentar el valor.';
  }
}

/** "Hay subas en: 30 → 45 (de 100 a 120 COP, sube 20 COP); …". Vacío si no hay saltos. */
export function textoSaltos(saltos: LabSalto[]): string {
  if (!saltos.length) return '';
  const partes = saltos.map((s) =>
    `${numero(s.desde)} → ${numero(s.hasta)} (de ${fmt(s.costo_desde)} a ${fmt(s.costo_hasta)} COP, sube ${fmt(s.subida)} COP)`);
  return `Hay subas en: ${partes.join('; ')}.`;
}

/* ---------- Gráficas (SVG a mano, escalas puras) ---------- */

export interface Punto { x: number; y: number; }
export interface Marca { pos: number; texto: string; }
export interface Grafica {
  ancho: number; alto: number; area: { x0: number; x1: number; y0: number; y1: number };
  trazo: string; marcadores: boolean; puntos: { x: number; y: number; texto: string }[];
  marcasX: Marca[]; marcasY: Marca[]; etiquetaX: string; etiquetaY: string;
}
const GRAFICA = { ancho: 640, alto: 260, ml: 72, mr: 16, mt: 14, mb: 44 };

const formatoMarca = (v: number) => v.toLocaleString('es-CO', { maximumFractionDigits: 1 });

/**
 * Traza puntos (x, y) con eje Y desde 0. Con `escalonada`, cada salto se dibuja como escalón
 * (horizontal y luego vertical), que es como se lee un costo que cambia por tramos.
 */
export function graficar(puntos: Punto[], o: { etiquetaX: string; etiquetaY: string; escalonada?: boolean; marcadores?: boolean }): Grafica | null {
  if (!puntos.length) return null;
  const orden = [...puntos].sort((a, b) => a.x - b.x);
  const xMin = orden[0].x;
  let xMax = orden[orden.length - 1].x;
  if (xMax === xMin) xMax = xMin + 1;
  const yMax = Math.max(...orden.map((p) => p.y), 0) || 1;
  const area = { x0: GRAFICA.ml, x1: GRAFICA.ancho - GRAFICA.mr, y0: GRAFICA.mt, y1: GRAFICA.alto - GRAFICA.mb };
  const px = (x: number) => area.x0 + ((x - xMin) / (xMax - xMin)) * (area.x1 - area.x0);
  const py = (y: number) => area.y1 - (y / yMax) * (area.y1 - area.y0);
  const trazo = orden.map((p, i) => {
    if (i === 0) return `M ${px(p.x)} ${py(p.y)}`;
    if (o.escalonada) return `L ${px(p.x)} ${py(orden[i - 1].y)} L ${px(p.x)} ${py(p.y)}`;
    return `L ${px(p.x)} ${py(p.y)}`;
  }).join(' ');
  const pasos = [0, 1, 2, 3, 4];
  return {
    ancho: GRAFICA.ancho, alto: GRAFICA.alto, area, trazo, marcadores: !!o.marcadores,
    puntos: orden.map((p) => ({ x: px(p.x), y: py(p.y), texto: `${o.etiquetaX} ${formatoMarca(p.x)}: ${fmt(p.y)}` })),
    marcasX: pasos.map((k) => { const v = xMin + (k / 4) * (xMax - xMin); return { pos: px(v), texto: formatoMarca(v) }; }),
    marcasY: pasos.map((k) => { const v = (k / 4) * yMax; return { pos: py(v), texto: formatoMarca(v) }; }),
    etiquetaX: o.etiquetaX, etiquetaY: o.etiquetaY,
  };
}

/* ---------- Mapa esquemático (sin teselas) ---------- */

const MAPA = { ancho: 640, alto: 480, margen: 36 };
const MIN_SPAN_DEG = 0.01; // ~1 km: evita escalas infinitas con un solo punto

/** Proyección plana con cos(lat) en la longitud. Mantiene la proporción y centra el conjunto. */
export function proyector(puntos: { lat: number; lon: number }[], ancho: number, alto: number, margen: number) {
  const lats = puntos.map((p) => p.lat);
  const lons = puntos.map((p) => p.lon);
  const latMax = Math.max(...lats), latMin = Math.min(...lats);
  const lonMax = Math.max(...lons), lonMin = Math.min(...lons);
  const kx = Math.cos((((latMax + latMin) / 2) * Math.PI) / 180);
  const spanX = Math.max((lonMax - lonMin) * kx, MIN_SPAN_DEG);
  const spanY = Math.max(latMax - latMin, MIN_SPAN_DEG);
  const escala = Math.min((ancho - 2 * margen) / spanX, (alto - 2 * margen) / spanY);
  const x0 = (ancho - spanX * escala) / 2;
  const y0 = (alto - spanY * escala) / 2;
  return (lat: number, lon: number) => ({ x: x0 + (lon - lonMin) * kx * escala, y: y0 + (latMax - lat) * escala });
}

export function colorRuta(i: number): string {
  return COLORES[i % COLORES.length];
}

export type EstadoParadero = 'ruta' | 'absorbido' | 'sin-servicio' | 'sin-ruta';
export interface MapaEsquema {
  ancho: number; alto: number;
  paraderos: { id: number; x: number; y: number; r: number; estado: EstadoParadero; color: string; texto: string }[];
  fincas: { cod: number; x: number; y: number; texto: string }[];
  rutas: { ruta: number; color: string; puntos: string; texto: string }[];
  propuestas: { n: number; x: number; y: number; texto: string }[];
}

const TEXTO_ESTADO: Record<EstadoParadero, string> = {
  ruta: 'en una ruta', absorbido: 'absorbido en la fusión (experimental)', 'sin-servicio': 'sin servicio', 'sin-ruta': 'sin ruta asignada',
};

/** Mapa del escenario: paraderos con radio según personas, rutas en orden de recorrido, fincas y propuestas. */
export function construirMapa(r: LaboratorioRespuesta): MapaEsquema | null {
  const puntos = [...r.escenario.paraderos, ...r.escenario.fincas, ...r.nuevos_paraderos.propuestas];
  if (!puntos.length) return null;
  const pr = proyector(puntos, MAPA.ancho, MAPA.alto, MAPA.margen);
  const maxPersonas = Math.max(1, ...r.escenario.paraderos.map((p) => p.personas));
  const rutaDe = new Map<number, number>();
  r.solucion.rutas.forEach((ru, i) => ru.paraderos.forEach((id) => { if (!rutaDe.has(id)) rutaDe.set(id, i); }));
  const absorbidos = new Set(r.fusion_paraderos.absorbidos.map((a) => a.parada_id));
  const sinServicio = new Set(r.solucion.sin_servicio.map((s) => s.parada_id));
  const paraderoPorId = new Map(r.escenario.paraderos.map((p) => [p.parada_id, p]));
  const fincaPorCod = new Map(r.escenario.fincas.map((f) => [f.cod_nivel2, f]));

  return {
    ancho: MAPA.ancho, alto: MAPA.alto,
    paraderos: r.escenario.paraderos.map((p) => {
      const idx = rutaDe.get(p.parada_id);
      const estado: EstadoParadero = absorbidos.has(p.parada_id) ? 'absorbido'
        : sinServicio.has(p.parada_id) ? 'sin-servicio' : idx !== undefined ? 'ruta' : 'sin-ruta';
      const { x, y } = pr(p.lat, p.lon);
      return {
        id: p.parada_id, x, y, r: 4 + 10 * Math.sqrt(p.personas / maxPersonas), estado,
        color: idx !== undefined ? colorRuta(idx) : '#566868',
        texto: `Paradero ${p.nombre}: ${p.personas} personas, ${TEXTO_ESTADO[estado]}`,
      };
    }),
    fincas: r.escenario.fincas.map((f) => ({ cod: f.cod_nivel2, ...pr(f.lat, f.lon), texto: `Finca ${f.cod_nivel2}` })),
    rutas: r.solucion.rutas.map((ru, i) => {
      const coords: (readonly [number, number])[] = [
        ...ru.paraderos.flatMap((id) => { const p = paraderoPorId.get(id); return p ? [[p.lat, p.lon] as const] : []; }),
        ...ru.fincas.flatMap((cod) => { const f = fincaPorCod.get(cod); return f ? [[f.lat, f.lon] as const] : []; }),
      ];
      return {
        ruta: ru.ruta, color: colorRuta(i),
        puntos: coords.map(([lat, lon]) => { const q = pr(lat, lon); return `${q.x},${q.y}`; }).join(' '),
        texto: `Ruta ${ru.ruta}: finca ${ru.finca}, ${ru.paraderos.length} paraderos, ${fmt(ru.personas)} personas`,
      };
    }),
    propuestas: r.nuevos_paraderos.propuestas.map((p, i) => ({
      n: i + 1, ...pr(p.lat, p.lon), texto: `Propuesta ${i + 1} (experimental): ${p.personas_nuevas} personas nuevas`,
    })),
  };
}

/** Gráfica SVG: escalonada o de líneas, con ejes y marcas. Sin teselas, sin dependencias. */
@Component({
  selector: 'app-lab-grafica',
  template: `
    <svg class="grafica" [attr.viewBox]="'0 0 ' + g().ancho + ' ' + g().alto" role="img" [attr.aria-label]="descripcion()">
      <title>{{ descripcion() }}</title>
      <rect class="fondo" x="0" y="0" [attr.width]="g().ancho" [attr.height]="g().alto" />
      @for (m of g().marcasY; track $index) {
        <line class="rejilla" [attr.x1]="g().area.x0" [attr.x2]="g().area.x1" [attr.y1]="m.pos" [attr.y2]="m.pos" />
        <text class="marca" [attr.x]="g().area.x0 - 6" [attr.y]="m.pos + 4" text-anchor="end">{{ m.texto }}</text>
      }
      @for (m of g().marcasX; track $index) {
        <text class="marca" [attr.x]="m.pos" [attr.y]="g().area.y1 + 16" text-anchor="middle">{{ m.texto }}</text>
      }
      <line class="eje" [attr.x1]="g().area.x0" [attr.x2]="g().area.x0" [attr.y1]="g().area.y0" [attr.y2]="g().area.y1" />
      <line class="eje" [attr.x1]="g().area.x0" [attr.x2]="g().area.x1" [attr.y1]="g().area.y1" [attr.y2]="g().area.y1" />
      <text class="titulo-eje" [attr.x]="(g().area.x0 + g().area.x1) / 2" [attr.y]="g().alto - 6" text-anchor="middle">{{ g().etiquetaX }}</text>
      <text class="titulo-eje" [attr.x]="16" [attr.y]="(g().area.y0 + g().area.y1) / 2" text-anchor="middle"
        [attr.transform]="'rotate(-90 16 ' + (g().area.y0 + g().area.y1) / 2 + ')'">{{ g().etiquetaY }}</text>
      <path class="trazo" [attr.d]="g().trazo" fill="none" />
      @if (g().marcadores) {
        @for (p of g().puntos; track $index) {
          <circle class="punto" [attr.cx]="p.x" [attr.cy]="p.y" r="4"><title>{{ p.texto }}</title></circle>
        }
      }
    </svg>
  `,
  styles: [`
    .grafica { width: 100%; height: auto; border: 1px solid var(--borde); border-radius: 8px; }
    .fondo { fill: var(--superficie); }
    .rejilla { stroke: var(--borde); stroke-dasharray: 3 3; }
    .eje { stroke: var(--suave); }
    .marca, .titulo-eje { font: 11px system-ui, sans-serif; fill: var(--suave); }
    .trazo { stroke: var(--turquesa); stroke-width: 2.5; }
    .punto { fill: var(--fucsia); }
  `],
})
export class LabGrafica {
  g = input.required<Grafica>();
  descripcion = input.required<string>();
}

@Component({
  selector: 'app-laboratorio',
  imports: [FormsModule, LabGrafica],
  template: `
    <header class="barra">
      <h1>Laboratorio de simulación</h1>
      <span class="etiqueta sintetico">Sintético</span>
    </header>
    <p class="nota">Entorno de pruebas. Cada ejecución crea un escenario con la semilla indicada y corre el simulador sobre él.
      No usa datos reales, no guarda corridas y no deja registros de auditoría.</p>

    <section class="bloque" aria-labelledby="l-que">
      <h2 id="l-que">Qué es y cómo funciona</h2>
      <p>El simulador arma rutas nuevas: los buses recogen personas en paraderos y terminan en la finca. Aquí se ve el mismo modelo
        sobre personas inventadas, con distancias en línea recta.</p>
      <ul>
        <li><strong>Costo de bus escalonado.</strong> Para un grupo de personas se elige un tipo de bus y una cantidad:
          buses = ⌈personas ÷ capacidad⌉ y costo = buses × costo del tipo. Cada grupo usa un solo tipo de bus. Los buses son de ejemplo
          (<code>laboratorio_buses</code>), no tarifas reales.</li>
        <li><strong>Rutas.</strong> Se parte de una ruta por paradero y se fusionan rutas mientras baje el costo y el recorrido completo
          quepa en velocidad × tiempo máximo; luego se reubican paraderos. Cada ruta sale con su orden hacia la finca.</li>
        <li><strong>Tiempo.</strong> Minutos de viaje = km ÷ velocidad × 60, más el tiempo de parada. La parada se suma por tramo entre
          puntos distintos, incluido el tramo final hasta la finca: una ruta de n paraderos suma n tiempos de parada. Las personas
          atendidas no pasan del tiempo máximo. Los minutos y km de cada ruta son los reales del recorrido.</li>
        <li><strong>Agrupar fincas.</strong> Las fincas a menos del radio de clusters pueden compartir ruta: el grupo no mide más que ese
          radio de punta a punta, y cada persona baja en su finca.</li>
        <li><span class="etiqueta experimental">Experimental</span> <strong>Fusión de paraderos:</strong> dentro de una misma finca, los
          paraderos cercanos se absorben en el más demandado; se mide cuánto caminan y cuánto cambia el costo.
          <strong>Propuesta de paraderos:</strong> se eligen puntos nuevos que cubren más residencias dentro de un radio (voraz; no es la
          cobertura óptima). Ninguna de las dos se aplica a la base.</li>
      </ul>
    </section>

    <section class="bloque" aria-labelledby="l-ctl">
      <h2 id="l-ctl">Controles</h2>
      <p class="nota">Los cambios se recalculan solos al dejar de escribir. Los rangos son los del contrato; el servidor también valida.</p>
      <form class="controles" (submit)="$event.preventDefault(); ejecutar()" (input)="programar()" (change)="programar()" novalidate>
        <fieldset>
          <legend>Escenario sintético</legend>
          <div class="filtros">
            <label>Semilla
              <input type="number" name="semilla" step="1" [attr.min]="rangos.semilla.min" [attr.max]="rangos.semilla.max"
                [(ngModel)]="f.semilla" [attr.aria-invalid]="errorDe('semilla') ? true : null" aria-describedby="e-semilla" />
              <small class="error" id="e-semilla">{{ errorDe('semilla') }}</small>
            </label>
            <label>Fincas
              <input type="number" name="n_fincas" step="1" [attr.min]="rangos.n_fincas.min" [attr.max]="rangos.n_fincas.max"
                [(ngModel)]="f.n_fincas" [attr.aria-invalid]="errorDe('n_fincas') ? true : null" aria-describedby="e-n_fincas" />
              <small class="error" id="e-n_fincas">{{ errorDe('n_fincas') }}</small>
            </label>
            <label>Paraderos
              <input type="number" name="n_paraderos" step="1" [attr.min]="rangos.n_paraderos.min" [attr.max]="rangos.n_paraderos.max"
                [(ngModel)]="f.n_paraderos" [attr.aria-invalid]="errorDe('n_paraderos') ? true : null" aria-describedby="e-n_paraderos" />
              <small class="error" id="e-n_paraderos">{{ errorDe('n_paraderos') }}</small>
            </label>
            <label>Personas
              <input type="number" name="n_personas" step="1" [attr.min]="rangos.n_personas.min" [attr.max]="rangos.n_personas.max"
                [(ngModel)]="f.n_personas" [attr.aria-invalid]="errorDe('n_personas') ? true : null" aria-describedby="e-n_personas" />
              <small class="error" id="e-n_personas">{{ errorDe('n_personas') }}</small>
            </label>
          </div>
        </fieldset>

        <fieldset>
          <legend>Modelo</legend>
          <div class="filtros">
            <label>Velocidad (km/h)
              <input type="number" name="velocidad_kmh" step="any" [attr.min]="0" [attr.max]="rangos.velocidad_kmh.max"
                [(ngModel)]="f.velocidad_kmh" [attr.aria-invalid]="errorDe('velocidad_kmh') ? true : null" aria-describedby="e-velocidad_kmh" />
              <small class="error" id="e-velocidad_kmh">{{ errorDe('velocidad_kmh') }}</small>
            </label>
            <label>Tiempo máximo (min)
              <input type="number" name="tiempo_max_min" step="any" [attr.min]="0" [attr.max]="rangos.tiempo_max_min.max"
                [(ngModel)]="f.tiempo_max_min" [attr.aria-invalid]="errorDe('tiempo_max_min') ? true : null" aria-describedby="e-tiempo_max_min" />
              <small class="error" id="e-tiempo_max_min">{{ errorDe('tiempo_max_min') }}</small>
            </label>
          </div>
        </fieldset>

        <fieldset>
          <legend>Agrupar fincas</legend>
          <div class="filtros">
            <label class="inline"><input type="checkbox" name="agrupar" [(ngModel)]="f.agrupar" /> Usar clusters en la solución</label>
            <label>Radio de clusters (km)
              <input type="number" name="radio_cluster_km" step="any" [attr.min]="rangos.radio_cluster_km.min" [attr.max]="rangos.radio_cluster_km.max"
                [(ngModel)]="f.radio_cluster_km" [attr.aria-invalid]="errorDe('radio_cluster_km') ? true : null" aria-describedby="e-radio_cluster_km" />
              <small class="error" id="e-radio_cluster_km">{{ errorDe('radio_cluster_km') }}</small>
            </label>
            <label>Máx. fincas por cluster
              <input type="number" name="max_fincas" step="1" [attr.min]="rangos.max_fincas.min" [attr.max]="rangos.max_fincas.max"
                [(ngModel)]="f.max_fincas" [attr.aria-invalid]="errorDe('max_fincas') ? true : null" aria-describedby="e-max_fincas" />
              <small class="error" id="e-max_fincas">{{ errorDe('max_fincas') }}</small>
            </label>
          </div>
        </fieldset>

        <fieldset>
          <legend><span class="etiqueta experimental">Experimental</span> Fusión y propuesta de paraderos</legend>
          <div class="filtros">
            <label>Radio de fusión (m)
              <input type="number" name="radio_fusion_m" step="any" [attr.min]="rangos.radio_fusion_m.min" [attr.max]="rangos.radio_fusion_m.max"
                [(ngModel)]="f.radio_fusion_m" [attr.aria-invalid]="errorDe('radio_fusion_m') ? true : null" aria-describedby="e-radio_fusion_m" />
              <small class="error" id="e-radio_fusion_m">{{ errorDe('radio_fusion_m') }}</small>
            </label>
            <label>Nuevos paraderos (k)
              <input type="number" name="k_nuevos" step="1" [attr.min]="rangos.k_nuevos.min" [attr.max]="rangos.k_nuevos.max"
                [(ngModel)]="f.k_nuevos" [attr.aria-invalid]="errorDe('k_nuevos') ? true : null" aria-describedby="e-k_nuevos" />
              <small class="error" id="e-k_nuevos">{{ errorDe('k_nuevos') }}</small>
            </label>
            <label>Radio de cobertura (m)
              <input type="number" name="radio_cobertura_m" step="any" [attr.min]="rangos.radio_cobertura_m.min" [attr.max]="rangos.radio_cobertura_m.max"
                [(ngModel)]="f.radio_cobertura_m" [attr.aria-invalid]="errorDe('radio_cobertura_m') ? true : null" aria-describedby="e-radio_cobertura_m" />
              <small class="error" id="e-radio_cobertura_m">{{ errorDe('radio_cobertura_m') }}</small>
            </label>
          </div>
        </fieldset>

        <fieldset>
          <legend>Barrido de un parámetro</legend>
          <div class="filtros">
            <label>Parámetro
              <select name="barridoParametro" [(ngModel)]="f.barridoParametro">
                <option value="">Sin barrido</option>
                <option value="velocidad_kmh">Velocidad (km/h)</option>
                <option value="tiempo_max_min">Tiempo máximo (min)</option>
                <option value="radio_cluster_km">Radio de clusters (km)</option>
              </select>
            </label>
            <label>Valores (máx. {{ maxValores }}, separados por ;)
              <input type="text" name="barridoValores" [(ngModel)]="f.barridoValores" [attr.aria-invalid]="errorDe('barrido') ? true : null"
                aria-describedby="e-barrido" />
              <small class="error" id="e-barrido">{{ errorDe('barrido') }}</small>
            </label>
          </div>
        </fieldset>

        <div class="filtros">
          <button type="submit" class="btn primario" [disabled]="cargando()">{{ cargando() ? 'Calculando…' : 'Ejecutar' }}</button>
        </div>
      </form>
    </section>

    @if (cargando()) { <p class="estado" role="status">Calculando el escenario en el servidor…</p> }
    @if (error()) {
      <p class="estado error" role="alert">{{ error() }}
        @if (resultado()) { <br /><small>Lo que se muestra abajo es del último cálculo que sí terminó.</small> }
      </p>
    }

    @if (resultado(); as r) {
      <section class="bloque" aria-labelledby="l-res">
        <h2 id="l-res">Resultado</h2>
        <div class="estado aviso" role="note" aria-label="Avisos del escenario">
          <strong>Antes de leer las cifras</strong>
          <ul>@for (a of r.avisos; track $index) { <li>{{ a }}</li> }</ul>
        </div>

        <dl class="kpis">
          <div><dt>Rutas</dt><dd>{{ r.solucion.rutas.length }}</dd></div>
          <div><dt>Buses</dt><dd>{{ r.solucion.buses }}</dd></div>
          <div><dt>Costo total (COP)</dt><dd>{{ fmt(r.solucion.costo_total) }}</dd></div>
          <div><dt>Personas atendidas</dt><dd>{{ r.solucion.personas_servidas }}</dd></div>
          <div><dt>Personas sin servicio</dt><dd>{{ r.solucion.personas_sin_servicio }}</dd></div>
        </dl>

        <h3>Mapa esquemático <span class="etiqueta sintetico">Sintético</span></h3>
        @if (mapa(); as m) {
          <svg class="mapa" [attr.viewBox]="'0 0 ' + m.ancho + ' ' + m.alto" role="img"
            aria-label="Mapa esquemático del escenario sintético: paraderos, rutas, fincas y propuestas. La lista debajo describe cada color.">
            <rect class="fondo" x="0" y="0" [attr.width]="m.ancho" [attr.height]="m.alto" />
            @for (ru of m.rutas; track ru.ruta) {
              <polyline [attr.points]="ru.puntos" [attr.stroke]="ru.color" fill="none" stroke-width="2.5" stroke-linejoin="round" stroke-dasharray="none">
                <title>{{ ru.texto }}</title>
              </polyline>
            }
            @for (p of m.paraderos; track p.id) {
              <g role="img" [attr.aria-label]="p.texto">
                <circle [attr.cx]="p.x" [attr.cy]="p.y" [attr.r]="p.r"
                  [attr.fill]="p.estado === 'sin-servicio' ? 'none' : p.color"
                  [attr.stroke]="p.estado === 'sin-servicio' ? 'var(--error)' : '#ffffff'"
                  [attr.stroke-width]="p.estado === 'sin-servicio' ? 2 : 1.5"
                  [class.absorbido]="p.estado === 'absorbido'" />
                <title>{{ p.texto }}</title>
              </g>
            }
            @for (f of m.fincas; track f.cod) {
              <g role="img" [attr.aria-label]="f.texto">
                <rect [attr.x]="f.x - 7" [attr.y]="f.y - 7" width="14" height="14" fill="#1c2b2b" stroke="#ffffff" stroke-width="2" />
                <text class="etiqueta-mapa" [attr.x]="f.x + 10" [attr.y]="f.y + 4">F{{ f.cod }}</text>
              </g>
            }
            @for (q of m.propuestas; track q.n) {
              <g role="img" [attr.aria-label]="q.texto">
                <polygon [attr.points]="(q.x) + ',' + (q.y - 9) + ' ' + (q.x + 9) + ',' + q.y + ' ' + q.x + ',' + (q.y + 9) + ' ' + (q.x - 9) + ',' + q.y"
                  fill="#b3226f" stroke="#ffffff" stroke-width="1.5" />
                <text class="etiqueta-mapa" [attr.x]="q.x + 11" [attr.y]="q.y - 6">P{{ q.n }}</text>
              </g>
            }
          </svg>
          <ul class="leyenda">
            @for (ru of m.rutas; track ru.ruta) {
              <li><span class="swatch" [style.background]="ru.color" aria-hidden="true"></span>{{ ru.texto }}</li>
            }
            <li><span aria-hidden="true">◌</span> Paradero absorbido en la fusión (punteado, experimental)</li>
            <li><span aria-hidden="true">○</span> Paradero sin servicio (contorno rojo)</li>
            <li><span aria-hidden="true">■</span> Finca</li>
            <li><span aria-hidden="true" class="experimental">◆</span> Propuesta de paradero (experimental)</li>
            <li><span aria-hidden="true" style="color: #566868">●</span> Paradero sin ruta asignada (gris)</li>
          </ul>
        } @else {
          <p class="estado">No hay puntos para dibujar.</p>
        }

        <h3>Curvas</h3>
        @if (graficas(); as g) {
          <div class="graficas">
            <figure>
              <figcaption>Costo del bus según personas</figcaption>
              @if (g.costoBus; as c) {
                <app-lab-grafica [g]="c" descripcion="Costo del bus según el número de personas, escalonado: el bus y la cantidad se eligen por costo mínimo con un solo tipo de bus." />
              }
              <p class="nota">Escalonada: el costo sube por tramos cuando hace falta otro bus. Un solo tipo de bus por grupo.</p>
            </figure>
            <figure>
              <figcaption>Costo por persona</figcaption>
              @if (g.costoPersona; as c) {
                <app-lab-grafica [g]="c" descripcion="Costo por persona según el número de personas." />
              }
            </figure>
            <figure>
              <figcaption>Minutos de viaje según distancia</figcaption>
              @if (g.tiempo; as c) {
                <app-lab-grafica [g]="c" descripcion="Minutos de viaje según la distancia en línea recta, a la velocidad elegida y con el tiempo de parada." />
              }
            </figure>
            @if (g.barrido; as c) {
              <figure>
                <figcaption>Barrido: {{ nombreParametro(r.barrido?.parametro) }} contra costo total</figcaption>
                <app-lab-grafica [g]="c" descripcion="Costo total de la solución para cada valor del barrido." />
              </figure>
            }
          </div>
        }

        @if (r.barrido; as b) {
          <h3>Barrido</h3>
          <p class="estado" [class.aviso]="b.saltos.length > 0">{{ textoTendencia(b.tendencia) }}</p>
          @if (b.saltos.length) { <p class="estado aviso">{{ textoSaltos(b.saltos) }}</p> }
          <p class="nota">Describe solo los valores calculados, no una garantía: la heurística no es monótona en general.</p>
          <div class="tabla-wrap">
            <table>
              <caption class="solo-lector">Barrido de {{ nombreParametro(b.parametro) }}</caption>
              <thead><tr><th scope="col">Valor</th><th scope="col">Costo total (COP)</th><th scope="col">Buses</th>
                <th scope="col">Personas sin servicio</th><th scope="col">Rutas</th></tr></thead>
              <tbody>
                @for (f of b.filas; track $index) {
                  <tr><td>{{ f.valor }}</td><td>{{ fmt(f.costo_total) }}</td><td>{{ f.buses }}</td><td>{{ f.personas_sin_servicio }}</td><td>{{ f.rutas }}</td></tr>
                }
              </tbody>
            </table>
          </div>
        }

        <h3>Rutas</h3>
        @if (r.solucion.rutas.length === 0) {
          <p class="estado">No hay rutas en este escenario.</p>
        } @else {
          <div class="tabla-wrap">
            <table>
              <caption class="solo-lector">Rutas de la solución</caption>
              <thead><tr><th scope="col">Ruta</th><th scope="col">Finca</th><th scope="col">Paraderos (orden de recorrido)</th>
                <th scope="col">Personas</th><th scope="col">Por finca</th><th scope="col">Bus</th><th scope="col">Buses</th>
                <th scope="col">Costo (COP)</th><th scope="col">Minutos máx.</th><th scope="col">Km</th></tr></thead>
              <tbody>
                @for (ru of r.solucion.rutas; track ru.ruta) {
                  <tr>
                    <td>{{ ru.ruta }}</td><td>{{ ru.finca }}</td>
                    <td>@for (id of ru.paraderos; track $index) { {{ nombreParadero(id) }}@if (!$last) { → } }</td>
                    <td>{{ ru.personas }}</td><td>{{ textoPorFinca(ru.personas_por_finca) }}</td>
                    <td>{{ ru.tipo_bus }} ({{ ru.capacidad }})</td><td>{{ ru.buses }}</td>
                    <td>{{ fmt(ru.costo_total) }}</td><td>{{ fmt(ru.minutos_max, 1) }}</td><td>{{ fmt(ru.km, 1) }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }

        @if (r.solucion.sin_servicio.length) {
          <h3>Sin servicio</h3>
          <div class="tabla-wrap">
            <table>
              <caption class="solo-lector">Paraderos sin servicio</caption>
              <thead><tr><th scope="col">Finca</th><th scope="col">Paradero</th><th scope="col">Personas</th></tr></thead>
              <tbody>
                @for (s of r.solucion.sin_servicio; track $index) {
                  <tr><td>{{ s.finca }}</td><td>{{ nombreParadero(s.parada_id) }}</td><td>{{ s.personas }}</td></tr>
                }
              </tbody>
            </table>
          </div>
        }

        <h3>Agrupamiento de fincas</h3>
        <p class="nota">Radio {{ fmt(r.agrupamiento.radio_km, 1) }} km y máximo {{ r.agrupamiento.max_fincas }} fincas por grupo. Enlace completo:
          el diámetro de cada grupo no pasa del radio.</p>
        <dl class="kpis">
          <div><dt>Costo sin clusters (COP)</dt><dd>{{ fmt(r.agrupamiento.costo_sin_clusters) }}</dd></div>
          <div><dt>Costo con clusters (COP)</dt><dd>{{ fmt(r.agrupamiento.costo_con_clusters) }}</dd></div>
          <div><dt>Ahorro en este escenario (COP)</dt><dd>{{ fmt(r.agrupamiento.ahorro) }}</dd></div>
        </dl>
        <div class="tabla-wrap">
          <table>
            <caption class="solo-lector">Fincas y grupo de cada una</caption>
            <thead><tr><th scope="col">Finca</th><th scope="col">Grupo</th><th scope="col">Latitud</th><th scope="col">Longitud</th></tr></thead>
            <tbody>
              @for (f of r.agrupamiento.fincas; track f.cod_nivel2) {
                <tr><td>{{ f.cod_nivel2 }}</td><td>{{ f.cluster + 1 }}</td><td>{{ fmt(f.lat, 5) }}</td><td>{{ fmt(f.lon, 5) }}</td></tr>
              }
            </tbody>
          </table>
        </div>

        <h3><span class="etiqueta experimental">Experimental</span> Fusión de paraderos</h3>
        <p class="estado" [class.aviso]="r.fusion_paraderos.costo_despues > r.fusion_paraderos.costo_antes">{{ veredicto(r.fusion_paraderos) }}</p>
        <p class="nota">{{ notaFusion }}</p>
        <dl class="kpis">
          <div><dt>Paraderos antes → después</dt><dd>{{ r.fusion_paraderos.paraderos_antes }} → {{ r.fusion_paraderos.paraderos_despues }}</dd></div>
          <div><dt>Personas que caminan</dt><dd>{{ r.fusion_paraderos.personas_que_caminan }}</dd></div>
          <div><dt>Caminata media / máx. (m)</dt><dd>{{ fmt(r.fusion_paraderos.caminata_media_m) }} / {{ fmt(r.fusion_paraderos.caminata_max_m) }}</dd></div>
          <div><dt>Costo antes (COP)</dt><dd>{{ fmt(r.fusion_paraderos.costo_antes) }}</dd></div>
          <div><dt>Costo después (COP)</dt><dd>{{ fmt(r.fusion_paraderos.costo_despues) }}</dd></div>
        </dl>
        @if (r.fusion_paraderos.absorbidos.length) {
          <div class="tabla-wrap">
            <table>
              <caption class="solo-lector">Paraderos absorbidos</caption>
              <thead><tr><th scope="col">Finca</th><th scope="col">Paradero absorbido</th><th scope="col">Absorbido por</th>
                <th scope="col">Personas</th><th scope="col">Metros</th></tr></thead>
              <tbody>
                @for (a of r.fusion_paraderos.absorbidos; track $index) {
                  <tr><td>{{ a.finca }}</td><td>{{ nombreParadero(a.parada_id) }}</td><td>{{ nombreParadero(a.ancla) }}</td>
                    <td>{{ a.personas }}</td><td>{{ fmt(a.metros) }}</td></tr>
                }
              </tbody>
            </table>
          </div>
        } @else {
          <p class="estado">No se absorbió ningún paradero con el radio elegido.</p>
        }

        <h3><span class="etiqueta experimental">Experimental</span> Propuesta de paraderos nuevos</h3>
        <p class="nota">Una persona queda cubierta si su residencia está a no más del radio de cobertura del punto propuesto. Los candidatos
          son residencias de personas sin cubrir; no es la ubicación óptima.</p>
        <p><strong>Cobertura final:</strong> {{ fmt(r.nuevos_paraderos.cubierto_pct, 1) }} % de {{ r.nuevos_paraderos.personas }} personas.</p>
        @if (r.nuevos_paraderos.propuestas.length) {
          <div class="tabla-wrap">
            <table>
              <caption class="solo-lector">Propuestas de paraderos</caption>
              <thead><tr><th scope="col">Propuesta</th><th scope="col">Latitud</th><th scope="col">Longitud</th>
                <th scope="col">Personas nuevas</th><th scope="col">Cubierto acumulado (%)</th></tr></thead>
              <tbody>
                @for (p of r.nuevos_paraderos.propuestas; track $index) {
                  <tr><td>P{{ $index + 1 }}</td><td>{{ fmt(p.lat, 5) }}</td><td>{{ fmt(p.lon, 5) }}</td>
                    <td>{{ p.personas_nuevas }}</td><td>{{ fmt(p.cubierto_pct_acum, 1) }}</td></tr>
                }
              </tbody>
            </table>
          </div>
        } @else {
          <p class="estado">No hay propuestas en este escenario.</p>
        }
      </section>
    }
  `,
  styles: [`
    .etiqueta { display: inline-block; font-size: .78rem; font-weight: 700; padding: .1rem .5rem; border: 1px solid currentColor; border-radius: 999px; vertical-align: middle; }
    .sintetico { color: var(--enlace); }
    .experimental { color: var(--fucsia); }
    .bloque { margin-bottom: 1.5rem; }
    .controles fieldset { border: 1px solid var(--borde); border-radius: 8px; margin: 0 0 .75rem; padding: .6rem .8rem; }
    .controles legend { font-weight: 600; padding: 0 .3rem; }
    .controles .filtros { margin-bottom: 0; }
    .mapa { width: 100%; height: auto; border: 1px solid var(--borde); border-radius: 8px; }
    .mapa .fondo { fill: var(--superficie); }
    .mapa .etiqueta-mapa { font: 12px system-ui, sans-serif; fill: var(--texto); }
    .mapa .absorbido { fill-opacity: .3; stroke-dasharray: 4 3; stroke: var(--suave); }
    .leyenda { display: flex; flex-wrap: wrap; gap: .4rem 1rem; list-style: none; padding: 0; font-size: .9rem; }
    .swatch { display: inline-block; width: .9rem; height: .9rem; border-radius: 50%; vertical-align: middle; margin-right: .3rem; border: 1px solid var(--texto); }
    .graficas { display: grid; grid-template-columns: repeat(auto-fit, minmax(20rem, 1fr)); gap: 1rem; }
    figure { margin: 0; }
    figcaption { font-weight: 600; margin-bottom: .3rem; }
  `],
})
export class Laboratorio implements OnInit {
  private api = inject(ApiService);
  private destruir = inject(DestroyRef);

  readonly rangos = RANGOS;
  readonly maxValores = MAX_VALORES_BARRIDO;
  readonly fmt = fmt;
  readonly textoTendencia = textoTendencia;
  readonly textoSaltos = textoSaltos;
  readonly textoPorFinca = textoPorFinca;
  readonly veredicto = veredictoFusion;
  readonly notaFusion = NOTA_FUSION;
  /** Estado del formulario: lo escribe ngModel. */
  readonly f: Campos = formularioInicial();

  readonly resultado = signal<LaboratorioRespuesta | null>(null);
  readonly cargando = signal(false);
  readonly error = signal('');
  readonly errores = signal<Record<string, string>>({});

  readonly mapa = computed(() => {
    const r = this.resultado();
    return r ? construirMapa(r) : null;
  });

  readonly paraderoPorId = computed(() => new Map((this.resultado()?.escenario.paraderos ?? []).map((p) => [p.parada_id, p])));

  readonly graficas = computed(() => {
    const r = this.resultado();
    if (!r) return null;
    const c = r.curvas;
    return {
      costoBus: graficar(c.costo_bus_por_personas.map((p) => ({ x: p.personas, y: p.costo })),
        { etiquetaX: 'Personas', etiquetaY: 'Costo (COP)', escalonada: true }),
      costoPersona: graficar(c.costo_por_persona.map((p) => ({ x: p.personas, y: p.costo_por_persona })),
        { etiquetaX: 'Personas', etiquetaY: 'Costo por persona (COP)' }),
      tiempo: graficar(c.tiempo_vs_distancia.map((p) => ({ x: p.km, y: p.minutos })),
        { etiquetaX: 'Distancia en línea recta (km)', etiquetaY: 'Minutos de viaje' }),
      barrido: r.barrido ? graficar(r.barrido.filas.map((p) => ({ x: p.valor, y: p.costo_total })),
        { etiquetaX: NOMBRE_PARAMETRO[r.barrido.parametro], etiquetaY: 'Costo total (COP)', marcadores: true }) : null,
    };
  });

  private sub?: Subscription;
  private temporizador?: ReturnType<typeof setTimeout>;

  constructor() {
    this.destruir.onDestroy(() => {
      clearTimeout(this.temporizador);
      this.sub?.unsubscribe();
    });
  }

  ngOnInit() {
    this.ejecutar();
  }

  /** Re-ejecución al cambiar un control: espera a que la persona deje de escribir. */
  programar() {
    clearTimeout(this.temporizador);
    this.temporizador = setTimeout(() => this.ejecutar(), DEMORA_MS);
  }

  ejecutar() {
    clearTimeout(this.temporizador);
    const { cuerpo, errores } = construirCuerpo(this.f);
    this.errores.set(errores);
    if (!cuerpo) {
      this.error.set('Revisa los valores marcados; no se calculó nada.');
      return;
    }
    this.sub?.unsubscribe();
    this.cargando.set(true);
    this.error.set('');
    this.sub = this.api.post<LaboratorioRespuesta>('/laboratorio/ejecutar', cuerpo).subscribe({
      next: (r) => {
        this.resultado.set(r);
        this.cargando.set(false);
      },
      error: (e: ApiError) => {
        this.cargando.set(false);
        this.errores.set(e.porCampo());
        this.error.set(e.message);
      },
    });
  }

  errorDe(clave: string): string {
    const e = this.errores();
    if (e[clave]) return e[clave];
    if (clave === 'barrido') return Object.entries(e).find(([k]) => k.startsWith('barrido'))?.[1] ?? '';
    return '';
  }

  nombreParadero(id: number): string {
    return this.paraderoPorId().get(id)?.nombre ?? `Paradero ${id}`;
  }

  nombreParametro(p: ParametroBarrido | undefined): string {
    return p ? NOMBRE_PARAMETRO[p] : '';
  }
}
