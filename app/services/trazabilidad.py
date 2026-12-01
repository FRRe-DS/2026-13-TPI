# app\services\trazabilidad.py

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.solicitud import Solicitud
from app.models.trazabilidad import EventoDespacho, TipoEventoDespacho


def _normalizar_estado(estado: Optional[str]) -> Optional[str]:
    if estado is None:
        return None
    return estado.strip().lower()


def registrar_evento_despacho(
    db: Session,
    solicitud_id: str | UUID,
    tipo_evento: TipoEventoDespacho | str,
    *,
    oferta_id: Optional[str | UUID] = None,
    conductor_id: Optional[str | UUID] = None,
    estado_anterior: Optional[str] = None,
    estado_nuevo: Optional[str] = None,
    detalle: Optional[Dict[str, Any]] = None,
    commit: bool = False,
) -> EventoDespacho:
    """Registra un evento de trazabilidad del despacho para una solicitud."""
    evento_enum = (
        tipo_evento
        if isinstance(tipo_evento, TipoEventoDespacho)
        else TipoEventoDespacho(_normalizar_estado(tipo_evento))
    )

    evento = EventoDespacho(
        solicitud_id=str(solicitud_id),
        tipo_evento=evento_enum.value,
        oferta_id=str(oferta_id) if oferta_id is not None else None,
        conductor_id=str(conductor_id) if conductor_id is not None else None,
        estado_anterior=_normalizar_estado(estado_anterior),
        estado_nuevo=_normalizar_estado(estado_nuevo),
        detalle=detalle,
        registrado_en=datetime.now(timezone.utc),
    )
    db.add(evento)

    if commit:
        db.commit()
        db.refresh(evento)
    else:
        db.flush()

    return evento


def registrar_evento_busqueda(
    db: Session,
    solicitud_id: str | UUID,
    *,
    estado_anterior: Optional[str] = "pendiente",
    estado_nuevo: Optional[str] = "buscando",
    cantidad_candidatos: Optional[int] = None,
    radio_aplicado_km: Optional[float] = None,
    resultado: str = "iniciada",
    commit: bool = False,
) -> EventoDespacho:
    detalle: Dict[str, Any] = {"resultado": resultado}
    if cantidad_candidatos is not None:
        detalle["cantidad_candidatos"] = cantidad_candidatos
    if radio_aplicado_km is not None:
        detalle["radio_aplicado_km"] = radio_aplicado_km

    return registrar_evento_despacho(
        db,
        solicitud_id,
        TipoEventoDespacho.BUSQUEDA,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        detalle=detalle,
        commit=commit,
    )


def registrar_evento_oferta(
    db: Session,
    solicitud_id: str | UUID,
    oferta_id: str | UUID,
    conductor_id: str | UUID,
    *,
    vence_en: Optional[datetime] = None,
    commit: bool = False,
) -> EventoDespacho:
    detalle: Dict[str, Any] = {}
    if vence_en is not None:
        detalle["vence_en"] = vence_en.isoformat()

    return registrar_evento_despacho(
        db,
        solicitud_id,
        TipoEventoDespacho.OFERTA,
        oferta_id=oferta_id,
        conductor_id=conductor_id,
        estado_nuevo="pendiente",
        detalle=detalle or None,
        commit=commit,
    )


def registrar_evento_rechazo(
    db: Session,
    solicitud_id: str | UUID,
    oferta_id: str | UUID,
    conductor_id: Optional[str | UUID] = None,
    *,
    estado_solicitud: Optional[str] = None,
    motivo: Optional[str] = None,
    commit: bool = False,
) -> EventoDespacho:
    detalle: Dict[str, Any] = {"estado_oferta": "rechazada"}
    if motivo:
        detalle["motivo"] = motivo

    return registrar_evento_despacho(
        db,
        solicitud_id,
        TipoEventoDespacho.RECHAZO,
        oferta_id=oferta_id,
        conductor_id=conductor_id,
        estado_anterior=estado_solicitud,
        estado_nuevo=estado_solicitud,
        detalle=detalle,
        commit=commit,
    )


def registrar_evento_vencimiento(
    db: Session,
    solicitud_id: str | UUID,
    oferta_id: str | UUID,
    conductor_id: Optional[str | UUID] = None,
    *,
    commit: bool = False,
) -> EventoDespacho:
    return registrar_evento_despacho(
        db,
        solicitud_id,
        TipoEventoDespacho.VENCIMIENTO,
        oferta_id=oferta_id,
        conductor_id=conductor_id,
        detalle={"estado_oferta": "vencida"},
        commit=commit,
    )


def registrar_evento_aceptacion(
    db: Session,
    solicitud_id: str | UUID,
    oferta_id: str | UUID,
    conductor_id: str | UUID,
    *,
    estado_anterior: Optional[str] = None,
    estado_nuevo: Optional[str] = "asignada",
    commit: bool = False,
) -> EventoDespacho:
    return registrar_evento_despacho(
        db,
        solicitud_id,
        TipoEventoDespacho.ACEPTACION,
        oferta_id=oferta_id,
        conductor_id=conductor_id,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        detalle={"estado_oferta": "aceptada"},
        commit=commit,
    )


def registrar_evento_cancelacion(
    db: Session,
    solicitud_id: str | UUID,
    *,
    oferta_id: Optional[str | UUID] = None,
    conductor_id: Optional[str | UUID] = None,
    estado_anterior: Optional[str] = None,
    estado_nuevo: Optional[str] = "cancelada",
    motivo: Optional[str] = None,
    commit: bool = False,
) -> EventoDespacho:
    detalle: Dict[str, Any] = {}
    if motivo:
        detalle["motivo"] = motivo

    return registrar_evento_despacho(
        db,
        solicitud_id,
        TipoEventoDespacho.CANCELACION,
        oferta_id=oferta_id,
        conductor_id=conductor_id,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        detalle=detalle or None,
        commit=commit,
    )


def obtener_trazabilidad_solicitud(
    db: Session,
    solicitud_id: str | UUID,
    tipo_evento: Optional[TipoEventoDespacho] = None,
) -> List[EventoDespacho]:
    solicitud_str = str(solicitud_id)
    solicitud = db.get(Solicitud, solicitud_str)
    if solicitud is None:
        raise HTTPException(status_code=404, detail="La solicitud no fue encontrada.")

    consulta = db.query(EventoDespacho).filter(
        EventoDespacho.solicitud_id == solicitud_str
    )
    if tipo_evento is not None:
        consulta = consulta.filter(EventoDespacho.tipo_evento == tipo_evento.value)

    return consulta.order_by(
        EventoDespacho.registrado_en.asc(),
        EventoDespacho.evento_id.asc(),
    ).all()