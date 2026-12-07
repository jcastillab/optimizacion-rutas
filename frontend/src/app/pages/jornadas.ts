import { Component, inject } from '@angular/core';
import { AuthService } from '../core/auth.service';
import { Campo, Columna, CrudTable } from '../shared/crud-table';

@Component({
  selector: 'app-jornadas',
  imports: [CrudTable],
  template: `<app-crud-table titulo="Jornadas" ruta="/jornadas" singular="jornada" [columnas]="columnas" [campos]="campos"
    [puedeEscribir]="auth.esAdmin()" />`,
})
export class Jornadas {
  auth = inject(AuthService);
  columnas: Columna[] = [
    { clave: 'nombre', titulo: 'Nombre' }, { clave: 'hora_entrada', titulo: 'Entrada' },
    { clave: 'hora_salida', titulo: 'Salida' }, { clave: 'activo', titulo: 'Activa' },
  ];
  campos: Campo[] = [
    { clave: 'nombre', etiqueta: 'Nombre', tipo: 'text', requerido: true },
    { clave: 'hora_entrada', etiqueta: 'Hora de entrada (HH:MM)', tipo: 'text', requerido: true, ayuda: 'Ejemplo: 06:00' },
    { clave: 'hora_salida', etiqueta: 'Hora de salida (HH:MM)', tipo: 'text', requerido: true, ayuda: 'Ejemplo: 14:00' },
    { clave: 'activo', etiqueta: 'Activa', tipo: 'checkbox' },
  ];
}
