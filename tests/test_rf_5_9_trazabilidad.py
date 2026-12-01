from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth import validar_token
from app.main import app
from app.models.solicitud import Solicitud
from app.models.trazabilidad import EventoDespacho, TipoEventoDespacho
from app.services.trazabilidad import (
    registrar_evento_aceptacion,
    registrar_evento_busqueda,
    registrar_evento_cancelacion,
    registrar_evento_oferta,
    registrar_evento_rechazo,
    registrar_evento_vencimiento,
)

client = TestClient(app)

# Debe coincidir con el usuario autenticado de conftest.py.
CLIENTE_ID = "11111111-1111-1111-1111-111111111111"
OTRO_CLIENTE_ID = "550e8400-e29b-41d4-a716-446655440000"
CONDUCTOR_ID = "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11"


@pytest.fixture(autouse=True)
def usar_db_pruebas(db_pruebas):
    yield


def _crear_solicitud(db, cliente_id=CLIENTE_ID) -> str:
    solicitud = Solicitud(
        cliente_id=cliente_id,
        origen_latitud=-27.4512,
        origen_longitud=-58.9866,
        destino_latitud=-27.4601,
        destino_longitud=-58.9735,
        tipo_vehiculo="AUTO",
        estado="pendiente",
    )
    db.add(solicitud)
    db.commit()
    db.refresh(solicitud)
    return solicitud.solicitud_id


def test_registra_todos_los_eventos_del_ciclo_de_despacho(db_pruebas):
    solicitud_id = _crear_solicitud(db_pruebas)
    oferta_1 = str(uuid4())
    oferta_2 = str(uuid4())
    oferta_3 = str(uuid4())
    vence_en = datetime.now(timezone.utc) + timedelta(seconds=30)

    registrar_evento_busqueda(
        db_pruebas,
        solicitud_id,
        estado_anterior="pendiente",
        estado_nuevo="buscando",
        cantidad_candidatos=3,
        radio_aplicado_km=5.0,
    )

    registrar_evento_oferta(
        db_pruebas,
        solicitud_id,
        oferta_1,
        CONDUCTOR_ID,
        vence_en=vence_en,
    )

    registrar_evento_rechazo(
        db_pruebas,
        solicitud_id,
        oferta_1,
        CONDUCTOR_ID,
        estado_solicitud="buscando",
        motivo="rechazo_conductor",
    )

    registrar_evento_vencimiento(
        db_pruebas,
        solicitud_id,
        oferta_2,
        CONDUCTOR_ID,
    )

    registrar_evento_aceptacion(
        db_pruebas,
        solicitud_id,
        oferta_3,
        CONDUCTOR_ID,
        estado_anterior="buscando",
        estado_nuevo="asignada",
    )

    registrar_evento_cancelacion(
        db_pruebas,
        solicitud_id,
        estado_anterior="pendiente",
        estado_nuevo="cancelada",
        motivo="cancelacion_cliente",
        commit=True,
    )

    eventos = (
        db_pruebas.query(EventoDespacho)
        .filter(EventoDespacho.solicitud_id == solicitud_id)
        .all()
    )

    tipos_registrados = [e.tipo_evento for e in eventos]

    assert tipos_registrados == [
        TipoEventoDespacho.BUSQUEDA.value,
        TipoEventoDespacho.OFERTA.value,
        TipoEventoDespacho.RECHAZO.value,
        TipoEventoDespacho.VENCIMIENTO.value,
        TipoEventoDespacho.ACEPTACION.value,
        TipoEventoDespacho.CANCELACION.value,
    ]


def test_endpoint_consulta_trazabilidad_y_filtra_por_tipo(db_pruebas):
    solicitud_id = _crear_solicitud(db_pruebas)
    oferta_id = str(uuid4())

    registrar_evento_busqueda(
        db_pruebas,
        solicitud_id,
        cantidad_candidatos=1,
    )

    registrar_evento_oferta(
        db_pruebas,
        solicitud_id,
        oferta_id,
        CONDUCTOR_ID,
        commit=True,
    )

    res_todas = client.get(
        f"/api/v1/solicitudes/{solicitud_id}/trazabilidad"
    )

    assert res_todas.status_code == 200

    cuerpo_todas = res_todas.json()

    assert cuerpo_todas["solicitud_id"] == solicitud_id
    assert cuerpo_todas["total_eventos"] == 2

    assert sorted(
        e["tipo_evento"] for e in cuerpo_todas["eventos"]
    ) == ["busqueda", "oferta"]

    res_filtrada = client.get(
        f"/api/v1/solicitudes/{solicitud_id}/trazabilidad",
        params={"tipo_evento": "oferta"},
    )

    assert res_filtrada.status_code == 200

    cuerpo_filtrada = res_filtrada.json()

    assert cuerpo_filtrada["total_eventos"] == 1
    assert cuerpo_filtrada["eventos"][0]["oferta_id"] == oferta_id
    assert cuerpo_filtrada["eventos"][0]["conductor_id"] == CONDUCTOR_ID


def test_endpoint_trazabilidad_solicitud_inexistente_devuelve_404():
    res = client.get(
        f"/api/v1/solicitudes/{uuid4()}/trazabilidad"
    )

    assert res.status_code == 404


# Pruebas de seguridad (RNF-12).


def test_trazabilidad_cliente_ajeno_devuelve_403(db_pruebas):
    solicitud_id = _crear_solicitud(
        db_pruebas,
        cliente_id=OTRO_CLIENTE_ID,
    )

    autenticacion_original = app.dependency_overrides[validar_token]

    # Simular un usuario exclusivamente CLIENTE.
    app.dependency_overrides[validar_token] = lambda: {
        "sub": CLIENTE_ID,
        "realm_access": {"roles": ["CLIENTE"]},
    }

    try:
        res = client.get(
            f"/api/v1/solicitudes/{solicitud_id}/trazabilidad"
        )

        assert res.status_code == 403

    finally:
        app.dependency_overrides[validar_token] = autenticacion_original

def test_trazabilidad_sin_token_devuelve_401(db_pruebas):
    solicitud_id = _crear_solicitud(db_pruebas)

    # Desactivar temporalmente la autenticación simulada.
    autenticacion_original = app.dependency_overrides.pop(
        validar_token
    )

    try:
        res = client.get(
            f"/api/v1/solicitudes/{solicitud_id}/trazabilidad"
        )

        assert res.status_code == 401

    finally:
        app.dependency_overrides[validar_token] = autenticacion_original


@pytest.mark.parametrize("rol", ["OPERADOR", "SERVICIO"])
def test_trazabilidad_usuario_autorizado(db_pruebas, rol):
    solicitud_id = _crear_solicitud(
        db_pruebas,
        cliente_id=OTRO_CLIENTE_ID,
    )

    autenticacion_original = app.dependency_overrides[validar_token]

    app.dependency_overrides[validar_token] = lambda: {
        "sub": CLIENTE_ID,
        "realm_access": {"roles": [rol]},
    }

    try:
        res = client.get(
            f"/api/v1/solicitudes/{solicitud_id}/trazabilidad"
        )

        assert res.status_code == 200
        assert res.json()["solicitud_id"] == solicitud_id

    finally:
        app.dependency_overrides[validar_token] = autenticacion_original


def test_trazabilidad_conductor_sin_permiso(db_pruebas):
    solicitud_id = _crear_solicitud(db_pruebas)

    autenticacion_original = app.dependency_overrides[validar_token]

    app.dependency_overrides[validar_token] = lambda: {
        "sub": CONDUCTOR_ID,
        "realm_access": {"roles": ["CONDUCTOR"]},
    }

    try:
        res = client.get(
            f"/api/v1/solicitudes/{solicitud_id}/trazabilidad"
        )

        assert res.status_code == 403

    finally:
        app.dependency_overrides[validar_token] = autenticacion_original