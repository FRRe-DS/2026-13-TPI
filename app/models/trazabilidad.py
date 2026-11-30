# app\models\trazabilidad.py

from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, JSON, String
from app.models.solicitud import Base


class TipoEventoDespacho(str, Enum):
    BUSQUEDA = "busqueda"
    OFERTA = "oferta"
    RECHAZO = "rechazo"
    VENCIMIENTO = "vencimiento"
    ACEPTACION = "aceptacion"
    CANCELACION = "cancelacion"


class EventoDespacho(Base):
    """Registro auditable de eventos del ciclo de despacho de una solicitud (RF-5.9)."""

    __tablename__ = "eventos_despacho"

    evento_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    solicitud_id = Column(
        String(36),
        ForeignKey("solicitudes.solicitud_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tipo_evento = Column(String(32), nullable=False, index=True)
    oferta_id = Column(String(36), nullable=True, index=True)
    conductor_id = Column(String(36), nullable=True, index=True)
    estado_anterior = Column(String(32), nullable=True)
    estado_nuevo = Column(String(32), nullable=True)
    detalle = Column(JSON, nullable=True)
    registrado_en = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )