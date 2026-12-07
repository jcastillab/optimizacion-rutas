export type Rol = 'admin' | 'lector';
export interface Usuario { id: number; usuario: string; nombre: string; rol: Rol; activo: boolean; }
export interface Pagina<T> { items: T[]; total: number; pagina: number; por_pagina: number; }
export interface ErrorDetalle { campo: string; mensaje: string; }
export interface Parada { id: number; nombre: string | null; lat: number | null; lon: number | null; }
export interface Resumen {
  rutas: number; buses: number; personas: number; costo_total: number;
  costo_red_actual: number | null; diferencia_pct: number | null; personas_sin_servicio: number; personas_sin_paradero?: number;
  /** Siempre en corridas nuevas; puede faltar en las viejas. */
  advertencias?: string[];
  /** Indicadores: solo en corridas nuevas. */
  ocupacion_pct?: number | null; costo_por_persona?: number | null; km_total?: number;
  minutos_prom?: number | null; minutos_max?: number | null; cobertura_pct?: number | null;
  /** Solo en corridas con escenario: demanda hipotética agregada. */
  personas_sinteticas?: number;
  /** Solo con agrupar fincas: rutas que bajan personas en más de una finca. */
  rutas_multifinca?: number;
  /** Solo con jornadas o regreso. Las horas extra son lo que pasa de las horas normales; no incluyen recargo de tarifa. */
  costo_ida?: number; costo_regreso?: number; personas_hora_extra?: number; horas_extra_personas?: number;
  costo_regreso_hora_extra?: number; personas_sin_jornada?: number;
}
export interface RutaSimulada {
  ruta_simulada: number; finca_id: number; finca_nombre?: string | null; paraderos: Parada[]; personas: number; km: number;
  minutos_max: number; tipo_bus: string; capacidad: number; buses: number; costo_total: number;
  /** Recorrido por calles [lat, lon]; null si se calculó en línea recta o la corrida es anterior. */
  geometria?: [number, number][] | null;
  /** Fincas en orden de descarga con las personas que bajan en cada una; null/ausente en corridas anteriores. */
  fincas?: { id: number; nombre: string | null; personas: number }[] | null;
  /** Ausente en corridas anteriores (= ida). En el regreso el bus sale de la finca y deja a la gente. */
  sentido?: 'ida' | 'regreso';
  /** Hora del grupo: entrada en la ida, salida en el regreso; null si no se separó por jornada. */
  hora?: string | null;
}
export interface SinServicio {
  finca_id: number; paradero_id: number; personas: number;
  /** Snapshot de la corrida; null si es una corrida vieja y el registro ya no existe. */
  paradero_nombre?: string | null; lat?: number | null; lon?: number | null; finca_nombre?: string | null;
}
export interface Corrida {
  id: number; creada: string; usuario: string;
  parametros: { velocidad_kmh: number; tiempo_max_min: number; modo_distancia?: 'haversine' | 'carretera';
    /** Solo si se pidió agrupar fincas cercanas: grupos de ids de finca que pudieron compartir ruta. */
    agrupar_fincas?: boolean; clusters?: number[][];
    sentido?: 'ida' | 'regreso' | 'ambos'; jornadas?: boolean;
    /** Snapshot del escenario aplicado; ausente en la corrida base. */
    escenario?: { id: number; nombre: string; factor_global: number; factor_por_finca: Record<string, number>; semilla: number } };
  resumen: Resumen; rutas?: RutaSimulada[]; sin_servicio?: SinServicio[];
}
export interface Trabajo {
  id: number; estado: 'pendiente' | 'ejecutando' | 'terminado' | 'error';
  parametros: { velocidad_kmh: number | null; tiempo_max_min: number | null; escenario_id?: number | null; agrupar_fincas?: boolean; sentido?: string; jornadas?: boolean };
  creado: string; iniciado: string | null; terminado: string | null;
  corrida_id: number | null; error: string | null;
}
export interface Evento {
  id: number; fecha: string; usuario: string | null; accion: string; entidad: string | null;
  entidad_id: number | null; detalle: string | null; request_id: string | null;
}
export interface Finca { id: number; nombre: string; cod_nivel2: number | null; lat: number; lon: number; activo: boolean; }
export interface Escenario {
  id: number; nombre: string; factor_global: number; factor_por_finca: Record<string, number>; semilla: number; creado: string;
}
export interface CorridaRef { corrida_id: number; creada: string; parametros: Corrida['parametros']; resumen: Resumen; }
export interface Comparacion {
  escenario: CorridaRef | null; base: CorridaRef | null;
  diferencias: Record<string, number | null> | null; avisos: string[];
}
