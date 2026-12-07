import { Component, ElementRef, OnDestroy, computed, effect, inject, input, signal, viewChild } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import * as L from 'leaflet';
import { catchError, map, of } from 'rxjs';
import { ApiService } from '../core/api.service';
import { Finca, Pagina, RutaSimulada } from '../core/models';

/**
 * Fondos gratuitos y sin llave. Los servidores deben estar en `mapa_tiles_hosts` (app/core/config.py):
 * el CSP solo deja cargar imágenes de ahí. Respetar la atribución es la condición de uso.
 */
export const CAPAS: { nombre: string; url: string; opciones: L.TileLayerOptions }[] = [
  { nombre: 'Terreno (curvas de nivel)', url: 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',
    opciones: { maxZoom: 17, subdomains: 'abc', attribution: 'Mapa: © <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA), datos © colaboradores de <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' } },
  { nombre: 'Satélite', url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    opciones: { maxZoom: 18, attribution: 'Imágenes © Esri, Maxar, Earthstar Geographics y la comunidad de usuarios de GIS' } },
  { nombre: 'Calles', url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    opciones: { maxZoom: 19, subdomains: 'abc', attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' } },
];

export interface Geometria {
  paradas: { n: number; nombre: string; lat: number; lon: number }[];
  /** Primera finca de descarga (null si no se conoce). */
  finca: { nombre: string; lat: number; lon: number } | null;
  /** En el regreso el bus sale de la finca y deja a la gente en los paraderos. */
  regreso: boolean;
  /** Todas las fincas donde baja gente, en orden de descarga. */
  fincas: { nombre: string; lat: number; lon: number }[];
  /** Paraderos de la ruta sin coordenadas (corridas viejas cuyo paradero ya no existe). */
  sinCoordenadas: number;
  /** Recorrido por calles, si la corrida lo trae; si no, se une con líneas rectas. */
  calles: [number, number][] | null;
}

const esNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

/** Puntos dibujables de una ruta: la numeración respeta el orden de visita aunque falten coordenadas. */
export function geometria(r: RutaSimulada, fincaOLista: Pick<Finca, 'nombre' | 'lat' | 'lon'> | null | Pick<Finca, 'nombre' | 'lat' | 'lon'>[]): Geometria {
  const lista = Array.isArray(fincaOLista) ? fincaOLista : fincaOLista ? [fincaOLista] : [];
  const fincas = lista.filter((f) => esNum(f.lat) && esNum(f.lon));
  const paradas = r.paraderos
    .map((p, i) => ({ n: i + 1, nombre: p.nombre ?? `Paradero #${p.id}`, lat: p.lat, lon: p.lon }))
    .filter((p): p is { n: number; nombre: string; lat: number; lon: number } => esNum(p.lat) && esNum(p.lon));
  const calles = r.geometria?.length && r.geometria.every((p) => esNum(p[0]) && esNum(p[1])) ? r.geometria : null;
  return { paradas, finca: fincas[0] ?? null, fincas, regreso: r.sentido === 'regreso', sinCoordenadas: r.paraderos.length - paradas.length, calles };
}

const esc = (t: string) => t.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

@Component({
  selector: 'app-mapa-ruta',
  template: `
    @if (!rutas().length) {
      <p>Sin rutas para dibujar.</p>
    } @else {
      <p>
        <label>Ruta
          <select (change)="elegir($event)">
            @for (r of rutas(); track r.ruta_simulada) {
              <option [value]="r.ruta_simulada" [selected]="r.ruta_simulada === actual()?.ruta_simulada">
                Ruta {{ r.ruta_simulada }} · {{ r.finca_nombre ?? '#' + r.finca_id }} · {{ r.paraderos.length }} paraderos
              </option>
            }
          </select>
        </label>
      </p>
      @if (geo(); as g) {
        @if (!g.paradas.length && !g.fincas.length) { <p class="nota">Esta ruta no tiene coordenadas para dibujar.</p> }
        @else {
          <p class="nota">@if (g.regreso) { Regreso: el bus sale de la finca y deja a la gente en este orden, números 1 a {{ g.paradas.length }}. } @else { Orden de recogida: números 1 a {{ g.paradas.length }}. } @if (g.calles) { Línea: recorrido por calles (mapa de OpenStreetMap, sin tráfico) hasta la finca (cuadro rosa). }
            @else { Línea continua: recorrido entre paraderos; punteada: último tramo a la finca (cuadro rosa). Líneas rectas, no son las calles; esta corrida se calculó en línea recta. }
            Cambia el fondo (terreno, satélite, calles) con el control de la esquina del mapa.
            @if (g.sinCoordenadas) { <br />{{ g.sinCoordenadas }} paradero(s) sin coordenadas no se dibujan. }
          </p>
        }
      }
    }
    <div #lienzo class="mapa-ruta" role="img" [attr.aria-label]="'Mapa de la ruta ' + actual()?.ruta_simulada" [hidden]="!rutas().length"></div>
  `,
})
export class MapaRuta implements OnDestroy {
  rutas = input.required<RutaSimulada[]>();
  private api = inject(ApiService);
  private lienzo = viewChild<ElementRef<HTMLDivElement>>('lienzo');
  private fincas = toSignal(
    this.api.get<Pagina<Finca>>('/fincas', { por_pagina: 200 }).pipe(map((p) => p.items), catchError(() => of([] as Finca[]))),
    { initialValue: [] as Finca[] },
  );
  private elegida = signal<number | null>(null);
  actual = computed(() => this.rutas().find((r) => r.ruta_simulada === (this.elegida() ?? this.rutas()[0]?.ruta_simulada)) ?? this.rutas()[0]);
  geo = computed(() => {
    const r = this.actual();
    if (!r) return null;
    const ids = r.fincas?.length ? r.fincas.map((f) => f.id) : [r.finca_id];
    return geometria(r, ids.map((id) => this.fincas().find((f) => f.id === id)).filter((f): f is Finca => !!f));
  });

  private mapa: L.Map | null = null;
  private dibujo: L.LayerGroup | null = null;

  constructor() {
    effect(() => {
      const g = this.geo(), el = this.lienzo()?.nativeElement;
      if (!g || !el || !this.rutas().length) return;
      this.pintar(el, g);
    });
  }

  elegir(e: Event) {
    this.elegida.set(Number((e.target as HTMLSelectElement).value));
  }

  private crearMapa(el: HTMLElement): L.Map {
    const capas = CAPAS.map((c) => L.tileLayer(c.url, c.opciones));
    const m = L.map(el, { layers: [capas[0]], zoomControl: true });
    L.control.layers(Object.fromEntries(CAPAS.map((c, i) => [c.nombre, capas[i]])), {}, { collapsed: true }).addTo(m);
    L.control.scale({ imperial: false }).addTo(m);
    return m;
  }

  private pintar(el: HTMLElement, g: Geometria) {
    this.mapa ??= this.crearMapa(el);
    this.dibujo?.remove();
    const grupo = (this.dibujo = L.layerGroup().addTo(this.mapa));
    const puntos: L.LatLngTuple[] = g.paradas.map((p) => [p.lat, p.lon]);
    if (g.calles) L.polyline(g.calles, { color: '#047E77', weight: 5, opacity: 0.9 }).addTo(grupo);
    else if (puntos.length > 1) L.polyline(puntos, { color: '#047E77', weight: 4 }).addTo(grupo);
    for (const p of g.paradas) {
      L.marker([p.lat, p.lon], {
        icon: L.divIcon({ className: '', html: `<span class="marca-parada">${p.n}</span>`, iconSize: [28, 28], iconAnchor: [14, 14] }),
        title: `${p.n}. ${p.nombre}`, alt: `Paradero ${p.n}`,
      }).bindTooltip(`${p.n}. ${esc(p.nombre)}`, { direction: 'top', offset: [0, -12] }).addTo(grupo);
    }
    const ultimaParada: L.LatLngTuple | null = g.paradas.length ? [g.paradas[g.paradas.length - 1].lat, g.paradas[g.paradas.length - 1].lon] : null;
    let anterior: L.LatLngTuple | null = g.regreso ? null : ultimaParada;
    for (const finca of g.fincas) {
      const f: L.LatLngTuple = [finca.lat, finca.lon];
      puntos.push(f);
      if (anterior && !g.calles) L.polyline([anterior, f], { color: '#E64393', weight: 3, dashArray: '10 8' }).addTo(grupo);
      anterior = f;
      L.marker(f, { icon: L.divIcon({ className: '', html: '<span class="marca-finca"></span>', iconSize: [26, 26], iconAnchor: [13, 13] }),
        title: `Finca ${finca.nombre}`, alt: `Finca ${finca.nombre}` })
        .bindTooltip(`Finca ${esc(finca.nombre)}`, { permanent: true, direction: 'bottom', offset: [0, 12] }).addTo(grupo);
    }
    if (g.regreso && anterior && g.paradas.length && !g.calles) {  // del último punto de la finca al primer paradero
      L.polyline([anterior, [g.paradas[0].lat, g.paradas[0].lon]], { color: '#E64393', weight: 3, dashArray: '10 8' }).addTo(grupo);
    }
    if (g.calles) puntos.push(...g.calles);
    if (puntos.length) this.mapa.fitBounds(L.latLngBounds(puntos), { padding: [40, 40], maxZoom: 16 });
    this.mapa.invalidateSize();  // el contenedor pudo estar oculto al crearse
  }

  ngOnDestroy() {
    this.mapa?.remove();
    this.mapa = null;
  }
}
