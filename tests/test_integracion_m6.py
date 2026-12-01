from uuid import uuid4
from unittest.mock import Mock

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.models.solicitud import Solicitud
from app.models.evento_m6 import EventoM6
from app.services import eventos_m6, clientes_m6


@pytest.mark.parametrize('actor,motivo,redespacho,esperado', [
    ('DRIVER', 'VEHICLE_PROBLEM', True, True),
    ('DRIVER', 'CLIENT_NO_SHOW', False, False),
    ('CLIENT', 'OTHER', False, False),
])
def test_cancelacion_m6(db_pruebas, monkeypatch, actor, motivo, redespacho, esperado):
    ids = [str(uuid4()) for _ in range(5)]
    solicitud_id, viaje_id, cliente_id, conductor_id, evento_id = ids
    db_pruebas.add(Solicitud(solicitud_id=solicitud_id, viaje_id=viaje_id,
        cliente_id=cliente_id, conductor_id=conductor_id, estado='asignada',
        tipo_vehiculo='AUTO', origen_latitud=-27.45, origen_longitud=-58.98,
        destino_latitud=-27.46, destino_longitud=-58.97))
    db_pruebas.commit()
    monkeypatch.setattr(eventos_m6, 'SessionLocal', sessionmaker(bind=db_pruebas.get_bind()))
    buscar = Mock()
    monkeypatch.setattr(eventos_m6, 'iniciar_busqueda', buscar)
    evento = dict(eventId=evento_id, tripId=viaje_id, eventVersion=1,
        eventType='TripCancelled', occurredAt='2026-11-30T19:00:00Z',
        payload=dict(requestId=solicitud_id, clientId=cliente_id,
            driverId=conductor_id, cancelledBy=actor, reason=motivo,
            previousState='PENDING_ARRIVAL', requiresRedispatch=redespacho))
    eventos_m6.procesar_cancelacion_m6(evento)
    eventos_m6.procesar_cancelacion_m6(evento)
    db_pruebas.expire_all()
    assert db_pruebas.get(Solicitud, solicitud_id).estado == 'cancelada'
    registros = db_pruebas.scalars(select(EventoM6)).all()
    assert len(registros) == 1
    solicitudes = db_pruebas.scalars(select(Solicitud)).all()
    assert len(solicitudes) == (2 if esperado else 1)
    assert buscar.call_count == int(esperado)
    if esperado:
        nueva = db_pruebas.get(Solicitud, registros[0].nueva_solicitud_id)
        assert nueva.solicitud_id != solicitud_id
        assert nueva.estado == 'pendiente'
        assert nueva.conductor_id is None


@pytest.mark.parametrize('status', [200, 201])
def test_crear_viaje_m6(monkeypatch, status):
    viaje_id = str(uuid4())
    cuerpo = {'requestId': str(uuid4())}
    monkeypatch.setenv('M6_URL', 'http://m6.test')
    respuesta = Mock(status_code=status)
    respuesta.json.return_value = {'id': viaje_id}
    post = Mock(return_value=respuesta)
    monkeypatch.setattr(clientes_m6.httpx, 'post', post)
    assert clientes_m6.crear_viaje(cuerpo, 'token-prueba') == viaje_id
    assert post.call_args.args[0] == 'http://m6.test/api/v1/trips'
    assert post.call_args.kwargs['json'] == cuerpo
    assert post.call_args.kwargs['headers']['Authorization'] == 'Bearer token-prueba'
