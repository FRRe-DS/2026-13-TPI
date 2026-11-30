import time
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.auth import validar_token
from app.cache.redis_client import (
    verificar_conexion_redis,
    registrar_oferta_ttl,
    oferta_sigue_vigente_en_cache,
    invalidar_oferta_en_cache,
    adquirir_lock_asignacion,
    liberar_lock_asignacion,
)

client = TestClient(app)

requiere_redis = pytest.mark.skipif(
    not verificar_conexion_redis(),
    reason="Redis no disponible en este entorno",
)


# ── Tests de Seguridad (RNF-12 / Keycloak) ──────────────────────────────────

def test_endpoint_protegido_sin_token_devuelve_401():
    override_previo = app.dependency_overrides.pop(validar_token, None)
    try:
        resp = client.get(f"/api/v1/conductores/{uuid4()}/ofertas")
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Token requerido"
    finally:
        if override_previo:
            app.dependency_overrides[validar_token] = override_previo


def test_conductor_no_puede_ver_ofertas_de_otro_conductor():
    conductor_autenticado = str(uuid4())
    otro_conductor = str(uuid4())

    override_previo = app.dependency_overrides.get(validar_token)
    app.dependency_overrides[validar_token] = lambda: {
        "sub": conductor_autenticado,
        "realm_access": {"roles": ["CONDUCTOR"]},
    }
    try:
        resp = client.get(f"/api/v1/conductores/{otro_conductor}/ofertas")
        assert resp.status_code == 403
    finally:
        if override_previo:
            app.dependency_overrides[validar_token] = override_previo


# ── Tests de Redis: TTL e Invalidación y Lock (RNF-11) ──────────────────────

@requiere_redis
def test_redis_ttl_oferta_expira_automaticamente():
    oferta_id = str(uuid4())
    solicitud_id = str(uuid4())

    registrar_oferta_ttl(oferta_id, solicitud_id, ttl_segundos=2)
    assert oferta_sigue_vigente_en_cache(oferta_id) is True

    time.sleep(2.5)
    assert oferta_sigue_vigente_en_cache(oferta_id) is False


@requiere_redis
def test_redis_invalidacion_y_lock_asignacion():
    oferta_id = str(uuid4())
    solicitud_id = str(uuid4())

    registrar_oferta_ttl(oferta_id, solicitud_id, ttl_segundos=30)
    invalidar_oferta_en_cache(oferta_id)
    assert oferta_sigue_vigente_en_cache(oferta_id) is False

    assert adquirir_lock_asignacion(solicitud_id, ttl_segundos=10) is True
    assert adquirir_lock_asignacion(solicitud_id, ttl_segundos=10) is False
    liberar_lock_asignacion(solicitud_id)
    assert adquirir_lock_asignacion(solicitud_id, ttl_segundos=10) is True
    liberar_lock_asignacion(solicitud_id)