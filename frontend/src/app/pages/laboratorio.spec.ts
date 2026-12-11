import { TestBed } from '@angular/core/testing';
import * as L from 'leaflet';
import { LaboratorioRespuesta, LabFusion, LabSalto } from '../core/models';
import { boton, configurar, escribir, estable } from '../testing';
import {
  Laboratorio, NOTA_FUSION, RutaMapa, construirCuerpo, construirMapa, costoMinutosMostrado, estiloParadero,
  flechasDeRuta, formularioInicial, fmt, graficar, parsearBarrido, parsearPersonasPorFinca, puntoMedio, textoSaltos, textoTendencia,
  tramosDe, trazosDeRuta, validarCampo, veredictoFusion,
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
    costo_total: 120000, costo_minutos_total: 0, costo_total_con_minutos: 120000,
    buses: 1, personas_servidas: 15, personas_sin_servicio: 0,
    rutas: [{ ruta: 1, finca: 1, fincas: [1], paraderos: [1, 2], personas: 15, personas_por_finca: '1:15', tipo_bus: 'Bus',
      capacidad: 40, buses: 1, costo_total: 120000, minutos_max: 35.5, minutos_persona: 40, costo_minutos: 0, km: 12.3 }],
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

  it('dibuja el mapa de Leaflet con role img y aria-label, y no acumula mapas al cambiar de resultado', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(respuesta);
    await estable(f);
    const lienzo = (f.nativeElement as HTMLElement).querySelector<HTMLElement>('.mapa-lab');
    expect(lienzo?.getAttribute('role')).toBe('img');
    expect(lienzo?.getAttribute('aria-label')).toContain('Mapa del escenario sintético');
    expect((f.nativeElement as HTMLElement).querySelectorAll('.leaflet-container').length).toBe(1);

    boton(f.nativeElement, 'Ejecutar').click();
    http.expectOne('/api/laboratorio/ejecutar').flush({ ...respuesta, avisos: ['otro escenario'] });
    await estable(f);
    expect((f.nativeElement as HTMLElement).querySelectorAll('.leaflet-container').length).toBe(1);
    expect((f.nativeElement as HTMLElement).textContent).toContain('líneas rectas');
  });

  it('quita el mapa de Leaflet al destruir el componente', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(respuesta);
    await estable(f);
    const quitar = vi.spyOn(L.Map.prototype, 'remove');
    f.destroy();
    expect(quitar).toHaveBeenCalled();
    quitar.mockRestore();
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

  it('por defecto dibuja solo la ruta elegida con paraderos numerados; "Todas" quita la numeración', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    const ruta = respuesta.solucion.rutas[0];
    const dosRutas: LaboratorioRespuesta = {
      ...respuesta,
      escenario: {
        paraderos: [
          { parada_id: 1, nombre: 'Paradero 1', lat: 4.8, lon: -74.3, personas: 10 },
          { parada_id: 2, nombre: 'Paradero 2', lat: 4.81, lon: -74.31, personas: 5 },
          { parada_id: 3, nombre: 'Paradero 3', lat: 4.82, lon: -74.32, personas: 7 },
        ],
        fincas: [{ cod_nivel2: 1, lat: 4.7, lon: -74.2 }],
      },
      solucion: {
        ...respuesta.solucion,
        rutas: [{ ...ruta, ruta: 1, paraderos: [2, 1], fincas: [1] }, { ...ruta, ruta: 2, paraderos: [3], fincas: [1] }],
      },
    };
    http.expectOne('/api/laboratorio/ejecutar').flush(dosRutas);
    await estable(f);
    const el = f.nativeElement as HTMLElement;
    const numeros = () => [...el.querySelectorAll('.marca-parada')].map((e) => e.textContent?.trim());
    expect(numeros()).toEqual(['1', '2']);
    expect(el.querySelector<HTMLSelectElement>('select[name="rutaMapa"]')?.value).toBe('1');

    escribir(el.querySelector<HTMLSelectElement>('select[name="rutaMapa"]')!, '2');
    await estable(f);
    expect(numeros()).toEqual(['1']);

    escribir(el.querySelector<HTMLSelectElement>('select[name="rutaMapa"]')!, 'todas');
    await estable(f);
    expect(numeros()).toEqual([]);
    http.expectNone('/api/laboratorio/ejecutar');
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

  it('envía el costo por minuto-persona que escribe la persona en el cuerpo del POST', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    const primera = http.expectOne('/api/laboratorio/ejecutar');
    expect(primera.request.body.costo_minuto_persona).toBe(0);
    primera.flush(respuesta);
    await estable(f);
    const campo = (f.nativeElement as HTMLElement).querySelector<HTMLInputElement>('input[name="costo_minuto_persona"]');
    expect(campo).not.toBeNull();
    escribir(campo!, '250');
    await new Promise((r) => setTimeout(r, 600));  // el formulario espera 500 ms antes de volver a ejecutar
    const req = http.expectOne('/api/laboratorio/ejecutar');
    expect(req.request.body.costo_minuto_persona).toBe(250);
    req.flush(respuesta);
    await estable(f);
  });

  it('no envía un costo por minuto-persona fuera de 0 … 10 000 y marca el campo', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(respuesta);
    await estable(f);
    f.componentInstance.f.costo_minuto_persona = 10001;
    f.componentInstance.ejecutar();
    http.expectNone('/api/laboratorio/ejecutar');
    await estable(f);
    expect((f.nativeElement as HTMLElement).querySelector('#e-costo_minuto_persona')?.textContent).toContain('entre 0 y 10000');
  });

  /** Respuesta con costos: buses, minutos-persona y total con minutos, como los devuelve el servidor. */
  function conCostos(costoMinuto: number): LaboratorioRespuesta {
    const minutos = costoMinuto > 0 ? 40 * costoMinuto : 0;
    return {
      ...respuesta,
      solucion: {
        ...respuesta.solucion,
        costo_total: 120000, costo_minutos_total: minutos, costo_total_con_minutos: 120000 + minutos,
        rutas: [{ ...respuesta.solucion.rutas[0], minutos_persona: 40, costo_minutos: minutos }],
      },
    };
  }

  const valorKpi = (el: HTMLElement, etiqueta: string) =>
    [...el.querySelectorAll('dl.kpis div')].find((d) => d.querySelector('dt')?.textContent?.trim() === etiqueta)
      ?.querySelector('dd')?.textContent?.trim();

  it('muestra costo de buses, de minutos-persona y total con minutos, con la nota de que las rutas cambian', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(conCostos(0));
    await estable(f);
    f.componentInstance.f.costo_minuto_persona = 1500;
    f.componentInstance.ejecutar();
    http.expectOne('/api/laboratorio/ejecutar').flush(conCostos(1500));
    await estable(f);
    const el = f.nativeElement as HTMLElement;
    expect(valorKpi(el, 'Costo de buses (COP)')).toBe('120.000');
    expect(valorKpi(el, 'Costo de minutos-persona (COP)')).toBe('60.000');
    expect(valorKpi(el, 'Costo total con minutos (COP)')).toBe('180.000');
    expect(el.textContent).toContain('El costo por minuto-persona influye en qué rutas se eligen');
    expect(el.textContent).toContain('Minutos-persona');
    expect(el.textContent).toContain('Costo minutos (COP)');
  });

  it('con costo por minuto 0 muestra el costo de minutos-persona como 0 y no añade avisos', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(conCostos(0));
    await estable(f);
    const el = f.nativeElement as HTMLElement;
    expect(valorKpi(el, 'Costo de minutos-persona (COP)')).toBe('0');
    expect(valorKpi(el, 'Costo total con minutos (COP)')).toBe('120.000');
    expect(el.textContent).not.toContain('no se usa');
  });

  it('la tabla de rutas muestra los minutos-persona y el costo de minutos de cada ruta', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Laboratorio);
    f.componentInstance.f.costo_minuto_persona = 1500;  // la primera ejecución ya usa este costo
    f.detectChanges();
    http.expectOne('/api/laboratorio/ejecutar').flush(conCostos(1500));
    await estable(f);
    const tabla = (f.nativeElement as HTMLElement).querySelector('table caption.solo-lector')?.closest('table');
    const encabezados = [...(tabla?.querySelectorAll('thead th') ?? [])].map((th) => th.textContent?.trim());
    expect(encabezados).toEqual(expect.arrayContaining(['Minutos-persona', 'Costo minutos (COP)']));
    const celdas = [...(tabla?.querySelector('tbody tr')?.querySelectorAll('td') ?? [])].map((td) => td.textContent?.trim());
    expect(celdas).toEqual(expect.arrayContaining(['40,0', '60.000']));
  });

  it('dibuja una flecha por tramo visible de la ruta elegida y las rehace al cambiar de zoom', async () => {
    // En pruebas el contenedor mide 0; se fija un tamaño para que Leaflet encuadre como en pantalla.
    const tamano = vi.spyOn(L.Map.prototype, 'getSize').mockReturnValue(new L.Point(800, 600));
    try {
      const http = configurar();
      const f = TestBed.createComponent(Laboratorio);
      f.detectChanges();
      http.expectOne('/api/laboratorio/ejecutar').flush(respuesta);
      await estable(f);
      const el = f.nativeElement as HTMLElement;
      const flechas = () => el.querySelectorAll('.leaflet-flechas-pane svg').length;
      // Tramo paradero 1 → 2 (~40 px a zoom 12) y tramo 2 → finca (~450 px): dos flechas.
      expect(flechas()).toBe(2);
      const mapa = (f.componentInstance as unknown as { leaflet: L.Map }).leaflet;
      mapa.setZoom(7, { animate: false });  // el primer tramo queda en ~1 px: sin flecha
      expect(flechas()).toBe(1);
      mapa.setZoom(6, { animate: false });  // el último, ~7 px: tampoco
      expect(flechas()).toBe(0);
      mapa.setZoom(12, { animate: false });
      expect(flechas()).toBe(2);
    } finally {
      tamano.mockRestore();
    }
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

  it('el cuerpo lleva costo_minuto_persona: 0 por defecto y el valor del formulario si cambia', () => {
    const { cuerpo, errores } = construirCuerpo(formularioInicial());
    expect(errores).toEqual({});
    expect(cuerpo?.costo_minuto_persona).toBe(0);
    expect(cuerpo?.semilla).toBe(7);
    const conCosto = construirCuerpo({ ...formularioInicial(), costo_minuto_persona: 250.5 });
    expect(conCosto.cuerpo?.costo_minuto_persona).toBe(250.5);
  });

  it('valida costo_minuto_persona entre 0 y 10 000 (COP por minuto-persona)', () => {
    expect(validarCampo('costo_minuto_persona', 0)).toBeNull();
    expect(validarCampo('costo_minuto_persona', 10000)).toBeNull();
    expect(validarCampo('costo_minuto_persona', -1)).toBe('Debe estar entre 0 y 10000.');
    expect(validarCampo('costo_minuto_persona', 10001)).toBe('Debe estar entre 0 y 10000.');
    expect(validarCampo('costo_minuto_persona', null)).toBe('Escribe un número.');
    const { cuerpo, errores } = construirCuerpo({ ...formularioInicial(), costo_minuto_persona: 10001 });
    expect(cuerpo).toBeNull();
    expect(errores['costo_minuto_persona']).toBe('Debe estar entre 0 y 10000.');
  });

  it('costoMinutosMostrado da 0 cuando el costo por minuto usado fue 0 y el valor del servidor si no', () => {
    expect(costoMinutosMostrado(0, 0)).toBe(0);
    expect(costoMinutosMostrado(60000, 0)).toBe(0);
    expect(costoMinutosMostrado(60000, 1500)).toBe(60000);
  });

  it('formatea los costos en COP con separador de miles', () => {
    expect(fmt(1234567)).toBe('1.234.567');
    expect(fmt(0)).toBe('0');
    expect(fmt(180000)).toBe('180.000');
  });

  it('flechasDeRuta pone una flecha por tramo de al menos 12 px, girada hacia el siguiente punto', () => {
    // Proyección plana: x = lon × 1000, y = -lat × 1000 (píxeles). Tramos: A→B (100 px al este), B→C (50 px al sur),
    // C→finca (111,8 px hacia el noreste) y la finca como último punto.
    const proy = (ll: [number, number]) => ({ x: ll[1] * 1000, y: -ll[0] * 1000 });
    const ru: RutaMapa = {
      ruta: 1, color: '#00afaa', coords: [], texto: '', fincas: [[0, 0.2]],
      paradas: [
        { n: 1, id: 1, nombre: 'A', lat: 0, lon: 0 },
        { n: 2, id: 2, nombre: 'B', lat: 0, lon: 0.1 },
        { n: 3, id: 3, nombre: 'C', lat: -0.05, lon: 0.1 },
      ],
    };
    const flechas = flechasDeRuta(ru, proy);
    expect(flechas.length).toBe(3);
    expect(flechas[0].color).toBe('#00afaa');
    expect(flechas[0].grados).toBeCloseTo(0, 6);
    expect(flechas[1].grados).toBeCloseTo(90, 6);
    expect(flechas[2].color).toBe('#E64393');
    expect(flechas[2].grados).toBeCloseTo((Math.atan2(-50, 100) * 180) / Math.PI, 6);
    expect(flechas[0].punto[0]).toBeCloseTo(0, 10);
    expect(flechas[0].punto[1]).toBeCloseTo(0.05, 10);
  });

  it('flechasDeRuta no dibuja flecha en un tramo de menos de 12 px en pantalla', () => {
    const proy = (ll: [number, number]) => ({ x: ll[1] * 1000, y: -ll[0] * 1000 });
    const corta: RutaMapa = {
      ruta: 1, color: '#00afaa', coords: [], texto: '', fincas: [],
      paradas: [{ n: 1, id: 1, nombre: 'A', lat: 0, lon: 0 }, { n: 2, id: 2, nombre: 'B', lat: 0, lon: 0.005 }],
    };
    expect(flechasDeRuta(corta, proy)).toEqual([]);
    expect(flechasDeRuta({ ...corta, paradas: [] }, proy)).toEqual([]);
  });

  it('construye el mapa con coordenadas de la API: rutas en orden de paraderos y luego finca, y estados de cada paradero', () => {
    const r: LaboratorioRespuesta = {
      ...respuesta,
      escenario: {
        paraderos: [
          { parada_id: 1, nombre: 'A', lat: 4.80, lon: -74.30, personas: 10 },
          { parada_id: 2, nombre: 'B', lat: 4.81, lon: -74.31, personas: 5 },
          { parada_id: 3, nombre: 'C', lat: 4.82, lon: -74.32, personas: 20 },
          { parada_id: 4, nombre: 'D', lat: 4.83, lon: -74.33, personas: 1 },
        ],
        fincas: [{ cod_nivel2: 1, lat: 4.70, lon: -74.20 }],
      },
      solucion: { ...respuesta.solucion, sin_servicio: [{ finca: 1, parada_id: 4, personas: 1 }],
        rutas: [{ ...respuesta.solucion.rutas[0], paraderos: [2, 1] }] },
      fusion_paraderos: { ...respuesta.fusion_paraderos, absorbidos: [{ finca: 1, parada_id: 3, ancla: 1, personas: 20, metros: 80 }] },
      nuevos_paraderos: { cubierto_pct: 50, personas: 15, propuestas: [{ lat: 4.75, lon: -74.25, personas_nuevas: 3, cubierto_pct_acum: 50 }] },
    };
    const m = construirMapa(r);
    expect(m?.rutas[0].coords).toEqual([[4.81, -74.31], [4.80, -74.30], [4.70, -74.20]]);
    expect(m?.rutas[0].texto).toContain('Ruta 1: finca 1, 2 paraderos');
    const estados = Object.fromEntries(m?.paraderos.map((p) => [p.id, p.estado]) ?? []);
    expect(estados).toEqual({ 1: 'ruta', 2: 'ruta', 3: 'absorbido', 4: 'sin-servicio' });
    expect(m?.paraderos.find((p) => p.id === 3)?.texto).toContain('absorbido en la fusión (experimental)');
    expect(m?.propuestas[0].texto).toBe('Propuesta 1 (experimental): 3 personas nuevas');
    expect(m?.puntos.length).toBe(4 + 1 + 1);
    expect(m?.paraderos.find((p) => p.id === 3)!.r).toBeGreaterThan(m?.paraderos.find((p) => p.id === 4)!.r ?? 0);
  });

  it('la ruta trae sus paraderos numerados en orden de recogida; el tramo final va del último paradero a la finca', () => {
    const r: LaboratorioRespuesta = {
      ...respuesta,
      escenario: {
        paraderos: [
          { parada_id: 1, nombre: 'Paradero 9', lat: 4.80, lon: -74.30, personas: 10 },
          { parada_id: 2, nombre: 'Paradero 4', lat: 4.81, lon: -74.31, personas: 5 },
        ],
        fincas: [{ cod_nivel2: 1, lat: 4.70, lon: -74.20 }],
      },
      solucion: { ...respuesta.solucion, rutas: [{ ...respuesta.solucion.rutas[0], paraderos: [2, 1] }] },
    };
    const ru = construirMapa(r)!.rutas[0];
    expect(ru.paradas.map((p) => [p.n, p.nombre])).toEqual([[1, 'Paradero 4'], [2, 'Paradero 9']]);
    const { recogida, final } = trazosDeRuta(ru);
    expect(recogida).toEqual([[4.81, -74.31], [4.80, -74.30]]);
    expect(final).toEqual([[4.80, -74.30], [4.70, -74.20]]);
    expect(tramosDe(recogida)).toEqual([[[4.81, -74.31], [4.80, -74.30]]]);
    const medio = puntoMedio([4.80, -74.30], [4.70, -74.20]);
    expect(medio[0]).toBeCloseTo(4.75, 10);
    expect(medio[1]).toBeCloseTo(-74.25, 10);
  });

  it('sin paraderos, fincas ni propuestas no hay mapa', () => {
    const vacio: LaboratorioRespuesta = { ...respuesta, escenario: { paraderos: [], fincas: [] } };
    expect(construirMapa(vacio)).toBeNull();
  });

  it('el estilo de un paradero absorbido es punteado y translúcido; el de sin servicio tiene borde de error', () => {
    expect(estiloParadero('absorbido', '#00afaa')).toMatchObject({ dashArray: '4 3', fillOpacity: 0.25 });
    expect(estiloParadero('sin-servicio', '#00afaa')).toMatchObject({ color: '#b3261e', weight: 3 });
    expect(estiloParadero('ruta', '#00afaa')).toMatchObject({ fillColor: '#00afaa', fillOpacity: 0.95 });
  });

  it('una gráfica escalonada dibuja escalones y una lista vacía no dibuja nada', () => {
    const g = graficar([{ x: 1, y: 10 }, { x: 2, y: 20 }], { etiquetaX: 'P', etiquetaY: 'C', escalonada: true });
    expect(g?.trazo.split('L').length).toBe(3);
    expect(graficar([], { etiquetaX: 'P', etiquetaY: 'C' })).toBeNull();
  });
});
