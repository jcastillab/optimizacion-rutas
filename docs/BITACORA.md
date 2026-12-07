# Bitácora de cambios

Registro cronológico (el más reciente arriba) de cada mejora o modificación al proyecto: qué se
hizo, por qué y cómo se verificó. Política en `AGENTS.md` (regla 8). Una entrada por cambio, se
escribe en el mismo commit que el cambio.

## Plantilla (copiar y llenar)

```markdown
### BIT-NNN · AAAA-MM-DD · Título corto
- **Tipo:** mejora | corrección | refactor | datos | docs | infraestructura
- **Requerimiento / tarea:** (p. ej. C2 o 2.3 del plan, o el pedido original)
- **Qué se hizo:** (cambio concreto, en 2-5 líneas)
- **Por qué:** (problema o necesidad; decisión tomada y alternativas descartadas)
- **Archivos tocados:** `ruta` (qué cambió en cada uno)
- **Impacto:** (datos, API/contrato, esquema de la base, rendimiento, quién lo nota)
- **Verificación:** (tests nuevos o corridos, `evaluar_baseline.py` si tocó el orden de paradas, resultado)
- **Horas:** estimadas N · reales N
- **Pendientes / riesgos:** (lo que quedó fuera, deuda nueva, preguntas abiertas)
- **Commit:** (hash o PR)
```

## Entradas

### BIT-001 · 2026-12-07 · Política de bitácora y plan priorizado
- **Tipo:** docs
- **Requerimiento / tarea:** pedido del usuario: llevar bitácora de cada mejora o modificación.
- **Qué se hizo:** se creó esta bitácora, se añadió la regla 8 a `AGENTS.md` y se agregó al plan
  (`docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md`) la lista priorizada con horas estimadas.
- **Por qué:** hay cambios de esquema, algoritmo y contrato por venir; sin registro de decisiones
  es difícil auditar por qué el simulador da distintos resultados entre versiones.
- **Archivos tocados:** `docs/BITACORA.md` (nuevo), `AGENTS.md` (regla 8),
  `docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md` (sección 3, estimaciones).
- **Impacto:** solo documentación; no cambia código ni datos.
- **Verificación:** no aplica (sin código).
- **Horas:** estimadas 1 · reales 1
- **Pendientes / riesgos:** las horas son estimaciones sin datos reales del equipo; se recalibran
  con el campo «reales» de cada entrada.
- **Commit:** pendiente (no se ha hecho commit).

### BIT-000 · 2026-12-04 · Revisión del proyecto y plan inicial
- **Tipo:** docs
- **Requerimiento / tarea:** estructurar paraderos, clusters de fincas, escenarios y jornadas.
- **Qué se hizo:** revisión del código sin modificar nada y creación de
  `docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md` con correcciones C1–C10 y los 4 requerimientos.
- **Por qué:** definir alcance y prioridades antes de tocar el simulador.
- **Archivos tocados:** `docs/PLAN_ESCENARIOS_PARADEROS_JORNADAS.md` (nuevo).
- **Impacto:** solo documentación.
- **Verificación:** los tests no se corrieron (el checkout no tenía `venv` ni `datos/`).
- **Horas:** estimadas — · reales —
- **Pendientes / riesgos:** ver sección «Preguntas abiertas» del plan.
- **Commit:** pendiente.
