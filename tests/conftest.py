import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import obtener_db
from app.main import app
from app.models.solicitud import Base
from app.auth import validar_token, validar_cliente, validar_conductor

from redis.exceptions import RedisError

# Base de datos SQLite en memoria para tests aislados
SQLITE_DATABASE_URL = "sqlite:///:memory:"

test_engine = create_engine(
    SQLITE_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def _fake_usuario_autenticado():
    return {
        "sub": "11111111-1111-1111-1111-111111111111",
        "email": "test@g13.local",
        "realm_access": {"roles": ["CLIENTE", "CONDUCTOR", "SERVICIO"]},
    }


@pytest.fixture(autouse=True)
def mock_autenticacion():
    """Simula un usuario autenticado con roles CLIENTE y CONDUCTOR en todos los tests."""
    app.dependency_overrides[validar_token] = _fake_usuario_autenticado
    app.dependency_overrides[validar_cliente] = _fake_usuario_autenticado
    app.dependency_overrides[validar_conductor] = _fake_usuario_autenticado
    yield
    app.dependency_overrides.pop(validar_token, None)
    app.dependency_overrides.pop(validar_cliente, None)
    app.dependency_overrides.pop(validar_conductor, None)


@pytest.fixture(autouse=True)
def inicializar_tablas():
    """Crea todas las tablas antes de cada test y las elimina al finalizar."""
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def db_pruebas():
    sesion = TestSessionLocal()
    app.dependency_overrides[obtener_db] = lambda: sesion
    try:
        yield sesion
    finally:
        app.dependency_overrides.pop(obtener_db, None)
        sesion.close()


@pytest.fixture
def concurrencia_db(tmp_path):
    """Base SQLite en archivo: cada request usa su propia sesión y conexión."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'concurrencia.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=engine)
    SesionConcurrente = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def obtener_db_concurrente():
        sesion = SesionConcurrente()
        try:
            yield sesion
        finally:
            sesion.close()

    app.dependency_overrides[obtener_db] = obtener_db_concurrente
    try:
        yield SesionConcurrente
    finally:
        app.dependency_overrides.pop(obtener_db, None)
        engine.dispose()

@pytest.fixture(autouse=True)
def redis_no_disponible(request, monkeypatch):
    """Simula Redis caído, salvo en los tests que prueban Redis real (test_redis_*)."""
    if request.node.name.startswith("test_redis_"):
        return

    class _RedisCaido:
        def __getattr__(self, _nombre):
            def _falla(*args, **kwargs):
                raise RedisError("Redis no disponible en tests")
            return _falla

    monkeypatch.setattr("app.cache.redis_client.redis_client", _RedisCaido())