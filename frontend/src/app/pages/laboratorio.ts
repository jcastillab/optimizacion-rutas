import { Component, DestroyRef, ElementRef, Injector, OnInit, afterNextRender, computed, effect, inject, input, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import * as L from 'leaflet';
import { Subscription } from 'rxjs';
import { ApiError, ApiService } from '../core/api.service';
import { LabBarrido, LabParametros, LaboratorioRespuesta, LabFusion, LabSalto, ParametroBarrido } from '../core/models';
import { CAPAS } from '../shared/mapa-ruta';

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
  // Copiado a mano de docs/CONTRATO_API.md (laboratorio_costo_minuto_persona_max); actualizar a mano si cambia.
  costo_minuto_persona: { min: 0, max: 10000 },
} satisfies Record<string, Rango>;
export type Clave = keyof typeof RANGOS;
const CLAVES = Object.keys(RANGOS) as Clave[];

/** Valores por defecto copiados a mano de docs/CONTRATO_API.md (no vienen del servidor): si cambian allí, actualízalos aquí a mano. */
export const DEFECTOS: Record<Clave, number> = {
  semilla: 7, n_fincas: 3, n_paraderos: 12, n_personas: 60, velocidad_kmh: 25, tiempo_max_min: 60,
  radio_cluster_km: 3, max_fincas: 4, radio_fusion_m: 300, k_nuevos: 3, radio_cobertura_m: 300, costo_minuto_persona: 0,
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

/**
 * Costo de minutos-persona a mostrar. El servidor ya da 0 cuando el costo por minuto es 0; esto solo evita mostrar
 * un valor residual del resultado anterior si el precio usado fue 0.
 */
export function costoMinutosMostrado(valor: number, costoMinutoPersona: number): number {
  return costoMinutoPersona > 0 ? valor : 0;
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

/* ---------- Mapa (Leaflet, mismo fondo que el simulador) ---------- */

export function colorRuta(i: number): string {
  return COLORES[i % COLORES.length];
}

/** Color de la finca y del último tramo hasta ella (igual que mapa-ruta). */
const COLOR_FINCA = '#E64393';
/** Paraderos de las rutas no elegidas cuando se ve una sola: grises y tenues. */
const ESTILO_TENUE: L.CircleMarkerOptions = { color: '#9aa8a8', weight: 1, fillColor: '#c9d2d2', fillOpacity: 0.6 };
/** Tramos más cortos que esto (px en pantalla) no llevan flecha: no se distingue el sentido. */
const MIN_TRAMO_FLECHA_PX = 12;

export type Tramo = [[number, number], [number, number]];

/** Una ruta del escenario: paraderos con coordenadas en orden de recogida, fincas y la polilínea completa. */
export interface RutaMapa {
  ruta: number; color: string; coords: [number, number][]; texto: string;
  paradas: { n: number; id: number; nombre: string; lat: number; lon: number }[];
  fincas: [number, number][];
}

/**
 * Trazos de una ruta: `recogida` son sus paraderos en orden (1→n); `final` es el último paradero seguido de las
 * fincas (el tramo punteado). Sin paraderos, `final` son solo las fincas.
 */
export function trazosDeRuta(ru: RutaMapa): { recogida: [number, number][]; final: [number, number][] } {
  const recogida = ru.paradas.map((p): [number, number] => [p.lat, p.lon]);
  const final = recogida.length ? [recogida[recogida.length - 1], ...ru.fincas] : [...ru.fincas];
  return { recogida, final };
}

/** Pares consecutivos de una polilínea: cada tramo va de un punto al siguiente. */
export function tramosDe(puntos: [number, number][]): Tramo[] {
  return puntos.slice(1).map((p, i): Tramo => [puntos[i], p]);
}

export function puntoMedio(a: [number, number], b: [number, number]): [number, number] {
  return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
}

/** Una flecha de sentido: en el punto medio de un tramo, girada hacia el siguiente punto. */
export interface Flecha { punto: [number, number]; grados: number; color: string; }

/**
 * Flechas de una ruta: una por tramo cuyo largo en pantalla es al menos MIN_TRAMO_FLECHA_PX. `proyectar` es la
 * proyección de la vista actual (píxeles del contenedor). El ángulo sale de esa proyección (Mercator, conforme), así
 * que no depende del zoom; el largo sí, por eso el resultado se rehace en cada cambio de zoom.
 */
export function flechasDeRuta(ru: RutaMapa, proyectar: (ll: [number, number]) => { x: number; y: number }): Flecha[] {
  const { recogida, final } = trazosDeRuta(ru);
  const tramos = [
    ...tramosDe(recogida).map((t) => ({ t, color: ru.color })),
    ...tramosDe(final).map((t) => ({ t, color: COLOR_FINCA })),
  ];
  const salida: Flecha[] = [];
  for (const { t: [a, b], color } of tramos) {
    const pa = proyectar(a), pb = proyectar(b);
    const dx = pb.x - pa.x, dy = pb.y - pa.y;
    if (Math.hypot(dx, dy) < MIN_TRAMO_FLECHA_PX) continue;
    salida.push({ punto: puntoMedio(a, b), grados: (Math.atan2(dy, dx) * 180) / Math.PI, color });
  }
  return salida;
}

export type EstadoParadero = 'ruta' | 'absorbido' | 'sin-servicio' | 'sin-ruta';
/** Coordenadas reales de la API, listas para Leaflet. Las rutas van en línea recta, no por calles. */
export interface MapaGeo {
  paraderos: { id: number; lat: number; lon: number; r: number; estado: EstadoParadero; color: string; texto: string }[];
  fincas: { cod: number; lat: number; lon: number; texto: string }[];
  rutas: RutaMapa[];
  propuestas: { n: number; lat: number; lon: number; texto: string }[];
  /** Todos los puntos dibujados (paraderos, fincas y propuestas): el mapa se encuadra con ellos. */
  puntos: [number, number][];
}

const TEXTO_ESTADO: Record<EstadoParadero, string> = {
  ruta: 'en una ruta', absorbido: 'absorbido en la fusión (experimental)', 'sin-servicio': 'sin servicio', 'sin-ruta': 'sin ruta asignada',
};

/** Mapa del escenario: paraderos con radio según personas, rutas en orden de recorrido, fincas y propuestas. */
export function construirMapa(r: LaboratorioRespuesta): MapaGeo | null {
  const puntos: [number, number][] = [
    ...r.escenario.paraderos.map((p): [number, number] => [p.lat, p.lon]),
    ...r.escenario.fincas.map((f): [number, number] => [f.lat, f.lon]),
    ...r.nuevos_paraderos.propuestas.map((p): [number, number] => [p.lat, p.lon]),
  ];
  if (!puntos.length) return null;
  const maxPersonas = Math.max(1, ...r.escenario.paraderos.map((p) => p.personas));
  const rutaDe = new Map<number, number>();
  r.solucion.rutas.forEach((ru, i) => ru.paraderos.forEach((id) => { if (!rutaDe.has(id)) rutaDe.set(id, i); }));
  const absorbidos = new Set(r.fusion_paraderos.absorbidos.map((a) => a.parada_id));
  const sinServicio = new Set(r.solucion.sin_servicio.map((s) => s.parada_id));
  const paraderoPorId = new Map(r.escenario.paraderos.map((p) => [p.parada_id, p]));
  const fincaPorCod = new Map(r.escenario.fincas.map((f) => [f.cod_nivel2, f]));

  return {
    puntos,
    paraderos: r.escenario.paraderos.map((p) => {
      const idx = rutaDe.get(p.parada_id);
      const estado: EstadoParadero = absorbidos.has(p.parada_id) ? 'absorbido'
        : sinServicio.has(p.parada_id) ? 'sin-servicio' : idx !== undefined ? 'ruta' : 'sin-ruta';
      return {
        id: p.parada_id, lat: p.lat, lon: p.lon, r: 4 + 10 * Math.sqrt(p.personas / maxPersonas), estado,
        color: idx !== undefined ? colorRuta(idx) : '#566868',
        texto: `Paradero ${p.nombre}: ${p.personas} personas, ${TEXTO_ESTADO[estado]}`,
      };
    }),
    fincas: r.escenario.fincas.map((f) => ({ cod: f.cod_nivel2, lat: f.lat, lon: f.lon, texto: `Finca ${f.cod_nivel2}` })),
    rutas: r.solucion.rutas.map((ru, i) => {
      const coords: [number, number][] = [
        ...ru.paraderos.flatMap((id) => { const p = paraderoPorId.get(id); return p ? [[p.lat, p.lon] as [number, number]] : []; }),
        ...ru.fincas.flatMap((cod) => { const f = fincaPorCod.get(cod); return f ? [[f.lat, f.lon] as [number, number]] : []; }),
      ];
      const paradas = ru.paraderos.flatMap((id, k) => {
        const p = paraderoPorId.get(id);
        return p ? [{ n: k + 1, id, nombre: p.nombre, lat: p.lat, lon: p.lon }] : [];
      });
      const fincasRuta = ru.fincas.flatMap((cod) => { const f = fincaPorCod.get(cod); return f ? [[f.lat, f.lon] as [number, number]] : []; });
      return {
        ruta: ru.ruta, color: colorRuta(i), coords,
        texto: `Ruta ${ru.ruta}: finca ${ru.finca}, ${ru.paraderos.length} paraderos, ${fmt(ru.personas)} personas`,
        paradas, fincas: fincasRuta,
      };
    }),
    propuestas: r.nuevos_paraderos.propuestas.map((p, i) => ({
      n: i + 1, lat: p.lat, lon: p.lon, texto: `Propuesta ${i + 1} (experimental): ${p.personas_nuevas} personas nuevas`,
    })),
  };
}

/** Estilo de Leaflet por estado: absorbido punteado y translúcido, sin servicio con borde de error. */
export function estiloParadero(estado: EstadoParadero, color: string): L.CircleMarkerOptions {
  switch (estado) {
    case 'absorbido': return { color: '#566868', weight: 1.5, dashArray: '4 3', fillColor: color, fillOpacity: 0.25 };
    case 'sin-servicio': return { color: '#b3261e', weight: 3, fillColor: '#ffffff', fillOpacity: 0.7 };
    default: return { color: '#ffffff', weight: 1.5, fillColor: color, fillOpacity: 0.95 };
  }
}

/**
 * Flecha de sentido: triángulo SVG de 16 px girado con atributo transform (no style=""), así que no depende del CSP.
 * Relleno del color de la ruta y borde blanco de 2 px: se distingue de la línea y del fondo del mapa.
 */
const iconoFlecha = (color: string, grados: number) => `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="-8 -8 16 16">`
  + `<path d="M-6 -5 L6 0 L-6 5 Z" fill="${color}" stroke="#ffffff" stroke-width="2" stroke-linejoin="round" transform="rotate(${grados.toFixed(1)})"/></svg>`;
/** Panel de Leaflet de las flechas: sobre las líneas y bajo los marcadores (paradas, fincas), que no quedan tapados. */
const PANEL_FLECHAS = 'flechas';
const Z_PANEL_FLECHAS = '550';

/** Los iconos de finca y propuesta son SVG con atributos (sin estilos CSS ni style=""), así que no dependen del CSP. */
const iconoFinca = (cod: number) => `<svg xmlns="http://www.w3.org/2000/svg" width="80" height="24" viewBox="0 0 80 24">`
  + `<rect x="0" y="5" width="14" height="14" fill="#1c2b2b" stroke="#ffffff" stroke-width="2"/>`
  + `<text x="20" y="16" font-family="system-ui, sans-serif" font-size="12" font-weight="700" fill="#1c2b2b" stroke="#ffffff" stroke-width="3" paint-order="stroke">F${cod}</text></svg>`;
const iconoPropuesta = (n: number) => `<svg xmlns="http://www.w3.org/2000/svg" width="60" height="18" viewBox="0 0 60 18">`
  + `<polygon points="9,0 18,9 9,18 0,9" fill="#b3226f" stroke="#ffffff" stroke-width="1.5"/>`
  + `<text x="22" y="13" font-family="system-ui, sans-serif" font-size="12" font-weight="700" fill="#1c2b2b" stroke="#ffffff" stroke-width="3" paint-order="stroke">P${n}</text></svg>`;

/** Los tooltips de Leaflet aceptan HTML: el nombre del paradero se escapa antes de mostrarlo. */
function escapar(t: string): string {
  return t.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

const MARGEN_MAPA_PX = 32;
const ZOOM_MAX_MAPA = 15;
const ZOOM_PUNTO_UNICO = 14;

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
            <label>Costo por minuto-persona (COP/min)
              <input type="number" name="costo_minuto_persona" step="any" [attr.min]="rangos.costo_minuto_persona.min" [attr.max]="rangos.costo_minuto_persona.max"
                [(ngModel)]="f.costo_minuto_persona" [attr.aria-invalid]="errorDe('costo_minuto_persona') ? true : null" aria-describedby="e-costo_minuto_persona" />
              <small class="error" id="e-costo_minuto_persona">{{ errorDe('costo_minuto_persona') }}</small>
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
          <div><dt>Costo de buses (COP)</dt><dd>{{ fmt(r.solucion.costo_total) }}</dd></div>
          <div><dt>Costo de minutos-persona (COP)</dt><dd>{{ fmt(costoMinutos(r.solucion.costo_minutos_total)) }}</dd></div>
          <div><dt>Costo total con minutos (COP)</dt><dd>{{ fmt(r.solucion.costo_total_con_minutos) }}</dd></div>
          <div><dt>Personas atendidas</dt><dd>{{ r.solucion.personas_servidas }}</dd></div>
          <div><dt>Personas sin servicio</dt><dd>{{ r.solucion.personas_sin_servicio }}</dd></div>
        </dl>
        <p class="nota">El costo por minuto-persona influye en qué rutas se eligen, así que el costo de buses puede cambiar al
          variar ese valor. Por eso se muestra aparte: «Costo de buses» no incluye los minutos-persona.</p>

        <h3>Mapa <span class="etiqueta sintetico">Sintético</span></h3>
        <p class="nota">Escenario sintético y aleatorio (la semilla solo lo hace repetible): no son datos reales. Cada ruta recoge en el
          orden de recogida hacia su finca que entrega el simulador. Las rutas son líneas rectas entre paraderos y hasta la finca,
          no el recorrido por calles. Cambia el fondo (terreno, satélite, calles) con el control de la esquina del mapa.</p>
        @if (mapaGeo(); as m) {
          <p>
            <label>Ruta en el mapa
              <select name="rutaMapa" (change)="elegirRuta($event)">
                <option value="todas" [selected]="seleccion() === 'todas'">Todas</option>
                @for (ru of m.rutas; track ru.ruta) {
                  <option [value]="ru.ruta" [selected]="seleccion() === ru.ruta">{{ ru.texto }}</option>
                }
              </select>
            </label>
          </p>
        }
        <div #lienzo class="mapa-lab" role="img"
          aria-label="Mapa del escenario sintético con paraderos, rutas, fincas y propuestas sobre un fondo de mapa. Con una ruta elegida, sus paraderos van numerados en orden de recogida. La lista debajo describe cada color."
          [hidden]="!mapaGeo()"></div>
        @if (mapaGeo(); as m) {
          <ul class="leyenda">
            @if (seleccion() === 'todas') {
              <li>Todas las rutas a la vez: cada color es una ruta. Elige una ruta para ver su orden de recogida.</li>
            } @else {
              <li>Línea continua: recogida en orden 1→n; punteada: último tramo a la finca</li>
              <li>Flechas: sentido de recorrido de la ruta elegida. Paraderos numerados según el orden de recogida.</li>
            }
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
                <th scope="col">Costo buses (COP)</th><th scope="col">Minutos máx.</th><th scope="col">Minutos-persona</th>
                <th scope="col">Costo minutos (COP)</th><th scope="col">Km</th></tr></thead>
              <tbody>
                @for (ru of r.solucion.rutas; track ru.ruta) {
                  <tr>
                    <td>{{ ru.ruta }}</td><td>{{ ru.finca }}</td>
                    <td>@for (id of ru.paraderos; track $index) { {{ nombreParadero(id) }}@if (!$last) { → } }</td>
                    <td>{{ ru.personas }}</td><td>{{ textoPorFinca(ru.personas_por_finca) }}</td>
                    <td>{{ ru.tipo_bus }} ({{ ru.capacidad }})</td><td>{{ ru.buses }}</td>
                    <td>{{ fmt(ru.costo_total) }}</td><td>{{ fmt(ru.minutos_max, 1) }}</td><td>{{ fmt(ru.minutos_persona, 1) }}</td>
                    <td>{{ fmt(costoMinutos(ru.costo_minutos)) }}</td><td>{{ fmt(ru.km, 1) }}</td>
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
    .mapa-lab { width: 100%; height: 28rem; border: 1px solid var(--borde); border-radius: 8px; margin-bottom: .6rem; }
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
  /** Costo por minuto-persona con el que se calculó el resultado que se muestra (no el valor del formulario). */
  readonly costoMinutoUsado = signal(0);

  readonly mapaGeo = computed(() => {
    const r = this.resultado();
    return r ? construirMapa(r) : null;
  });
  /** Ruta elegida en el mapa (su número) o 'todas'. Sin elegir, se muestra la primera. */
  private readonly elegida = signal<number | 'todas' | null>(null);
  readonly seleccion = computed<number | 'todas' | null>(() => {
    const m = this.mapaGeo();
    if (!m || !m.rutas.length) return null;
    const e = this.elegida();
    if (e === 'todas') return 'todas';
    return m.rutas.some((r) => r.ruta === e) ? e : m.rutas[0].ruta;
  });
  private lienzo = viewChild<ElementRef<HTMLDivElement>>('lienzo');
  private readonly injector = inject(Injector);
  /** Un solo mapa por componente: se reutiliza entre resultados y se quita al destruir o si cambia su contenedor. */
  private leaflet: L.Map | null = null;
  private capasMapa: L.LayerGroup | null = null;
  /** Ruta elegida cuyas flechas están dibujadas (null si se ven todas) y su capa de flechas. */
  private rutaFlechas: RutaMapa | null = null;
  private flechas: L.LayerGroup | null = null;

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
      this.quitarMapa();
    });
    effect(() => {
      const g = this.mapaGeo(), sel = this.seleccion();
      if (!g) return;
      // Después del render: el contenedor deja de estar [hidden] en esta misma pasada. Pintarlo antes lo mide con
      // tamaño 0 y el encuadre (zoom) sale mal.
      afterNextRender(() => {
        const el = this.lienzo()?.nativeElement;
        if (el) this.pintar(el, g, sel);
      }, { injector: this.injector });
    });
  }

  private crearMapa(el: HTMLElement): L.Map {
    const capas = CAPAS.map((c) => L.tileLayer(c.url, c.opciones));
    const m = L.map(el, { layers: [capas[0]], zoomControl: true });
    L.control.layers(Object.fromEntries(CAPAS.map((c, i) => [c.nombre, capas[i]])), {}, { collapsed: true }).addTo(m);
    L.control.scale({ imperial: false }).addTo(m);
    m.createPane(PANEL_FLECHAS).style.zIndex = Z_PANEL_FLECHAS;
    // El tamaño en pantalla de un tramo cambia con el zoom: las flechas se rehacen con la vista que se ve.
    m.on('zoomend', () => this.dibujarFlechas());
    return m;
  }

  private pintar(el: HTMLElement, g: MapaGeo, sel: number | 'todas' | null) {
    if (this.leaflet && this.leaflet.getContainer() !== el) this.quitarMapa();
    this.leaflet ??= this.crearMapa(el);
    const mapa = this.leaflet;
    mapa.invalidateSize();  // antes de encuadrar: el tamaño del contenedor define el zoom
    this.capasMapa?.remove();
    const grupo = (this.capasMapa = L.layerGroup().addTo(mapa));
    const unaRuta = sel !== null && sel !== 'todas' ? g.rutas.find((r) => r.ruta === sel) ?? null : null;
    const idsRuta = new Set(unaRuta?.paradas.map((p) => p.id));
    // Primero las rutas, para que los marcadores queden encima.
    if (unaRuta) {
      // Una sola ruta: recogida en línea continua de color fuerte y último tramo punteado hacia la finca.
      const { recogida, final } = trazosDeRuta(unaRuta);
      if (recogida.length > 1) {
        L.polyline(recogida, { color: unaRuta.color, weight: 5, opacity: 0.9 }).bindTooltip(escapar(unaRuta.texto), { sticky: true }).addTo(grupo);
      }
      if (final.length > 1) L.polyline(final, { color: COLOR_FINCA, weight: 3, dashArray: '10 8' }).addTo(grupo);
    } else {
      for (const ru of g.rutas) {
        L.polyline(ru.coords, { color: ru.color, weight: 3, opacity: 0.85 }).bindTooltip(escapar(ru.texto), { sticky: true }).addTo(grupo);
      }
    }
    for (const p of g.paraderos) {
      if (idsRuta.has(p.id)) continue;  // los de la ruta elegida se dibujan numerados, abajo
      // Con una ruta elegida, el resto queda tenue (sin línea); el sin servicio conserva su borde de error.
      const estilo = !unaRuta || p.estado === 'sin-servicio' ? estiloParadero(p.estado, p.color) : ESTILO_TENUE;
      L.circleMarker([p.lat, p.lon], { radius: p.r, ...estilo }).bindTooltip(escapar(p.texto)).addTo(grupo);
    }
    if (unaRuta) {
      for (const p of unaRuta.paradas) {
        L.marker([p.lat, p.lon], {
          icon: L.divIcon({ className: '', html: `<span class="marca-parada">${p.n}</span>`, iconSize: [28, 28], iconAnchor: [14, 14] }),
          title: `${p.n}. ${p.nombre}`, alt: `Paradero ${p.n}`,
        }).bindTooltip(escapar(`${p.n}. ${p.nombre}`), { direction: 'top', offset: [0, -12] }).addTo(grupo);
      }
    }
    for (const f of g.fincas) {
      L.marker([f.lat, f.lon], { icon: L.divIcon({ className: '', html: iconoFinca(f.cod), iconSize: [80, 24], iconAnchor: [7, 12] }) })
        .bindTooltip(escapar(f.texto), { direction: 'top', offset: [0, -10] }).addTo(grupo);
    }
    for (const q of g.propuestas) {
      L.marker([q.lat, q.lon], { icon: L.divIcon({ className: '', html: iconoPropuesta(q.n), iconSize: [60, 18], iconAnchor: [9, 9] }) })
        .bindTooltip(escapar(q.texto), { direction: 'top', offset: [0, -10] }).addTo(grupo);
    }
    // Con una ruta elegida, el encuadre es el de esa ruta; si no tiene coordenadas, el de todo el escenario.
    const puntosVista = unaRuta?.coords.length ? unaRuta.coords : g.puntos;
    if (puntosVista.length === 1) mapa.setView(puntosVista[0], ZOOM_PUNTO_UNICO);
    else if (puntosVista.length) mapa.fitBounds(L.latLngBounds(puntosVista), { padding: [MARGEN_MAPA_PX, MARGEN_MAPA_PX], maxZoom: ZOOM_MAX_MAPA });
    this.rutaFlechas = unaRuta;
    this.dibujarFlechas();
  }

  /**
   * Flechas de la ruta elegida con la vista actual (ver flechasDeRuta). Se llama al pintar y en cada zoomend; si el
   * mapa aún anima el encuadre, el zoomend final corrige las flechas.
   */
  private dibujarFlechas() {
    this.flechas?.remove();
    this.flechas = null;
    const mapa = this.leaflet, ru = this.rutaFlechas;
    if (!mapa || !ru) return;
    const grupo = (this.flechas = L.layerGroup().addTo(mapa));
    for (const f of flechasDeRuta(ru, (ll) => mapa.latLngToContainerPoint(ll))) {
      L.marker(f.punto, {
        icon: L.divIcon({ className: '', html: iconoFlecha(f.color, f.grados), iconSize: [16, 16], iconAnchor: [8, 8] }),
        interactive: false, keyboard: false, pane: PANEL_FLECHAS,
      }).addTo(grupo);
    }
  }

  private quitarMapa() {
    this.leaflet?.remove();  // quita también sus capas y controles
    this.leaflet = null;
    this.capasMapa = null;
    this.flechas = null;
    this.rutaFlechas = null;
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
    const costoMinuto = cuerpo.costo_minuto_persona ?? 0;
    this.sub = this.api.post<LaboratorioRespuesta>('/laboratorio/ejecutar', cuerpo).subscribe({
      next: (r) => {
        this.resultado.set(r);
        this.costoMinutoUsado.set(costoMinuto);
        this.cargando.set(false);
      },
      error: (e: ApiError) => {
        this.cargando.set(false);
        this.errores.set(e.porCampo());
        this.error.set(e.message);
      },
    });
  }

  /** Valor del select: 'todas' o el número de la ruta. */
  elegirRuta(e: Event) {
    const v = (e.target as HTMLSelectElement).value;
    this.elegida.set(v === 'todas' ? 'todas' : Number(v));
  }

  /** Minutos-persona en COP para mostrar, según el costo por minuto con el que se calculó el resultado. */
  costoMinutos(valor: number): number {
    return costoMinutosMostrado(valor, this.costoMinutoUsado());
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
