from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import validar_token_opcional
from app.database import obtener_db
from app.models.solicitud import Solicitud
from app.schemas.busqueda import RespuestaBusqueda
from app.services.busqueda import iniciar_busqueda

router = APIRouter(prefix="/solicitudes", tags=["Búsqueda de candidatos"])


@router.post(
    "/{solicitud_id}/busqueda",
    response_model=RespuestaBusqueda,
    status_code=status.HTTP_200_OK,
    summary="Búsqueda de candidatos (RF-5.3)",
)
def buscar_candidatos_de_solicitud(
    solicitud_id: UUID,
    db: Session = Depends(obtener_db),
    payload: Optional[dict] = Depends(validar_token_opcional),
):
    if payload is not None:
        solicitud = db.get(Solicitud, str(solicitud_id))
        if solicitud is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="La solicitud no fue encontrada.",
            )

        roles = payload.get("realm_access", {}).get("roles", [])
        es_titular = (
            "CLIENTE" in roles
            and str(payload.get("sub")) == str(solicitud.cliente_id)
        )
        es_autorizado = "OPERADOR" in roles or "SERVICIO" in roles

        if not es_titular and not es_autorizado:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tiene permisos para iniciar la búsqueda de esta solicitud.",
            )

    return iniciar_busqueda(db, str(solicitud_id))