import { TestBed } from '@angular/core/testing';
import { Escenario } from '../core/models';
import { boton, configurar, estable, pagina } from '../testing';
import { Escenarios } from './escenarios';

const esc: Escenario = { id: 4, nombre: 'Alto', factor_global: 1.2, factor_por_finca: {}, semilla: 0, creado: '2026-12-07T10:00:00Z' };
const ref = (id: number, ocupacion: number, buses: number) => ({
  corrida_id: id, creada: '2026-12-07T10:00:00Z', parametros: { velocidad_kmh: 25, tiempo_max_min: 60 },
  resumen: { rutas: buses, buses, personas: 100, costo_total: buses * 1000, costo_red_actual: null, diferencia_pct: null,
    personas_sin_servicio: 0, ocupacion_pct: ocupacion },
});

describe('Escenarios', () => {
  it('lista los escenarios y compara contra la base destacando la ocupación', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Escenarios);
    f.detectChanges();
    http.match((r) => r.url === '/api/fincas').forEach((r) => r.flush(pagina([])));
    http.expectOne((r) => r.url === '/api/escenarios').flush(pagina([esc]));
    await estable(f);
    expect(f.nativeElement.textContent).toContain('Alto');
    boton(f.nativeElement, 'Comparar').click();
    http.expectOne('/api/escenarios/4/comparar').flush({
      escenario: ref(9, 91.5, 12), base: ref(8, 80, 10), avisos: [],
      diferencias: { ocupacion_pct: 11.5, buses: 2, rutas: 2, costo_total: 2000 },
    });
    await estable(f);
    const filas = [...f.nativeElement.querySelectorAll('tbody tr')].map((tr) => (tr as HTMLElement).textContent ?? '');
    expect(filas.some((t) => t.includes('Ocupación') && t.includes('+11,5'))).toBe(true);
    expect(filas.some((t) => t.includes('Buses') && t.includes('+2'))).toBe(true);
  });

  it('sin corrida base pide ejecutarla en vez de mostrar una tabla vacía', async () => {
    const http = configurar();
    const f = TestBed.createComponent(Escenarios);
    f.detectChanges();
    http.match((r) => r.url === '/api/fincas').forEach((r) => r.flush(pagina([])));
    http.expectOne((r) => r.url === '/api/escenarios').flush(pagina([esc]));
    await estable(f);
    boton(f.nativeElement, 'Comparar').click();
    http.expectOne('/api/escenarios/4/comparar').flush({ escenario: null, base: null, diferencias: null, avisos: [] });
    await estable(f);
    expect(f.nativeElement.textContent).toContain('Falta una corrida');
  });
});
