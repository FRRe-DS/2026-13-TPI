"""RF-5.8 - Sin disponibilidad.

Revisa periódicamente las búsquedas en curso y las cierra como
'sin_disponibilidad' cuando no hay más candidatos, se agotan los intentos o
vence el plazo de búsqueda. También informa ese resultado a M8.

La búsqueda inicial (RF-5.3) ya cierra la solicitud si no encuentra a nadie.
Este módulo cubre lo que pasa después: ofertas rechazadas o vencidas, errores
de integración y el plazo total.

El estado se guarda en MySQL: sobrevive a un reinicio y no depende de Redis.
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import obtener_token_servicio
from app.cache.redis_client import invalidar_oferta_en_cache
from app.database import SessionLocal
from app.models.despacho import HistorialDespacho
from app.models.evento_notificacion import EventoNotificacion
from app.models.oferta import Oferta
from app.models.solicitud import Solicitud
from app.models.trazabilidad import EventoDespacho, TipoEventoDespacho
from app.observability.metricas import (
    registrar_oferta_finalizada,
    registrar_solicitud_cerrada,
)
from app.services import clientes_m4
from app.services.clientes_m3 import ErrorIntegracionM3
from app.services.clientes_m4 import ErrorIntegracionM4
from app.services.despacho import despachar_ofertas, liberar_reservados
from app.services.notificaciones import (
    construir_evento_viaje_solicitado,
    procesar_evento,
)
from app.services.trazabilidad import (
    registrar_evento_despacho,
    registrar_evento_vencimiento,
)

logger = logging.getLogger(__name__)

ESTADO_BUSCANDO = "buscando"
ESTADO_SIN_DISPONIBILIDAD = "sin_disponibilidad"
TIPO_EVENTO_M8 = "BUSQUEDA_SIN_CONDUCTOR"

MOTIVO_PLAZO = "plazo_vencido"
MOTIVO_INTENTOS = "intentos_agotados"
MOTIVO_SIN_CANDIDATOS = "sin_candidatos"

# Solo se avisan cierres recientes: evita notificar de golpe solicitudes viejas.
ANTIGUEDAD_MAXIMA_AVISO = timedelta(hours=1)


def _entero_positivo(variable: str, por_defecto: int) -> int:
    """Lee un entero mayor a cero del entorno; si falta o es inválido, usa el defecto."""
    try:
        valor = int(os.getenv(variable) or por_defecto)
    except ValueError:
        return por_defecto
    return valor if valor > 0 else por_defecto


def plazo_busqueda_seg() -> int:
    """Duración máxima de una búsqueda."""
    return _entero_positivo("BUSQUEDA_PLAZO_SEG", 120)


def maximo_intentos() -> int:
    """Cantidad total de intentos de búsqueda, contando el inicial."""
    return _entero_positivo("BUSQUEDA_MAX_INTENTOS", 3)


def espera_reintento_seg() -> int:
    """Margen antes de reintentar un intento que no llegó a crear ofertas."""
    return _entero_positivo("BUSQUEDA_ESPERA_REINTENTO_SEG", 30)


def intervalo_revision_seg() -> int:
    """Cada cuánto se revisan las búsquedas en curso."""
    return _entero_positivo("BUSQUEDA_REVISION_SEG", 5)


def _aware(fecha: datetime) -> datetime:
    """MySQL y SQLite devuelven fechas sin zona: se guardaron en UTC."""
    if fecha.tzinfo is None:
        return fecha.replace(tzinfo=timezone.utc)
    return fecha


def _origen(solicitud: Solicitud) -> str:
    return "reserva" if solicitud.reserva_id is not None else "inmediata"


# ── Lectura del estado de la búsqueda ───────────────────────────────────────

def _eventos_busqueda(db: Session, solicitud_id: str) -> list:
    return db.query(EventoDespacho).filter(
        EventoDespacho.solicitud_id == solicitud_id,
        EventoDespacho.tipo_evento == TipoEventoDespacho.BUSQUEDA.value,
    ).all()


def _inicio_busqueda(db: Session, solicitud: Solicitud) -> datetime:
    fechas = [
        _aware(evento.registrado_en)
        for evento in _eventos_busqueda(db, solicitud.solicitud_id)
    ]
    return min(fechas) if fechas else _aware(solicitud.fecha_creacion)


def _intentos_realizados(db: Session, solicitud_id: str) -> int:
    """El intento inicial más los reintentos registrados por este módulo."""
    reintentos = sum(
        1 for evento in _eventos_busqueda(db, solicitud_id)
        if (evento.detalle or {}).get("resultado") == "reintento"
    )
    return 1 + reintentos


def _ultimo_intento_sin_ofertas(db: Session, solicitud_id: str, ofertas: list) -> bool:
    if not ofertas:
        return True
    reintentos = [
        _aware(evento.registrado_en)
        for evento in _eventos_busqueda(db, solicitud_id)
        if (evento.detalle or {}).get("resultado") == "reintento"
    ]
    if not reintentos:
        return False
    # Un segundo de margen: MySQL guarda las fechas sin microsegundos.
    ultima_oferta = max(_aware(oferta.creada_en) for oferta in ofertas)
    return ultima_oferta < max(reintentos) - timedelta(seconds=1)


def _ultima_actividad(db: Session, solicitud: Solicitud) -> datetime:
    fechas = [_inicio_busqueda(db, solicitud)]
    for columna, filtro in (
        (HistorialDespacho.fecha_cambio,
         HistorialDespacho.id_solicitud == solicitud.solicitud_id),
        (EventoDespacho.registrado_en,
         EventoDespacho.solicitud_id == solicitud.solicitud_id),
    ):
        ultima = db.scalar(select(func.max(columna)).where(filtro))
        if ultima is not None:
            fechas.append(_aware(ultima))
    return max(fechas)


def _ofertas(db: Session, solicitud_id: str) -> list:
    return db.query(Oferta).filter(Oferta.solicitud_id == solicitud_id).all()


# ── Vencimiento de ofertas ──────────────────────────────────────────────────

def vencer_ofertas(db: Session, solicitud_id: str, ahora: datetime) -> int:
    """Marca como vencidas las ofertas de la solicitud cuyo plazo terminó.

    El UPDATE es condicional: si la oferta se aceptó o rechazó mientras tanto,
    no se pisa.
    """
    candidatas = db.execute(
        select(Oferta.oferta_id, Oferta.conductor_id).where(
            Oferta.solicitud_id == solicitud_id,
            Oferta.estado == "pendiente",
            Oferta.vence_en <= ahora,
        )
    ).all()

    vencidas = []
    for oferta_id, conductor_id in candidatas:
        resultado = db.execute(
            update(Oferta)
            .where(Oferta.oferta_id == oferta_id, Oferta.estado == "pendiente")
            .values(estado="vencida")
            .execution_options(synchronize_session=False)
        )
        if resultado.rowcount != 1:
            continue
        registrar_evento_vencimiento(
            db, solicitud_id, oferta_id, conductor_id, commit=False
        )
        vencidas.append(oferta_id)

    db.commit()

    for oferta_id in vencidas:
        invalidar_oferta_en_cache(oferta_id)
    if vencidas:
        registrar_oferta_finalizada("vencida", cantidad=len(vencidas))
    return len(vencidas)


# ── Cierre sin disponibilidad ───────────────────────────────────────────────

def cerrar_sin_disponibilidad(db: Session, solicitud_id: str, motivo: str) -> bool:
    """Pasa una solicitud 'buscando' a 'sin_disponibilidad', una sola vez.

    Devuelve False si ya no estaba buscando (por ejemplo, porque un conductor
    aceptó o el cliente canceló). En ese caso no modifica nada.
    """
    ahora = datetime.now(timezone.utc)

    resultado = db.execute(
        update(Solicitud)
        .where(
            Solicitud.solicitud_id == solicitud_id,
            Solicitud.estado == ESTADO_BUSCANDO,
            Solicitud.conductor_id.is_(None),
        )
        .values(estado=ESTADO_SIN_DISPONIBILIDAD)
        .execution_options(synchronize_session=False)
    )
    if resultado.rowcount != 1:
        db.rollback()
        return False

    ofertas = _ofertas(db, solicitud_id)
    conductores = sorted({oferta.conductor_id for oferta in ofertas})
    ids_pendientes = [o.oferta_id for o in ofertas if o.estado == "pendiente"]

    if ids_pendientes:
        db.execute(
            update(Oferta)
            .where(Oferta.oferta_id.in_(ids_pendientes), Oferta.estado == "pendiente")
            .values(estado="cancelada", respondida_en=ahora)
            .execution_options(synchronize_session=False)
        )

    db.add(HistorialDespacho(
        id_solicitud=solicitud_id,
        estado_anterior=ESTADO_BUSCANDO,
        estado_nuevo=ESTADO_SIN_DISPONIBILIDAD,
        fecha_cambio=ahora,
    ))
    _registrar_agotada(db, solicitud_id, motivo)

    solicitud = db.get(Solicitud, solicitud_id)
    db.refresh(solicitud)
    origen = _origen(solicitud)
    tipo_vehiculo = solicitud.tipo_vehiculo

    db.commit()

    # Todo lo que sigue ocurre después del commit y no puede revertir el cierre.
    for oferta_id in ids_pendientes:
        invalidar_oferta_en_cache(oferta_id)
    if ids_pendientes:
        registrar_oferta_finalizada("cancelada", cantidad=len(ids_pendientes))
    registrar_solicitud_cerrada(ESTADO_SIN_DISPONIBILIDAD, origen, tipo_vehiculo)

    # M4 admite repetir una liberación sin efectos adicionales.
    try:
        liberar_reservados(solicitud_id, conductores)
    except Exception:
        logger.exception(
            "No se pudieron liberar conductores: solicitud_id=%s", solicitud_id
        )

    logger.info(
        "Búsqueda cerrada sin disponibilidad: solicitud_id=%s motivo=%s",
        solicitud_id, motivo,
    )
    return True


def _registrar_agotada(db: Session, solicitud_id: str, motivo: str) -> None:
    """RF-5.9: deja registrado el fin de la búsqueda y su motivo."""
    registrar_evento_despacho(
        db,
        solicitud_id,
        TipoEventoDespacho.BUSQUEDA,
        estado_anterior=ESTADO_BUSCANDO,
        estado_nuevo=ESTADO_SIN_DISPONIBILIDAD,
        detalle={"resultado": "agotada", "motivo": motivo},
        commit=False,
    )


# ── Aviso a M8 ──────────────────────────────────────────────────────────────

def _id_evento_aviso(solicitud_id: str) -> str:
    """Un único aviso por solicitud: la clave primaria impide duplicarlo."""
    return str(uuid5(NAMESPACE_URL, f"m5:{TIPO_EVENTO_M8}:{solicitud_id}"))


def construir_evento_sin_conductor(solicitud: Solicitud) -> dict:
    """Cuerpo de BUSQUEDA_SIN_CONDUCTOR según el contrato de M5 v1.5.3."""
    evento = construir_evento_viaje_solicitado(solicitud)
    evento["eventoId"] = _id_evento_aviso(solicitud.solicitud_id)
    evento["tipo"] = TIPO_EVENTO_M8
    if solicitud.reserva_id is not None:
        evento["reservaId"] = solicitud.reserva_id
        evento["destinatarios"][0]["canalesPreferidos"] = ["PUSH"]
    return evento


def avisar_cierre(db: Session, solicitud_id: str) -> bool:
    """Guarda el aviso a M8 e intenta enviarlo.

    Si el envío falla, lo reintenta la tarea de notificaciones que ya existe.
    """
    if db.get(EventoNotificacion, _id_evento_aviso(solicitud_id)) is not None:
        return False

    solicitud = db.get(Solicitud, solicitud_id)
    cuerpo = construir_evento_sin_conductor(solicitud)
    evento = EventoNotificacion(
        evento_id=cuerpo["eventoId"],
        solicitud_id=solicitud_id,
        tipo=TIPO_EVENTO_M8,
        cuerpo=cuerpo,
        estado="PENDIENTE",
    )
    db.add(evento)

    # Los cierres de la búsqueda inicial (RF-5.3) no dejan este registro.
    ya_registrada = any(
        (e.detalle or {}).get("resultado") == "agotada"
        for e in _eventos_busqueda(db, solicitud_id)
    )
    if not ya_registrada:
        _registrar_agotada(db, solicitud_id, MOTIVO_SIN_CANDIDATOS)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False

    if os.getenv("M8_URL"):
        try:
            procesar_evento(db, evento, obtener_token_servicio())
        except Exception:
            db.rollback()
            logger.exception(
                "No se pudo enviar el aviso a M8: solicitud_id=%s", solicitud_id
            )
    return True


def _cierres_sin_aviso(db: Session, ahora: datetime) -> list:
    avisadas = select(EventoNotificacion.solicitud_id).where(
        EventoNotificacion.tipo == TIPO_EVENTO_M8
    )
    return list(db.scalars(
        select(Solicitud.solicitud_id)
        .join(
            HistorialDespacho,
            HistorialDespacho.id_solicitud == Solicitud.solicitud_id,
        )
        .where(
            Solicitud.estado == ESTADO_SIN_DISPONIBILIDAD,
            HistorialDespacho.estado_nuevo == ESTADO_SIN_DISPONIBILIDAD,
            HistorialDespacho.fecha_cambio >= ahora - ANTIGUEDAD_MAXIMA_AVISO,
            Solicitud.solicitud_id.not_in(avisadas),
        )
        .distinct()
    ))


# ── Revisión de una búsqueda ────────────────────────────────────────────────

def _tomar_reintento(db: Session, solicitud_id: str, intentos_previos: int) -> bool:
    """Registra un reintento. El bloqueo de fila evita que dos procesos lo dupliquen."""
    # Se cierra la transacción de lectura para releer datos actuales en MySQL.
    db.commit()
    solicitud = db.execute(
        select(Solicitud).where(Solicitud.solicitud_id == solicitud_id)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one()

    if (
        solicitud.estado != ESTADO_BUSCANDO
        or _intentos_realizados(db, solicitud_id) != intentos_previos
    ):
        db.rollback()
        return False

    registrar_evento_despacho(
        db,
        solicitud_id,
        TipoEventoDespacho.BUSQUEDA,
        estado_anterior=ESTADO_BUSCANDO,
        estado_nuevo=ESTADO_BUSCANDO,
        detalle={"resultado": "reintento", "intento": intentos_previos + 1},
        commit=False,
    )
    db.commit()
    return True


def _reintentar(db: Session, solicitud_id: str, intentos_previos: int) -> str:
    if not _tomar_reintento(db, solicitud_id, intentos_previos):
        return "sin_cambios"

    solicitud = db.get(Solicitud, solicitud_id)
    # No se vuelve a ofertar a quien ya recibió una oferta de esta solicitud.
    ya_ofertados = {oferta.conductor_id for oferta in _ofertas(db, solicitud_id)}
    latitud = solicitud.origen_latitud
    longitud = solicitud.origen_longitud
    tipo_vehiculo = solicitud.tipo_vehiculo

    try:
        respuesta = clientes_m4.buscar_candidatos(latitud, longitud, tipo_vehiculo)

        candidatos = []
        vistos = set(ya_ofertados)
        for candidato in sorted(
            respuesta.conductores, key=lambda c: c.distancia_origen_km
        ):
            conductor_id = str(candidato.conductor_id)
            if candidato.tipo_vehiculo != tipo_vehiculo or conductor_id in vistos:
                continue
            vistos.add(conductor_id)
            candidatos.append(candidato)

        enviadas = despachar_ofertas(db, solicitud, candidatos) if candidatos else 0

    except (ErrorIntegracionM4, ErrorIntegracionM3, HTTPException) as error:
        # Un error no equivale a "no hay conductores": se vuelve a intentar.
        db.rollback()
        db.add(HistorialDespacho(
            id_solicitud=solicitud_id,
            estado_anterior=ESTADO_BUSCANDO,
            estado_nuevo="ERROR_INTEGRACION",
            fecha_cambio=datetime.now(timezone.utc),
        ))
        db.commit()
        logger.error(
            "Falló el reintento de búsqueda: solicitud_id=%s error=%s",
            solicitud_id, error,
        )
        return "error_integracion"

    if enviadas == 0:
        if cerrar_sin_disponibilidad(db, solicitud_id, MOTIVO_SIN_CANDIDATOS):
            return MOTIVO_SIN_CANDIDATOS
        return "sin_cambios"

    return "reintento"


def revisar_solicitud(db: Session, solicitud_id: str) -> str:
    """Decide qué hacer con una búsqueda en curso y devuelve lo que hizo."""
    solicitud = db.get(Solicitud, solicitud_id)
    if solicitud is None or solicitud.estado != ESTADO_BUSCANDO:
        return "sin_cambios"

    vencer_ofertas(db, solicitud_id, datetime.now(timezone.utc))

    ahora = datetime.now(timezone.utc)
    solicitud = db.get(Solicitud, solicitud_id)

    # 1) Terminó el período de búsqueda.
    if ahora - _inicio_busqueda(db, solicitud) >= timedelta(seconds=plazo_busqueda_seg()):
        if cerrar_sin_disponibilidad(db, solicitud_id, MOTIVO_PLAZO):
            return MOTIVO_PLAZO
        return "sin_cambios"

    ofertas = _ofertas(db, solicitud_id)

    # 2) Todavía hay conductores que pueden responder.
    if any(oferta.estado == "pendiente" for oferta in ofertas):
        return "esperando"

    intentos = _intentos_realizados(db, solicitud_id)

    # 3) El último intento puede estar en curso o haber fallado sin crear ofertas.
    if _ultimo_intento_sin_ofertas(db, solicitud_id, ofertas):
        espera = timedelta(seconds=espera_reintento_seg())
        if ahora - _ultima_actividad(db, solicitud) < espera:
            return "esperando"

    # 4) No quedan intentos.
    if intentos >= maximo_intentos():
        if cerrar_sin_disponibilidad(db, solicitud_id, MOTIVO_INTENTOS):
            return MOTIVO_INTENTOS
        return "sin_cambios"

    # 5) Nueva ronda con conductores que todavía no fueron consultados.
    return _reintentar(db, solicitud_id, intentos)


def revisar_busquedas(fabrica_sesiones=SessionLocal) -> None:
    """Una pasada completa: revisa las búsquedas en curso y envía los avisos."""
    with fabrica_sesiones() as db:
        en_curso = list(db.scalars(
            select(Solicitud.solicitud_id).where(Solicitud.estado == ESTADO_BUSCANDO)
        ))

    # Cada solicitud usa su sesión: un error en una no frena a las demás.
    for solicitud_id in en_curso:
        with fabrica_sesiones() as db:
            try:
                revisar_solicitud(db, solicitud_id)
            except Exception:
                db.rollback()
                logger.exception(
                    "Error al revisar la búsqueda: solicitud_id=%s", solicitud_id
                )

    with fabrica_sesiones() as db:
        sin_aviso = _cierres_sin_aviso(db, datetime.now(timezone.utc))

    for solicitud_id in sin_aviso:
        with fabrica_sesiones() as db:
            try:
                avisar_cierre(db, solicitud_id)
            except Exception:
                db.rollback()
                logger.exception(
                    "Error al avisar el cierre: solicitud_id=%s", solicitud_id
                )
