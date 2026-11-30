import pytest

from uuid import uuid4
from fastapi.testclient import TestClient
from app.main import app
from app.auth import validar_token
from app.models.solicitud import Solicitud


CLIENTE_ID = str(uuid4())
CONDUCTOR_ID = str(uuid4())


@pytest.fixture
def cliente_api(db_pruebas):
    # Simula un cliente autenticado.
    app.dependency_overrides[validar_token] = lambda: {
        "sub": CLIENTE_ID,
        "realm_access": {"roles": ["CLIENTE"]}
    }

    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(validar_token, None)


def crear_solicitud(db, estado="pendiente", conductor_id=None):
    # Registra una solicitud directamente en la base de pruebas.
    solicitud = Solicitud(
        cliente_id=CLIENTE_ID,
        origen_latitud=-27.45,
        origen_longitud=-59.02,
        destino_latitud=-27.46,
        destino_longitud=-59.03,
        tipo_vehiculo="AUTO",
        estado=estado,
        conductor_id=conductor_id
    )

    db.add(solicitud)
    db.commit()

    return solicitud.solicitud_id


def test_consultar_solicitud_pendiente(cliente_api, db_pruebas):
    solicitud_id = crear_solicitud(db_pruebas)

    respuesta = cliente_api.get(
        f"/api/v1/solicitudes/{solicitud_id}"
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["solicitud_id"] == solicitud_id
    assert respuesta.json()["estado"] == "pendiente"


def test_consultar_solicitud_asignada(cliente_api, db_pruebas):
    solicitud_id = crear_solicitud(
        db_pruebas,
        estado="asignada",
        conductor_id=CONDUCTOR_ID
    )

    respuesta = cliente_api.get(
        f"/api/v1/solicitudes/{solicitud_id}"
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "asignada"
    assert respuesta.json()["conductor_id"] == CONDUCTOR_ID


def test_consultar_solicitud_inexistente(cliente_api):
    respuesta = cliente_api.get(
        f"/api/v1/solicitudes/{uuid4()}"
    )

    assert respuesta.status_code == 404


def test_consultar_solicitud_ajena(cliente_api, db_pruebas):
    solicitud_id = crear_solicitud(db_pruebas)

    # Simula otro cliente autenticado.
    app.dependency_overrides[validar_token] = lambda: {
        "sub": str(uuid4()),
        "realm_access": {"roles": ["CLIENTE"]}
    }

    respuesta = cliente_api.get(
        f"/api/v1/solicitudes/{solicitud_id}"
    )

    assert respuesta.status_code == 403


def test_consultar_solicitud_sin_token(cliente_api, db_pruebas):
    solicitud_id = crear_solicitud(db_pruebas)

    # Elimina la simulación para comprobar la autenticación real.
    app.dependency_overrides.pop(validar_token, None)

    respuesta = cliente_api.get(
        f"/api/v1/solicitudes/{solicitud_id}"
    )

    assert respuesta.status_code == 401


def test_consultar_solicitud_como_servicio(cliente_api, db_pruebas):
    solicitud_id = crear_solicitud(db_pruebas)

    # Simula un servicio autorizado.
    app.dependency_overrides[validar_token] = lambda: {
        "sub": str(uuid4()),
        "realm_access": {"roles": ["SERVICIO"]}
    }

    respuesta = cliente_api.get(
        f"/api/v1/solicitudes/{solicitud_id}"
    )

    assert respuesta.status_code == 200