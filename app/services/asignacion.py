from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.despacho import HistorialDespacho
from app.models.oferta import Oferta
from app.models.evento_notificacion import EventoNotificacion
from app.services.notificaciones import construir_evento_viaje_asignado
from app.models.solicitud import Solicitud
from app.schemas.oferta import RespuestaOfertaRequest, ResultadoRespuestaOferta
import logging
import os
from app.database import SessionLocal

from app.auth import obtener_token_servicio
from app.services import clientes_m3, clientes_m6

from app.observability.metricas import (
    registrar_oferta_finalizada,
    registrar_solicitud_cerrada,
    registrar_tiempo_asignacion,
)


from app.services.trazabilidad import (
    registrar_evento_aceptacion,
    registrar_evento_rechazo,

)
from app.cache.redis_client import (
    adquirir_lock_asignacion,
    invalidar_oferta_en_cache,
    liberar_lock_asignacion,
    oferta_sigue_vigente_en_cache,
)

logger = logging.getLogger(__name__)
# Estados de solicitud en los que se puede responder una oferta
_ESTADOS_ACTIVOS = {"pendiente", "buscando"}


def _aware(dt: datetime) -> datetime:
    """Garantiza datetime timezone-aware. SQLite devuelve naive."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt

def _error_ya_asignada() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "type": "urn:m5:problema:solicitud-no-disponible",
            "title": "Solicitud no disponible",
            "status": 409,
            "codigo": "solicitud_no_disponible",
            "motivo": "ya_asignada",
        },
    )

def procesar_respuesta_oferta(
    db: Session,
    oferta_id: str,
    body: RespuestaOfertaRequest,
) -> ResultadoRespuestaOferta:
    """RF-5.5: registra la respuesta (aceptado/rechazado) enviada por M3.

    Orden de evaluación según contrato:
    1. Idempotencia (misma respuesta ya registrada) → 200 repetida=true
    2. Conflicto de solicitud → 409
    3. Vigencia de oferta → 410
    4. Procesar aceptación o rechazo
    """
    ahora = datetime.now(timezone.utc)

    # ── 1. Buscar oferta ────────────────────────────────────────────────────
    oferta = db.get(Oferta, oferta_id)
    if oferta is None:
        raise HTTPException(
            status_code=404,
            detail={
                "type": "urn:m5:problema:no-encontrada",
                "title": "No encontrada",
                "status": 404,
                "codigo": "oferta_no_encontrada",
            },
        )

    # ── 2. Validar que solicitud_id del cuerpo coincide con la oferta ───────
    if oferta.solicitud_id != body.solicitud_id:
        raise HTTPException(
            status_code=400,
            detail={
                "type": "urn:m5:problema:datos-invalidos",
                "title": "Datos inválidos",
                "status": 400,
                "detail": "solicitud_id no corresponde a la oferta indicada",
            },
        )

    # ── 3. Validar que el conductor es el destinatario ──────────────────────
    if oferta.conductor_id != body.conductor_id:
        raise HTTPException(
            status_code=403,
            detail={
                "type": "urn:m5:problema:no-autorizado",
                "title": "No autorizado",
                "status": 403,
                "detail": "El conductor no es el destinatario de la oferta",
            },
        )

    # ── 4. Idempotencia: misma respuesta ya registrada ──────────────────────
    if oferta.estado in ("aceptada", "rechazada"):
        respuesta_previa = "aceptado" if oferta.estado == "aceptada" else "rechazado"
        if respuesta_previa == body.respuesta:
            return ResultadoRespuestaOferta(repetida=True)

    # ── 5. Conflicto de solicitud (409 antes de 410) ────────────────────────
    solicitud = db.get(Solicitud, oferta.solicitud_id)
    if solicitud.estado not in _ESTADOS_ACTIVOS:
        if oferta.estado == "aceptada" and body.respuesta == "rechazado":
            motivo = "ya_aceptada"
        elif solicitud.estado == "asignada":
            motivo = "ya_asignada"
        elif solicitud.estado == "cancelada":
            motivo = "solicitud_cancelada"
        else:
            motivo = "ya_asignada"

        raise HTTPException(
            status_code=409,
            detail={
                "type": "urn:m5:problema:solicitud-no-disponible",
                "title": "Solicitud no disponible",
                "status": 409,
                "codigo": "solicitud_no_disponible",
                "motivo": motivo,
            },
        )

    # ── 6. Vigencia de la oferta (410) ──────────────────────────────────────
    if (
        oferta.estado != "pendiente"
        or _aware(oferta.vence_en) <= ahora
        or oferta_sigue_vigente_en_cache(str(oferta.oferta_id)) is False
    ):
        raise HTTPException(
            status_code=410,
            detail={
                "type": "urn:m5:problema:oferta-no-vigente",
                "title": "Oferta no vigente",
                "status": 410,
                "codigo": "oferta_no_vigente",
            },
        )

    # ── 7. Procesar respuesta ───────────────────────────────────────────────
    if body.respuesta == "aceptado":
        return _aceptar(db, oferta, solicitud, ahora)
    return _rechazar(db, oferta, solicitud, ahora)

def registrar_viaje_m6(
    db: Session,
    solicitud: Solicitud,
) -> None:
    """Registra en M6 el viaje de una solicitud asignada."""

    # Evita registrar nuevamente un viaje ya confirmado.
    if not os.getenv("M6_URL") or solicitud.estado != "asignada" or solicitud.viaje_id is not None:
        return

    solicitud_id = str(solicitud.solicitud_id)

    try:
        # Obtiene el token de servicio de M5.
        token = obtener_token_servicio()

        # Serializa la preparación del cuerpo entre trabajadores.
        solicitud = db.execute(
            select(Solicitud).where(Solicitud.solicitud_id == solicitud_id)
            .with_for_update().execution_options(populate_existing=True)
        ).scalar_one()
        if solicitud.estado != "asignada" or solicitud.viaje_id is not None:
            db.rollback()
            return
        cuerpo = solicitud.cuerpo_viaje_m6
        if cuerpo is None:
            # Consulta el vehículo activo del conductor ganador.
            vehiculo_id = clientes_m3.obtener_vehiculo_activo(
                solicitud.conductor_id,
                token,
            )

            # Construye el cuerpo según el contrato de M6 v2.0.0.
            cuerpo = {
                "requestId": solicitud_id,
                "clientId": solicitud.cliente_id,
                "driverId": solicitud.conductor_id,
                "vehicleId": vehiculo_id,
                "vehicleType": solicitud.tipo_vehiculo,
                "originLatitude": solicitud.origen_latitud,
                "originLongitude": solicitud.origen_longitud,
                "destinationLatitude": solicitud.destino_latitud,
                "destinationLongitude": solicitud.destino_longitud,
            }

            # Incluye la reserva si corresponde.
            if solicitud.reserva_id is not None:
                cuerpo["reservationId"] = solicitud.reserva_id

            solicitud.cuerpo_viaje_m6 = cuerpo
        # Guarda el cuerpo antes de enviar: un reinicio no lo modifica.
        db.commit()

        # Registra el viaje en M6.
        viaje_id = clientes_m6.crear_viaje(cuerpo, token)

        # Persiste el identificador devuelto por M6.
        solicitud.viaje_id = viaje_id
        db.commit()

        logger.info(
            "Viaje registrado en M6: solicitud_id=%s viaje_id=%s",
            solicitud_id,
            viaje_id,
        )

    except (
        HTTPException,
        clientes_m3.ErrorIntegracionM3,
        clientes_m6.ErrorIntegracionM6,
    ) as error:

        db.rollback()

        logger.error(
            "Error al registrar viaje en M6: solicitud_id=%s error=%s",
            solicitud_id,
            error,
        )

def _aceptar(
    db: Session,
    oferta: Oferta,
    solicitud: Solicitud,
    ahora: datetime,
) -> ResultadoRespuestaOferta:
    """Asigna el conductor de forma atómica. Solo una transacción concurrente puede ganar."""
    # Se leen antes del commit: el commit expira los atributos de los objetos
    solicitud_id = str(solicitud.solicitud_id)
    oferta_id = str(oferta.oferta_id)
    origen = "reserva" if solicitud.reserva_id is not None else "inmediata"
    tipo_vehiculo = solicitud.tipo_vehiculo
    demora_segundos = (ahora - _aware(solicitud.fecha_creacion)).total_seconds()

    # RF-5.6: candado en Redis. Si otro conductor está asignando, no esperamos.
    if not adquirir_lock_asignacion(solicitud_id, ttl_segundos=10):
        raise _error_ya_asignada()

    try:
        r_sol = db.execute(
            update(Solicitud)
            .where(
                Solicitud.solicitud_id == solicitud_id,
                Solicitud.estado.in_(list(_ESTADOS_ACTIVOS)),
                Solicitud.conductor_id.is_(None),
            )
            .values(conductor_id=oferta.conductor_id, estado="asignada", fecha_asignacion=ahora)
            .execution_options(synchronize_session=False)
        )
        if r_sol.rowcount != 1:
            db.rollback()
            raise _error_ya_asignada()

        r_oferta = db.execute(
            update(Oferta)
            .where(
                Oferta.oferta_id == oferta_id,
                Oferta.estado == "pendiente",
                Oferta.vence_en > ahora,
            )
            .values(estado="aceptada", respondida_en=ahora)
            .execution_options(synchronize_session=False)
        )

        if r_oferta.rowcount != 1:
            db.rollback()
            raise HTTPException(
                status_code=410,
                detail={
                    "type": "urn:m5:problema:oferta-no-vigente",
                    "title": "Oferta no vigente",
                    "status": 410,
                    "codigo": "oferta_no_vigente",
                },
            )

        # Ids de las hermanas, para invalidarlas en Redis después del commit
        ids_hermanas = [
            str(i) for i in db.scalars(
                select(Oferta.oferta_id).where(
                    Oferta.solicitud_id == solicitud_id,
                    Oferta.oferta_id != oferta_id,
                    Oferta.estado == "pendiente",
                )
            )
        ]
        r_hermanas = db.execute(
            update(Oferta)
            .where(
                Oferta.solicitud_id == solicitud_id,
                Oferta.oferta_id != oferta_id,
                Oferta.estado == "pendiente",
            )
            .values(estado="cancelada", respondida_en=ahora)
            .execution_options(synchronize_session=False)
        )
        hermanas_canceladas = r_hermanas.rowcount

        db.add(HistorialDespacho(
            id_solicitud=solicitud_id,
            estado_anterior=solicitud.estado,
            estado_nuevo="asignada",
        ))
        
        # RF-5.9: trazabilidad de aceptación
        registrar_evento_aceptacion(
            db,
            solicitud_id=solicitud.solicitud_id,
            oferta_id=oferta.oferta_id,
            conductor_id=oferta.conductor_id,
            estado_anterior=solicitud.estado,
            estado_nuevo="asignada",
            commit=False,
        )
        
        # Persiste la notificación junto con la asignación ganadora.
        # El trabajador de M8 la enviará después del commit, sin bloquear la asignación.
        cuerpo_evento = construir_evento_viaje_asignado(
            solicitud, oferta.conductor_id, ahora
        )
        db.add(EventoNotificacion(
            evento_id=cuerpo_evento["eventoId"],
            solicitud_id=solicitud_id,
            tipo="VIAJE_ASIGNADO",
            cuerpo=cuerpo_evento,
            estado="PENDIENTE"
        ))

        db.commit()
    finally:
        # Se libera siempre: éxito, 409 o 410
        liberar_lock_asignacion(solicitud_id)

    # Redis: la oferta aceptada y las hermanas ya no pueden volver a usarse (§2B)
    invalidar_oferta_en_cache(oferta_id)
    for id_hermana in ids_hermanas:
        invalidar_oferta_en_cache(id_hermana)

    # Métricas (siempre después del commit)
    registrar_tiempo_asignacion(demora_segundos, origen, tipo_vehiculo)
    registrar_solicitud_cerrada("asignada", origen, tipo_vehiculo)
    registrar_oferta_finalizada("aceptada")
    if hermanas_canceladas > 0:
        registrar_oferta_finalizada("cancelada", cantidad=hermanas_canceladas)
    # Registra el viaje después de confirmar la asignación.
    db.refresh(solicitud)
    registrar_viaje_m6(db, solicitud)
    return ResultadoRespuestaOferta(repetida=False)

def _rechazar(
    db: Session,
    oferta: Oferta,
    solicitud: Solicitud,
    ahora: datetime,
) -> ResultadoRespuestaOferta:
    """Marca la oferta como rechazada. La solicitud sigue en estado activo."""
    r_oferta = db.execute(
        update(Oferta)
        .where(
            Oferta.oferta_id == oferta.oferta_id,
            Oferta.estado == "pendiente",
            Oferta.vence_en > ahora,
        )
        .values(estado="rechazada", respondida_en=ahora)
        .execution_options(synchronize_session=False)
    )

    if r_oferta.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=410,
            detail={
                "type": "urn:m5:problema:oferta-no-vigente",
                "title": "Oferta no vigente",
                "status": 410,
                "codigo": "oferta_no_vigente",
            },
        )

    db.add(HistorialDespacho(
        id_solicitud=solicitud.solicitud_id,
        estado_anterior=solicitud.estado,
        estado_nuevo=solicitud.estado,
    ))

    # RF-5.9: registrar el rechazo de la oferta.
    registrar_evento_rechazo(
        db,
        solicitud_id=solicitud.solicitud_id,
        oferta_id=oferta.oferta_id,
        conductor_id=oferta.conductor_id,
        estado_solicitud=solicitud.estado,
        commit=False,
    )

    oferta_id = str(oferta.oferta_id)
    db.commit()

    # Invalidar la caché y registrar la métrica de rechazo.
    invalidar_oferta_en_cache(oferta_id)
    registrar_oferta_finalizada("rechazada")

    return ResultadoRespuestaOferta(repetida=False)

def reintentar_viajes_pendientes():
    """Recupera solicitudes asignadas sin viaje confirmado."""
    if not os.getenv("M6_URL"):
        return
    with SessionLocal() as db:
        ids = list(db.scalars(select(Solicitud.solicitud_id).where(
            Solicitud.estado == "asignada", Solicitud.viaje_id.is_(None)
        )))
    for solicitud_id in ids:
        with SessionLocal() as db:
            try:
                solicitud = db.get(Solicitud, solicitud_id)
                if solicitud is not None:
                    registrar_viaje_m6(db, solicitud)
            except Exception:
                db.rollback()
                logger.exception("Error recuperando viaje: solicitud_id=%s", solicitud_id)
