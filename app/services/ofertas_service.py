from datetime import datetime, timedelta, timezone
from typing import List
from sqlalchemy.orm import Session

from app.models.oferta import Oferta
from app.models.solicitud import Solicitud
from app.schemas.oferta import ItemOfertaM3, LoteOfertasM3
from app.observability.metricas import registrar_oferta_finalizada
from app.cache.redis_client import registrar_oferta_ttl
from app.services.trazabilidad import registrar_evento_oferta, registrar_evento_vencimiento
PLAZO_OFERTA_SEGUNDOS = 30




def emitir_lote_ofertas(
    db: Session, solicitud: Solicitud, conductores_ids: List[str]
) -> LoteOfertasM3:
    """Crea las ofertas en BD con vencimiento compartido de 30s UTC y arma el lote para M3."""
    ahora = datetime.now(timezone.utc)
    vence_en = ahora + timedelta(seconds=PLAZO_OFERTA_SEGUNDOS)

    ofertas_creadas: List[Oferta] = []
    for conductor_id in conductores_ids:
        oferta = Oferta(
            solicitud_id=str(solicitud.solicitud_id),
            conductor_id=str(conductor_id),
            estado="pendiente",
            creada_en=ahora,
            vence_en=vence_en,
        )
        db.add(oferta)
        ofertas_creadas.append(oferta)

    # rf 5.9 Genera los oferta_id antes de registrar la trazabilidad
    db.flush()
    for oferta in ofertas_creadas:
        registrar_evento_oferta(
            db,
            solicitud_id=oferta.solicitud_id,
            oferta_id=oferta.oferta_id,
            conductor_id=oferta.conductor_id,
            vence_en=vence_en,
            commit=False,
        )

    db.commit()
    for oferta in ofertas_creadas:
        db.refresh(oferta)
        registrar_oferta_ttl(
            oferta_id=str(oferta.oferta_id),
            solicitud_id=str(solicitud.solicitud_id),
            ttl_segundos=PLAZO_OFERTA_SEGUNDOS,
        )

    return LoteOfertasM3(
        solicitud_id=solicitud.solicitud_id,
        origen_latitud=solicitud.origen_latitud,
        origen_longitud=solicitud.origen_longitud,
        destino_latitud=solicitud.destino_latitud,
        destino_longitud=solicitud.destino_longitud,
        tipo_vehiculo=solicitud.tipo_vehiculo,
        ofertas=[
            ItemOfertaM3(oferta_id=o.oferta_id, conductor_id=o.conductor_id)
            for o in ofertas_creadas
        ],
        vence_en=vence_en,
    )


def procesar_ofertas_vencidas(db: Session) -> int:
    """Marca como 'vencida' toda oferta pendiente cuyo vence_en haya expirado."""
    ahora = datetime.now(timezone.utc)
    vencidas = (
        db.query(Oferta)
        .filter(Oferta.estado == "pendiente", Oferta.vence_en <= ahora)
        .all()
    )

    if not vencidas:
        return 0

    for oferta in vencidas:
        oferta.estado = "vencida"

        # RF 5.9
        registrar_evento_vencimiento(
            db,
            solicitud_id=oferta.solicitud_id,
            oferta_id=oferta.oferta_id,
            conductor_id=oferta.conductor_id,
            commit=False,
        )

    db.commit()

    # Métrica 3 de DevOps: registrar desenlace vencida tras el commit
    registrar_oferta_finalizada("vencida", cantidad=len(vencidas))
    return len(vencidas)