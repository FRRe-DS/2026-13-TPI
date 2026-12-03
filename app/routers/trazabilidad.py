from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session

from app.auth import validar_token, puede_consultar_solicitud
from app.database import obtener_db
from app.models.solicitud import Solicitud
from app.models.trazabilidad import TipoEventoDespacho
from app.schemas.trazabilidad import TrazabilidadSolicitudResponse
from app.services.trazabilidad import obtener_trazabilidad_solicitud

router = APIRouter(prefix="/solicitudes", tags=["Trazabilidad"])


@router.get(
    "/{solicitud_id}/trazabilidad",
    response_model=TrazabilidadSolicitudResponse,
    summary="Consulta la trazabilidad de eventos del despacho (RF-5.9)",
)
def consultar_trazabilidad(
    solicitud_id: UUID,
    tipo_evento: Optional[TipoEventoDespacho] = Query(
        default=None,
        description=(
            "Filtra por tipo de evento: busqueda, oferta, rechazo, "
            "vencimiento, aceptacion o cancelacion"
        ),
    ),
    db: Session = Depends(obtener_db),
    usuario: dict = Depends(validar_token),
):
    # Verificar que la solicitud exista.
    solicitud = db.get(Solicitud, str(solicitud_id))

    if solicitud is None:
        raise HTTPException(
            status_code=404,
            detail="Solicitud no encontrada",
        )

    if not puede_consultar_solicitud(usuario, solicitud):
        raise HTTPException(
            status_code=403,
            detail="No tiene permisos para consultar esta solicitud",
        )

    # Consultar los eventos de trazabilidad.
    eventos = obtener_trazabilidad_solicitud(
        db,
        solicitud_id,
        tipo_evento=tipo_evento,
    )

    return {
        "solicitud_id": str(solicitud_id),
        "total_eventos": len(eventos),
        "eventos": eventos,
    }