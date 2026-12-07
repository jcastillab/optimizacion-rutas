"""Simulaciones en segundo plano (C9b): un hilo por trabajo, estado en la tabla ``trabajos``.

La simulación puede tardar más que un tiempo de espera razonable de la petición, así que la API crea
el trabajo, responde al instante y la pantalla consulta el estado. Reglas:

- Un solo trabajo activo (pendiente o ejecutando) a la vez: el cálculo usa CPU y dos a la vez solo se
  estorban. Si hay uno, el pedido nuevo recibe 409.
- El hilo solo vive en este proceso: si el servidor se apaga a mitad de un trabajo, al arrancar se
  marca como interrumpido (``marcar_interrumpidos``) para no dejar el candado puesto para siempre.
- El cálculo lee con BEGIN diferido y solo guardar la corrida toma el candado de escritura, igual que
  ``/simulador/ejecutar``.
- Los errores de validación (sin buses, sin personas) se muestran tal cual; cualquier otro se registra
  en el log y al usuario solo le llega un mensaje genérico.
"""

from __future__ import annotations

import logging
import threading

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.errores import Conflicto, ErrorApi
from app.db.base import ahora
from app.db.modelos import Trabajo, Usuario
from app.repository.auditoria import registrar_evento
from app.services import simulacion

log = logging.getLogger("transporte")

ACTIVOS = ("pendiente", "ejecutando")
MENSAJE_INTERRUMPIDO = "El servidor se reinició mientras se calculaba; vuelve a ejecutar la simulación."
MENSAJE_GENERICO = "La simulación falló por un error interno; revisa el registro del servidor."


def crear(db: Session, usuario_id: int, parametros: dict) -> Trabajo:
    """Registra el trabajo; 409 si ya hay uno activo (la sesión ya tiene el candado de escritura)."""
    if db.scalar(select(Trabajo.id).where(Trabajo.estado.in_(ACTIVOS)).limit(1)) is not None:
        raise Conflicto("Ya hay una simulación en curso; espera a que termine.")
    t = Trabajo(usuario_id=usuario_id, parametros=parametros)
    db.add(t)
    db.flush()
    return t


def _cerrar(fabrica: sessionmaker, trabajo_id: int, **campos) -> None:
    with fabrica() as db:
        db.execute(update(Trabajo).where(Trabajo.id == trabajo_id).values(terminado=ahora(), **campos))
        db.commit()


def ejecutar(fabrica: sessionmaker, trabajo_id: int) -> None:
    """Cuerpo del hilo: nunca lanza; el resultado queda en el trabajo."""
    try:
        with fabrica() as db:
            db.execute(update(Trabajo).where(Trabajo.id == trabajo_id).values(estado="ejecutando", iniciado=ahora()))
            db.commit()
            t = db.get(Trabajo, trabajo_id)
            usuario_id, parametros = t.usuario_id, dict(t.parametros)
        with fabrica() as lectura:
            lectura.info["lectura"] = True
            calculo = simulacion.calcular(lectura, parametros.get("velocidad_kmh"), parametros.get("tiempo_max_min"),
                                       parametros.get("escenario_id"), bool(parametros.get("agrupar_fincas")),
                                       sentido=parametros.get("sentido") or "ida",
                                       jornadas=bool(parametros.get("jornadas")))
        with fabrica() as escritura:
            c = simulacion.guardar(escritura, usuario_id, calculo)
            nombre = escritura.scalar(select(Usuario.usuario).where(Usuario.id == usuario_id))
            registrar_evento(escritura, "simular", usuario=nombre, entidad="corrida", entidad_id=c.id,
                             detalle={"parametros": c.parametros, "resumen": c.resumen, "trabajo": trabajo_id})
            escritura.execute(update(Trabajo).where(Trabajo.id == trabajo_id).values(
                estado="terminado", terminado=ahora(), corrida_id=c.id))
            escritura.commit()
    except ErrorApi as e:  # sin buses, sin personas...: el mensaje es para el usuario
        _cerrar(fabrica, trabajo_id, estado="error", error=e.mensaje)
    except Exception:
        log.exception("La simulación en segundo plano %s falló", trabajo_id)
        try:
            _cerrar(fabrica, trabajo_id, estado="error", error=MENSAJE_GENERICO)
        except Exception:  # la base no responde: al reiniciar se marcará como interrumpido
            log.exception("No se pudo registrar el error del trabajo %s", trabajo_id)


def lanzar(fabrica: sessionmaker, trabajo_id: int) -> threading.Thread:
    hilo = threading.Thread(target=ejecutar, args=(fabrica, trabajo_id), name=f"trabajo-{trabajo_id}", daemon=True)
    hilo.start()
    return hilo


def marcar_interrumpidos(fabrica: sessionmaker) -> int:
    """Al arrancar: ningún hilo sigue vivo, así que todo trabajo activo quedó a medias."""
    with fabrica() as db:
        n = db.execute(update(Trabajo).where(Trabajo.estado.in_(ACTIVOS)).values(
            estado="error", terminado=ahora(), error=MENSAJE_INTERRUMPIDO)).rowcount
        db.commit()
    if n:
        log.warning("%s trabajo(s) de simulación quedaron interrumpidos por un reinicio", n)
    return n
