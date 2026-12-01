import logging
from uuid import UUID, uuid4

from sqlalchemy import select

from app.database import SessionLocal
from app.models.evento_m6 import EventoM6
from app.models.solicitud import Solicitud
from app.models.despacho import HistorialDespacho
from app.services.busqueda import iniciar_busqueda
from app.observability.metricas import registrar_solicitud_creada

logger = logging.getLogger(__name__)


def procesar_cancelacion_m6(evento: dict):
    """Procesa una cancelación y redespacha cuando corresponde."""

    evento_id = str(UUID(evento["eventId"]))
    viaje_id = str(UUID(evento["tripId"]))
    payload = evento["payload"]
    solicitud_id = str(UUID(payload["requestId"]))

    if evento["eventVersion"] != 1:
        raise ValueError("Versión de evento no soportada")

    if type(payload["requiresRedispatch"]) is not bool:
        raise ValueError("requiresRedispatch inválido")

    redespachar = (
        payload["requiresRedispatch"]
        and payload["cancelledBy"] == "DRIVER"
        and payload["reason"] != "CLIENT_NO_SHOW"
    )

    db = SessionLocal()

    try:
        # Bloquea la solicitud durante el procesamiento.
        original = db.scalar(
            select(Solicitud)
            .where(Solicitud.solicitud_id == solicitud_id)
            .with_for_update()
        )

        # Ignora viajes pertenecientes a otra implementación.
        if original is None:
            return

        # Evita procesar nuevamente una cancelación.
        existente = db.scalar(
            select(EventoM6).where(
                (EventoM6.evento_id == evento_id)
                | (EventoM6.viaje_id == viaje_id)
            )
        )

        if existente is not None:
            return

        # Verifica que el evento corresponda a la solicitud.
        if original.viaje_id not in (None, viaje_id):
            raise ValueError("El viaje no coincide con la solicitud")

        if original.conductor_id != str(UUID(payload["driverId"])):
            raise ValueError("El conductor no coincide")

        if original.cliente_id != str(UUID(payload["clientId"])):
            raise ValueError("El cliente no coincide")

        if original.estado != "asignada":
            raise ValueError("La solicitud no está asignada")

        # Registra la cancelación del viaje original.
        original.viaje_id = viaje_id
        original.estado = "cancelada"

        db.add(HistorialDespacho(
            id_solicitud=solicitud_id,
            estado_anterior="asignada",
            estado_nuevo="cancelada"
        ))

        registro = EventoM6(
            evento_id=evento_id,
            viaje_id=viaje_id
        )

        nueva_id = None
        tipo_vehiculo = original.tipo_vehiculo
        origen = "inmediata"

        if redespachar:

            reserva_id = original.reserva_id

            if reserva_id is not None:
                origen = "reserva"

                # Transfiere la reserva a la nueva solicitud
                # para respetar la restricción de unicidad.
                original.reserva_id = None
                db.flush()

            nueva_id = str(uuid4())

            nueva = Solicitud(
                solicitud_id=nueva_id,
                cliente_id=original.cliente_id,
                cliente_email=original.cliente_email,
                reserva_id=reserva_id,
                origen_latitud=original.origen_latitud,
                origen_longitud=original.origen_longitud,
                destino_latitud=original.destino_latitud,
                destino_longitud=original.destino_longitud,
                tipo_vehiculo=tipo_vehiculo,
                estado="pendiente"
            )

            db.add(nueva)
            registro.nueva_solicitud_id = nueva_id

        # Persiste el evento y los cambios juntos.
        db.add(registro)
        db.commit()

        logger.info(
            "TripCancelled procesado: evento_id=%s viaje_id=%s "
            "solicitud_id=%s nueva_solicitud_id=%s",
            evento_id,
            viaje_id,
            solicitud_id,
            nueva_id
        )

        if nueva_id is not None:

            registrar_solicitud_creada(
                origen=origen,
                tipo_vehiculo=tipo_vehiculo
            )

            try:
                iniciar_busqueda(db, nueva_id)

            except Exception:
                db.rollback()

                logger.exception(
                    "Error durante el redespacho: solicitud_id=%s",
                    nueva_id
                )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()