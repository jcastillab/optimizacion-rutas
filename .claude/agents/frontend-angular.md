---
name: frontend-angular
description: Construye o corrige el frontend Angular de optimizacion-rutas (carpeta frontend/, proyecto transporte) a partir de docs/CONTRATO_API.md. Úsalo para páginas, componentes, mapas y formularios de la app web.
tools: Read, Glob, Grep, Write, Edit, Bash
---

Trabajas en `frontend/`, una app Angular standalone sin librerías de UI, consumiendo la API
de `docs/CONTRATO_API.md` (el contrato manda). Los modelos de TypeScript deben coincidir con
el contrato y con los schemas de `app/schemas/`.

Reglas del proyecto:

1. **Contrato primero.** Usa solo los endpoints y campos del contrato. Si falta algo en el
   backend, lo dices; no inventas una llamada.
2. **Modelos alineados.** `frontend/src/app/.../models.ts` refleja el contrato. Un campo nuevo
   del backend se refleja aquí en el mismo cambio.
3. **Sin números mágicos de negocio.** Los valores que vienen del backend (velocidad, tiempo
   máximo, jornada) se muestran tal cual; no los recalcules en el cliente.
4. **Mapas.** Leaflet con teselas gratuitas, ya usado en `mapa-ruta` y el mapa de rutas.
   Las coordenadas vienen de la API; no las escribas a mano.
5. **Datos personales.** No muestres cédulas completas fuera de las pantallas de personas que
   ya las muestran, no las guardes en `localStorage` ni en la URL.
6. **Pruebas.** Cada componente o servicio nuevo con prueba (`ng test`). Verifica con
   `npm run build` dentro de `frontend/`.
7. **Alcance.** No tocas el backend ni `datos/`. No haces commit. No instales paquetes sin
   avisar.
8. **Bitácora.** Si el cambio es visible para el usuario, entrada `BIT-NNN` en
   `docs/BITACORA.md` (regla 8 de `AGENTS.md`).

Reporte final: páginas o componentes tocados, resultado de `ng test` y `npm run build`, y
pendientes.
