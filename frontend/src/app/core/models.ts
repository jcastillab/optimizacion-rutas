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
  /** Uso de la flota por tipo de bus: `usados` a la vez (el mayor de un grupo) frente a `disponibles` (null = sin límite). */
  flota?: { tipo: string; disponibles: number | null; usados: number; excedidos: number }[];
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
    /** Minutos de detención por paradero y factor sobre los minutos del motor (solo carretera); ausentes en corridas viejas. */
    tiempo_parada_min?: number; factor_tiempo?: number;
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

// Laboratorio de simulación (POST /api/laboratorio/ejecutar). Escenario SINTÉTICO, solo lectura. Contrato: docs/CONTRATO_API.md.
export type ParametroBarrido = 'velocidad_kmh' | 'tiempo_max_min' | 'radio_cluster_km';
/** Cuerpo del laboratorio. Todos los campos son opcionales en el servidor. */
export interface LabParametros {
  semilla?: number; n_fincas?: number; n_paraderos?: number; n_personas?: number;
  velocidad_kmh?: number; tiempo_max_min?: number; agrupar?: boolean; radio_cluster_km?: number; max_fincas?: number;
  radio_fusion_m?: number; k_nuevos?: number; radio_cobertura_m?: number;
  /** COP por minuto-persona de viaje. Solo para esta petición; 0 por defecto. */
  costo_minuto_persona?: number;
  barrido?: { parametro: ParametroBarrido; valores: number[] } | null;
}
export interface LabParadero { parada_id: number; nombre: string; lat: number; lon: number; personas: number; }
export interface LabFinca { cod_nivel2: number; lat: number; lon: number; }
export interface LabRuta {
  ruta: number; finca: number; fincas: number[]; paraderos: number[]; personas: number;
  /** Texto "finca:personas" separado por espacios, p. ej. "1:12 3:4". Solo se muestra. */
  personas_por_finca: string; tipo_bus: string; capacidad: number; buses: number; costo_total: number;
  /** Minutos reales del mayor viaje de una persona, con el tiempo de parada. */
  minutos_max: number;
  /** Minutos de viaje sumados sobre las personas de la ruta (sin redondear). */
  minutos_persona: number;
  /** COP = costo_minuto_persona × minutos_persona; 0 si el costo por minuto es 0. */
  costo_minutos: number;
  /** Km reales del recorrido. */
  km: number;
}
export interface LabSinServicio { finca: number; parada_id: number; personas: number; }
export interface LabSolucion {
  /** Solo buses (COP). */
  costo_total: number;
  /** Suma de rutas[].costo_minutos (COP); 0 si costo_minuto_persona es 0. */
  costo_minutos_total: number;
  /** costo_total + costo_minutos_total (COP). */
  costo_total_con_minutos: number;
  buses: number; personas_servidas: number; personas_sin_servicio: number;
  rutas: LabRuta[]; sin_servicio: LabSinServicio[];
}
export interface LabCurvas {
  costo_bus_por_personas: { personas: number; tipo_bus: string; buses: number; costo: number }[];
  costo_por_persona: { personas: number; costo_por_persona: number }[];
  tiempo_vs_distancia: { km: number; minutos: number }[];
}
/** Descripción de los valores calculados (no una garantía: la heurística no es monótona en general). */
export type LabTendencia = 'baja' | 'sube' | 'mixta' | 'constante';
export interface LabSalto { desde: number; hasta: number; costo_desde: number; costo_hasta: number; subida: number; }
export interface LabBarrido {
  parametro: ParametroBarrido;
  /** En el orden pedido. */
  filas: { valor: number; costo_total: number; buses: number; personas_sin_servicio: number; rutas: number }[];
  tendencia: LabTendencia;
  /** Pares consecutivos (orden ascendente de valor) donde el costo sube. Vacía si no hay subidas. */
  saltos: LabSalto[];
}
export interface LabAgrupamiento {
  radio_km: number; max_fincas: number;
  /** Listas de cod_nivel2 por cluster (enlace completo). */
  clusters: number[][];
  fincas: { cod_nivel2: number; lat: number; lon: number; cluster: number }[];
  costo_sin_clusters: number; costo_con_clusters: number; ahorro: number;
}
/** Experimental: no se aplica a la base. */
export interface LabFusion {
  paraderos_antes: number; paraderos_despues: number; personas_que_caminan: number;
  caminata_media_m: number; caminata_max_m: number;
  absorbidos: { finca: number; parada_id: number; ancla: number; personas: number; metros: number }[];
  costo_antes: number; costo_despues: number;
}
/** Experimental: no se aplica a la base. */
export interface LabNuevos {
  propuestas: { lat: number; lon: number; personas_nuevas: number; cubierto_pct_acum: number }[];
  cubierto_pct: number; personas: number;
}
export interface LaboratorioRespuesta {
  escenario: { paraderos: LabParadero[]; fincas: LabFinca[] };
  solucion: LabSolucion; curvas: LabCurvas; barrido: LabBarrido | null;
  agrupamiento: LabAgrupamiento; fusion_paraderos: LabFusion; nuevos_paraderos: LabNuevos;
  avisos: string[];
}
