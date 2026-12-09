import { TestBed } from '@angular/core/testing';
import { LaboratorioRespuesta, LabFusion, LabSalto } from '../core/models';
import { boton, configurar, estable } from '../testing';
import {
  Laboratorio, NOTA_FUSION, construirCuerpo, formularioInicial, graficar, parsearBarrido, parsearPersonasPorFinca, textoSaltos,
  textoTendencia, validarCampo, veredictoFusion,
} from './laboratorio';

const respuesta: LaboratorioRespuesta = {
  escenario: {
    paraderos: [
      { parada_id: 1, nombre: 'Paradero 1', lat: 4.8, lon: -74.3, personas: 10 },
      { parada_id: 2, nombre: 'Paradero 2', lat: 4.81, lon: -74.31, personas: 5 },
    ],
    fincas: [{ cod_nivel2: 1, lat: 4.7, lon: -74.2 }],
  },
  solucion: {
    costo_total: 120000, buses: 1, personas_servidas: 15, personas_sin_servicio: 0,
    rutas: [{ ruta: 1, finca: 1, fincas: [1], paraderos: [1, 2], personas: 15, personas_por_finca: '1:15', tipo_bus: 'Bus',
      capacidad: 40, buses: 1, costo_total: 120000, minutos_max: 35.5, km: 12.3 }],
    sin_servicio: [],
  },
  curvas: {
    costo_bus_por_personas: [{ personas: 1, tipo_bus: 'Buseta', buses: 1, costo: 60000 }],
    costo_por_persona: [{ personas: 1, costo_por_persona: 60000 }],
    tiempo_vs_distancia: [{ km: 0, minutos: 0 }, { km: 10, minutos: 24 }],
  },
  barrido: null,
  agrupamiento: {
    radio_km: 3, max_fincas: 4, clusters: [[1]], fincas: [{ cod_nivel2: 1, lat: 4.7, lon: -74.2, cluster: 0 }],
    costo_sin_clusters: 120000, costo_con_clusters: 120000, ahorro: 0,
  },
  fusion_paraderos: {
    paraderos_antes: 2, paraderos_despues: 2, personas_que_caminan: 0, caminata_media_m: 0, caminata_max_m: 0,
    absorbidos: [], costo_antes: 120000, costo_despues: 120000,
  },
  nuevos_paraderos: { propuestas: [], cubierto_pct: 0, personas: 15 },
  avisos: ['Escenario sintético generado con semilla; no representa datos reales'],
};

describe('Laboratorio', () => {
  it('se presenta como sintético y, al abrir, ejecuta con los valores por defecto', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    const req = http.expectOne('/api/laboratorio/ejecutar');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toMatchObject({ semilla: 7, n_fincas: 3, n_paraderos: 12, n_personas: 60, barrido: null, agrupar: false });
    req.flush(respuesta);
    await estable(f);
    const texto = f.nativeElement.textContent as string;
    expect(texto).toContain('Sintético');
    expect(texto).toContain('Antes de leer las cifras');
    expect(texto).toContain('Paradero 1');
    expect(texto).toContain('En esta corrida la fusión no cambió el costo.');
    expect(texto).toContain('La caminata no suma costo');
  });

  it('muestra los avisos del servidor tal cual, incluidos los de costo_minuto_persona', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    const avisosServidor = [
      ...respuesta.avisos,
      'El servidor tiene costo_minuto_persona > 0: el laboratorio lo aplica tal cual',
      'Las cifras de costo (COP) suman solo buses: el costo por minuto-persona influye en la elección de rutas y no aparece en ellas',
    ];
    http.expectOne('/api/laboratorio/ejecutar').flush({ ...respuesta, avisos: avisosServidor });
    await estable(f);
    const texto = f.nativeElement.textContent as string;
    for (const a of avisosServidor) expect(texto).toContain(a);
    expect(texto).not.toContain('no se usa en este laboratorio');
  });

  it('muestra la tendencia y los saltos de un barrido, sin decir que el costo sube en general', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush({
      ...respuesta,
      barrido: {
        parametro: 'tiempo_max_min',
        filas: [
          { valor: 30, costo_total: 100000, buses: 1, personas_sin_servicio: 0, rutas: 1 },
          { valor: 45, costo_total: 120000, buses: 2, personas_sin_servicio: 0, rutas: 1 },
          { valor: 60, costo_total: 110000, buses: 1, personas_sin_servicio: 0, rutas: 1 },
        ],
        tendencia: 'mixta',
        saltos: [{ desde: 30, hasta: 45, costo_desde: 100000, costo_hasta: 120000, subida: 20000 }],
      },
    });
    await estable(f);
    const texto = f.nativeElement.textContent as string;
    expect(texto).toContain('En estos valores el costo sube en algunos pasos y baja en otros.');
    expect(texto).toContain('Hay subas en: 30 → 45');
    expect(texto).toContain('no es monótona en general');
    expect(texto).not.toContain('nunca bajó');
    expect(texto).not.toContain('no sube de forma regular');
  });

  it('muestra el mensaje del servidor y el error del campo cuando responde 422', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(respuesta);
    await estable(f);
    boton(f.nativeElement, 'Ejecutar').click();
    http.expectOne('/api/laboratorio/ejecutar').flush(
      { error: { codigo: 'VALIDACION', mensaje: 'Datos no válidos.', detalle: [{ campo: 'n_personas', mensaje: 'Debe estar entre 1 y 400.' }], request_id: 'r1' } },
      { status: 422, statusText: 'Unprocessable Entity' },
    );
    await estable(f);
    expect(f.nativeElement.textContent).toContain('Datos no válidos.');
    expect(f.nativeElement.textContent).toContain('Debe estar entre 1 y 400.');
  });

  it('no envía si un campo está fuera de rango y marca el campo', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(respuesta);
    await estable(f);
    f.componentInstance.f.velocidad_kmh = 0;
    f.componentInstance.ejecutar();
    http.expectNone('/api/laboratorio/ejecutar');
    expect(f.componentInstance.errorDe('velocidad_kmh')).toContain('mayor que 0');
  });

  it('acepta coma en el barrido y muestra el error del campo si un valor no es número', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(respuesta);
    await estable(f);
    f.componentInstance.f.barridoParametro = 'velocidad_kmh';
    f.componentInstance.f.barridoValores = '30,5; abc';
    f.componentInstance.ejecutar();
    http.expectNone('/api/laboratorio/ejecutar');
    await estable(f);
    const campo = (f.nativeElement as HTMLElement).querySelector('#e-barrido');
    expect(campo?.textContent).toContain('"abc" no es un número.');
    expect(f.componentInstance.errorDe('barrido')).toContain('"abc" no es un número.');

    f.componentInstance.f.barridoValores = '30,5; 45';
    f.componentInstance.ejecutar();
    const req = http.expectOne('/api/laboratorio/ejecutar');
    expect(req.request.body.barrido).toEqual({ parametro: 'velocidad_kmh', valores: [30.5, 45] });
    req.flush(respuesta);
    await estable(f);
    expect(f.componentInstance.errorDe('barrido')).toBe('');
  });
});

describe('funciones del laboratorio', () => {
  it('parsea el texto de personas por finca solo para mostrarlo', () => {
    expect(parsearPersonasPorFinca('1:12 3:4')).toEqual([{ finca: '1', personas: 12 }, { finca: '3', personas: 4 }]);
    expect(parsearPersonasPorFinca('raro')).toBeNull();
  });

  it('describe la tendencia de los valores calculados sin generalizar', () => {
    expect(textoTendencia('baja')).toBe('En estos valores el costo baja al aumentar el valor: ningún paso sube.');
    expect(textoTendencia('sube')).toBe('En estos valores el costo sube al aumentar el valor: ningún paso baja.');
    expect(textoTendencia('mixta')).toContain('sube en algunos pasos y baja en otros');
    expect(textoTendencia('constante')).toContain('no cambia de forma apreciable');
  });

  it('lista los saltos con sus valores y costos; vacío si no hay subidas', () => {
    expect(textoSaltos([])).toBe('');
    const saltos: LabSalto[] = [
      { desde: 30, hasta: 45, costo_desde: 100000, costo_hasta: 120000, subida: 20000 },
      { desde: 45, hasta: 60, costo_desde: 120000, costo_hasta: 130000, subida: 10000 },
    ];
    const texto = textoSaltos(saltos);
    expect(texto.startsWith('Hay subas en: 30 → 45')).toBe(true);
    expect(texto).toContain('45 → 60');
    expect(texto).toContain('sube 20.000 COP');
  });

  it('dice que la fusión no bajó el costo cuando el costo después es mayor, sin atribuir causa', () => {
    const fu = { costo_antes: 100, costo_despues: 150 } as LabFusion;
    const texto = veredictoFusion(fu);
    expect(texto).toContain('En esta corrida la fusión no bajó el costo');
    expect(texto).not.toMatch(/caminata|paradero/i);
  });

  it('el veredicto de fusión habla de esta corrida y dice si bajó, no cambió o subió', () => {
    expect(veredictoFusion({ costo_antes: 100, costo_despues: 80 } as LabFusion)).toBe('En esta corrida la fusión bajó el costo.');
    expect(veredictoFusion({ costo_antes: 100, costo_despues: 100 } as LabFusion)).toBe('En esta corrida la fusión no cambió el costo.');
  });

  it('acepta coma como separador decimal en el barrido y lo convierte a número', () => {
    expect(parsearBarrido('velocidad_kmh', '30,5; 45').barrido).toEqual({ parametro: 'velocidad_kmh', valores: [30.5, 45] });
    expect(parsearBarrido('velocidad_kmh', '30.5 45').barrido).toEqual({ parametro: 'velocidad_kmh', valores: [30.5, 45] });
    expect(construirCuerpo({ ...formularioInicial(), barridoParametro: 'radio_cluster_km', barridoValores: '1,5' }).cuerpo?.barrido)
      .toEqual({ parametro: 'radio_cluster_km', valores: [1.5] });
  });

  it('informa del valor que no es número en el barrido', () => {
    const b = parsearBarrido('velocidad_kmh', '30; abc');
    expect(b.barrido).toBeNull();
    expect(b.error).toBe('"abc" no es un número.');
    expect(parsearBarrido('velocidad_kmh', '30,5,2').error).toBe('"30,5,2" no es un número.');
  });

  it('la nota de fusión dice que la caminata no suma costo y que el costo después varía por la heurística', () => {
    expect(NOTA_FUSION).toContain('La caminata no suma costo');
    expect(NOTA_FUSION).toContain('heurística');
  });

  it('valida rangos del contrato y los valores de barrido', () => {
    expect(validarCampo('semilla', 1000000)).not.toBeNull();
    expect(validarCampo('n_fincas', 2.5)).toContain('entero');
    expect(validarCampo('radio_cluster_km', 0)).toBeNull();
    expect(parsearBarrido('velocidad_kmh', '30; 45').barrido).toEqual({ parametro: 'velocidad_kmh', valores: [30, 45] });
    expect(parsearBarrido('tiempo_max_min', '0').error).not.toBeNull();
    expect(parsearBarrido('', 'x').barrido).toBeNull();
  });

  it('no incluye costo_minuto_persona en el cuerpo', () => {
    const { cuerpo, errores } = construirCuerpo(formularioInicial());
    expect(errores).toEqual({});
    expect(cuerpo).not.toHaveProperty('costo_minuto_persona');
    expect(cuerpo?.semilla).toBe(7);
  });

  it('una gráfica escalonada dibuja escalones y una lista vacía no dibuja nada', () => {
    const g = graficar([{ x: 1, y: 10 }, { x: 2, y: 20 }], { etiquetaX: 'P', etiquetaY: 'C', escalonada: true });
    expect(g?.trazo.split('L').length).toBe(3);
    expect(graficar([], { etiquetaX: 'P', etiquetaY: 'C' })).toBeNull();
  });
});
