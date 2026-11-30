from sqlalchemy.orm import Session

from app.auth import obtener_token_servicio
from app.models.solicitud import Solicitud
from app.services import clientes_m4, clientes_m3
from app.services.clientes_m4 import ConflictoReservaM4
from app.services.ofertas_service import emitir_lote_ofertas

import logging

from app.services.clientes_m4 import ErrorIntegracionM4

logger = logging.getLogger(__name__)

def despachar_ofertas(
    db: Session,
    solicitud: Solicitud,
    candidatos: list,
) -> int:
    """Reserva conductores, genera ofertas y envía el lote a M3."""

    if not candidatos:
        return 0

    token_servicio = obtener_token_servicio()
    solicitud_id = str(solicitud.solicitud_id)
    conductores_reservados = []

    try:
        # Reservar conductores individualmente en M4.
        for candidato in candidatos:
            conductor_id = str(candidato.conductor_id)

            try:
                clientes_m4.reservar_conductor(
                    conductor_id=conductor_id,
                    solicitud_id=solicitud_id,
                )

                conductores_reservados.append(conductor_id)

            except ConflictoReservaM4:
                continue

        if not conductores_reservados:
            return 0

        # Verificar que la solicitud siga buscando.
        db.refresh(solicitud)

        if solicitud.estado != "buscando":
            liberar_reservados(
                solicitud_id,
                conductores_reservados,
            )
            return 0

        # Generar y guardar las ofertas.
        lote = emitir_lote_ofertas(
            db,
            solicitud,
            conductores_reservados,
        )

    except Exception:
        db.rollback()

        liberar_reservados(
            solicitud_id,
            conductores_reservados,
        )

        raise

    # Enviar el lote persistido a M3.
    clientes_m3.enviar_lote_ofertas(
        lote,
        token_servicio,
    )

    return len(conductores_reservados)


def liberar_reservados(
    solicitud_id: str,
    conductores_ids: list,
) -> None:
    """Libera los conductores reservados durante el despacho."""

    for conductor_id in conductores_ids:
        try:
            clientes_m4.liberar_conductor(
                conductor_id=conductor_id,
                solicitud_id=solicitud_id,
            )

        except (ErrorIntegracionM4, ConflictoReservaM4):
            logger.exception(
                "Error al liberar al conductor %s",
                conductor_id,
            )