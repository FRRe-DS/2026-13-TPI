import os
from typing import Optional
import redis
from redis.exceptions import RedisError

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))

redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    db=0,
    decode_responses=True,
    socket_connect_timeout=2,
    socket_timeout=2,
)


def verificar_conexion_redis() -> bool:
    """Comprueba conectividad con Redis para /health/ready."""
    try:
        return bool(redis_client.ping())
    except RedisError:
        return False


# ── RF-5.4: Estado efímero y vencimiento con TTL de 30 segundos ─────────────

def registrar_oferta_ttl(oferta_id: str, solicitud_id: str, ttl_segundos: int = 30) -> None:
    """Almacena la oferta activa en Redis con expiración automática (EX)."""
    try:
        redis_client.set(f"oferta:activa:{oferta_id}", str(solicitud_id), ex=ttl_segundos)
    except RedisError:
        pass


def oferta_sigue_vigente_en_cache(oferta_id: str) -> Optional[bool]:
    """
    Devuelve True si la clave sigue vigente, False si expiró/fue invalidada,
    o None si Redis no respondió (para validar contra MySQL).
    """
    try:
        return redis_client.exists(f"oferta:activa:{oferta_id}") == 1
    except RedisError:
        return None


def invalidar_oferta_en_cache(oferta_id: str) -> None:
    """Elimina la clave cuando la oferta es aceptada, rechazada o cancelada."""
    try:
        redis_client.delete(f"oferta:activa:{oferta_id}")
    except RedisError:
        pass


# ── RF-5.6: Lock atómico para evitar doble asignación concurrente ───────────

def adquirir_lock_asignacion(solicitud_id: str, ttl_segundos: int = 10) -> bool:
    """Toma un candado exclusivo (SET NX EX) durante la asignación de una solicitud."""
    try:
        return bool(redis_client.set(f"lock:asignacion:{solicitud_id}", "1", nx=True, ex=ttl_segundos))
    except RedisError:
        return True


def liberar_lock_asignacion(solicitud_id: str) -> None:
    """Libera el candado de asignación tras confirmar o revertir en MySQL."""
    try:
        redis_client.delete(f"lock:asignacion:{solicitud_id}")
    except RedisError:
        pass