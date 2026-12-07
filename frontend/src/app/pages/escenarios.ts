import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiError, ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';
import { CatalogosService } from '../core/catalogos.service';
import { Comparacion, Escenario, Pagina } from '../core/models';
import { NotificacionesService } from '../core/notificaciones.service';

/** Indicadores de la comparación: [clave, título, decimales]. La ocupación va primero: es lo que cambia con el personal. */
export const FILAS_COMPARACION: [string, string, number][] = [
  ['ocupacion_pct', 'Ocupación de los buses (%)', 1], ['buses', 'Buses', 0], ['rutas', 'Rutas', 0],
  ['costo_total', 'Costo total', 0], ['costo_por_persona', 'Costo por persona', 0], ['personas', 'Personas atendidas', 0],
  ['personas_sinteticas', 'Personas sintéticas', 0], ['minutos_prom', 'Minutos promedio', 1], ['minutos_max', 'Minutos máximo', 1],
  ['km_total', 'Km totales', 1], ['cobertura_pct', 'Cobertura (%)', 1], ['personas_sin_servicio', 'Personas sin servicio', 0],
];

@Component({
  selector: 'app-escenarios',
  imports: [FormsModule, RouterLink],
  template: `
    <header class="barra">
      <h1>Escenarios de personal</h1>
      @if (auth.esAdmin()) { <button type="button" class="btn primario" (click)="nuevo()">Nuevo</button> }
    </header>
    <p class="nota">Un escenario multiplica el personal de cada paradero (factor 0,8 = 20 % menos; 1,2 = 20 % más).
      Con factor mayor a 1 se agregan personas sintéticas (demanda hipotética). Ejecútalo en el simulador y compáralo con la corrida sin escenario.</p>

    @if (formulario(); as f) {
      <form class="filtros" (submit)="$event.preventDefault(); guardar()" novalidate>
        <label>Nombre
          <input name="nombre" [(ngModel)]="f.nombre" [attr.aria-invalid]="errores()['nombre'] ? true : null" />
          @if (errores()['nombre']) { <small class="error">{{ errores()['nombre'] }}</small> }
        </label>
        <label>Factor global
          <input type="number" name="factor_global" step="0.05" min="0.05" [(ngModel)]="f.factor_global"
            [attr.aria-invalid]="errores()['factor_global'] ? true : null" />
          @if (errores()['factor_global']) { <small class="error">{{ errores()['factor_global'] }}</small> }
        </label>
        <label>Semilla
          <input type="number" name="semilla" step="1" min="0" [(ngModel)]="f.semilla" />
        </label>
        @for (o of f.porFinca; track $index) {
          <label>Finca
            <select [name]="'finca' + $index" [(ngModel)]="o.finca">
              <option [ngValue]="null">— elige —</option>
              @for (x of catalogos.fincas(); track x.id) { <option [ngValue]="x.id">{{ x.nombre }}</option> }
            </select>
          </label>
          <label>Factor de la finca
            <input type="number" [name]="'factor' + $index" step="0.05" min="0.05" [(ngModel)]="o.factor" />
          </label>
        }
        <button type="button" class="btn" (click)="f.porFinca.push({ finca: null, factor: 1 })">Factor por finca</button>
        <button type="submit" class="btn primario" [disabled]="guardando()">{{ guardando() ? 'Guardando…' : 'Guardar' }}</button>
        <button type="button" class="btn" (click)="formulario.set(null)">Cancelar</button>
      </form>
      @if (error()) { <p class="estado error" role="alert">{{ error() }}</p> }
    }

    @if (items().length === 0) { <p class="estado">No hay escenarios.</p> } @else {
      <div class="tabla-wrap">
        <table>
          <caption class="solo-lector">Escenarios</caption>
          <thead><tr><th scope="col">Nombre</th><th scope="col">Factor global</th><th scope="col">Por finca</th><th scope="col">Semilla</th><th scope="col">Acciones</th></tr></thead>
          <tbody>
            @for (e of items(); track e.id) {
              <tr>
                <td>{{ e.nombre }}</td><td>{{ e.factor_global }}</td><td>{{ porFinca(e) }}</td><td>{{ e.semilla }}</td>
                <td class="acciones"><div>
                  <a class="btn" routerLink="/simulador" [queryParams]="{ escenario: e.id }">Simular</a>
                  <button type="button" class="btn" (click)="comparar(e)">Comparar</button>
                  @if (auth.esAdmin()) {
                    <button type="button" class="btn peligro" [attr.aria-label]="'Borrar escenario ' + e.nombre" (click)="borrar(e)">Borrar</button>
                  }
                </div></td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    }

    @if (comparacion(); as c) {
      <h2>Comparación: {{ comparado()?.nombre }} contra la corrida base</h2>
      @if (!c.escenario || !c.base) {
        <p class="estado">Falta una corrida {{ !c.escenario ? 'con este escenario' : 'sin escenario (la base)' }}: ejecútala en el simulador.</p>
      } @else {
        @for (a of c.avisos; track a) { <p class="estado error" role="alert">{{ a }}</p> }
        <div class="tabla-wrap">
          <table>
            <caption class="solo-lector">Comparación del escenario contra la base</caption>
            <thead><tr><th scope="col">Indicador</th><th scope="col">Base (#{{ c.base.corrida_id }})</th>
              <th scope="col">Escenario (#{{ c.escenario.corrida_id }})</th><th scope="col">Diferencia</th></tr></thead>
            <tbody>
              @for (f of filas; track f[0]) {
                <tr>
                  <th scope="row">{{ f[1] }}</th>
                  <td>{{ valor(c.base.resumen, f[0], f[2]) }}</td>
                  <td>{{ valor(c.escenario.resumen, f[0], f[2]) }}</td>
                  <td>{{ diferencia(c, f[0], f[2]) }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    }
  `,
})
export class Escenarios implements OnInit {
  private api = inject(ApiService);
  private avisos = inject(NotificacionesService);
  auth = inject(AuthService);
  catalogos = inject(CatalogosService);
  filas = FILAS_COMPARACION;
  items = signal<Escenario[]>([]);
  formulario = signal<{ nombre: string; factor_global: number; semilla: number; porFinca: { finca: number | null; factor: number }[] } | null>(null);
  guardando = signal(false);
  error = signal('');
  errores = signal<Record<string, string>>({});
  comparacion = signal<Comparacion | null>(null);
  comparado = signal<Escenario | null>(null);

  ngOnInit() {
    this.catalogos.asegurar('fincas');
    this.cargar();
  }

  cargar() {
    this.api.lista<Escenario>('/escenarios', { por_pagina: 200 }).subscribe({
      next: (p: Pagina<Escenario>) => this.items.set(p.items),
      error: (e: ApiError) => this.error.set(e.message),
    });
  }

  nuevo() {
    this.error.set('');
    this.errores.set({});
    this.formulario.set({ nombre: '', factor_global: 1, semilla: 0, porFinca: [] });
  }

  porFinca(e: Escenario) {
    const partes = Object.entries(e.factor_por_finca).map(([id, f]) => `${this.catalogos.nombre(this.catalogos.fincas(), Number(id))}: ${f}`);
    return partes.length ? partes.join(', ') : '—';
  }

  guardar() {
    const f = this.formulario();
    if (!f || this.guardando()) return;
    const porFinca = Object.fromEntries(f.porFinca.filter((o) => o.finca != null).map((o) => [String(o.finca), o.factor]));
    this.guardando.set(true);
    this.error.set('');
    this.errores.set({});
    this.api.post<Escenario>('/escenarios', { nombre: f.nombre, factor_global: f.factor_global, semilla: f.semilla, factor_por_finca: porFinca }).subscribe({
      next: () => { this.guardando.set(false); this.formulario.set(null); this.avisos.ok('Escenario creado.'); this.cargar(); },
      error: (e: ApiError) => {
        this.guardando.set(false);
        this.errores.set(e.porCampo());
        this.error.set(e.message);
      },
    });
  }

  borrar(e: Escenario) {
    if (!confirm(`¿Borrar el escenario "${e.nombre}"? Las corridas ya hechas conservan su copia.`)) return;
    this.api.delete(`/escenarios/${e.id}`).subscribe({
      next: () => { this.avisos.ok('Escenario borrado.'); this.cargar(); },
      error: (er: ApiError) => this.error.set(er.message),
    });
  }

  comparar(e: Escenario) {
    this.comparado.set(e);
    this.api.get<Comparacion>(`/escenarios/${e.id}/comparar`).subscribe({
      next: (c) => this.comparacion.set(c),
      error: (er: ApiError) => this.error.set(er.message),
    });
  }

  private fmt(v: number | null | undefined, dec: number) {
    return v == null ? '—' : v.toLocaleString('es-CO', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }
  valor(resumen: object, clave: string, dec: number) {
    return this.fmt((resumen as Record<string, number | null | undefined>)[clave], dec);
  }
  diferencia(c: Comparacion, clave: string, dec: number) {
    const d = c.diferencias?.[clave];
    return d == null ? '—' : (d > 0 ? '+' : '') + this.fmt(d, dec);
  }
}
