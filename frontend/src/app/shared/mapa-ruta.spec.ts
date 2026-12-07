import { RutaSimulada } from '../core/models';
import { CAPAS, geometria } from './mapa-ruta';

const ruta = (paraderos: RutaSimulada['paraderos']): RutaSimulada => ({
  ruta_simulada: 1, finca_id: 1, paraderos, personas: 1, km: 1, minutos_max: 1, tipo_bus: 'BUS', capacidad: 40, buses: 1, costo_total: 1,
});

describe('geometria', () => {
  it('numera según el orden de visita y deja fuera los paraderos sin coordenadas sin renumerar', () => {
    const g = geometria(ruta([
      { id: 1, nombre: 'A', lat: 4.8, lon: -74.2 },
      { id: 2, nombre: null, lat: null, lon: null },
      { id: 3, nombre: null, lat: 4.9, lon: -74.1 },
    ]), { nombre: 'F', lat: 4.7, lon: -74.3 });
    expect(g.paradas.map((p) => [p.n, p.nombre])).toEqual([[1, 'A'], [3, 'Paradero #3']]);
    expect(g.sinCoordenadas).toBe(1);
    expect(g.finca?.nombre).toBe('F');
  });
  it('sin finca o con finca sin coordenadas no hay punto de finca', () => {
    const r = ruta([{ id: 1, nombre: 'A', lat: 4.8, lon: -74.2 }]);
    expect(geometria(r, null).finca).toBeNull();
    expect(geometria(r, { nombre: 'F', lat: NaN, lon: 0 }).finca).toBeNull();
  });
});

describe('geometria con varias fincas', () => {
  it('conserva todas las fincas en el orden de descarga y descarta las sin coordenadas', () => {
    const r = ruta([{ id: 1, nombre: 'A', lat: 4.8, lon: -74.2 }]);
    const g = geometria(r, [{ nombre: 'F1', lat: 4.7, lon: -74.3 }, { nombre: 'X', lat: NaN, lon: 0 }, { nombre: 'F2', lat: 4.71, lon: -74.31 }]);
    expect(g.fincas.map((f) => f.nombre)).toEqual(['F1', 'F2']);
    expect(g.finca?.nombre).toBe('F1');
  });
});

describe('geometria por calles', () => {
  it('usa el recorrido de la corrida si viene completo y lo ignora si trae valores inválidos', () => {
    const base = ruta([{ id: 1, nombre: 'A', lat: 4.8, lon: -74.2 }]);
    const calles: [number, number][] = [[4.8, -74.2], [4.81, -74.19], [4.82, -74.18]];
    expect(geometria({ ...base, geometria: calles }, null).calles).toEqual(calles);
    expect(geometria({ ...base, geometria: null }, null).calles).toBeNull();
    expect(geometria({ ...base, geometria: [] }, null).calles).toBeNull();
    expect(geometria({ ...base, geometria: [[NaN, 0]] }, null).calles).toBeNull();
    expect(geometria(base, null).calles).toBeNull();
  });
});

describe('CAPAS', () => {
  it('son servidores gratuitos por https, con atribución y sin llaves en la URL', () => {
    expect(CAPAS.length).toBeGreaterThanOrEqual(3);
    for (const c of CAPAS) {
      expect(c.url.startsWith('https://')).toBe(true);
      expect(c.url).not.toMatch(/key|token/i);
      expect(c.opciones.attribution).toBeTruthy();
    }
  });
});
