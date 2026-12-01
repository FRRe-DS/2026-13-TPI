# app\schemas\trazabilidad.py

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict

from app.models.trazabilidad import TipoEventoDespacho


class EventoDespachoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    evento_id: str
    solicitud_id: str
    tipo_evento: TipoEventoDespacho
    oferta_id: Optional[str] = None
    conductor_id: Optional[str] = None
    estado_anterior: Optional[str] = None
    estado_nuevo: Optional[str] = None
    detalle: Optional[Dict[str, Any]] = None
    registrado_en: datetime


class TrazabilidadSolicitudResponse(BaseModel):
    solicitud_id: str
    total_eventos: int
    eventos: List[EventoDespachoResponse]