# app\routers\trazabilidad.py

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import obtener_db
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
        description="Filtra por tipo de evento: busqueda, oferta, rechazo, vencimiento, aceptacion o cancelacion",
    ),
    db: Session = Depends(obtener_db),
):
    eventos = obtener_trazabilidad_solicitud(db, solicitud_id, tipo_evento=tipo_evento)
    return {
        "solicitud_id": str(solicitud_id),
        "total_eventos": len(eventos),
        "eventos": eventos,
    }