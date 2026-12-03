import os
import time
from functools import lru_cache
from typing import Optional
import jwt
import httpx

from jwt import PyJWKClient
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials


KEYCLOAK_ISSUER = os.getenv("KEYCLOAK_ISSUER")
KEYCLOAK_AUDIENCE = os.getenv("KEYCLOAK_AUDIENCE")
# Credenciales de M5 para autenticarse ante Keycloak.
KEYCLOAK_CLIENT_ID = os.getenv("KEYCLOAK_CLIENT_ID")
KEYCLOAK_CLIENT_SECRET = os.getenv("KEYCLOAK_CLIENT_SECRET")
KEYCLOAK_INTERNAL_URL = os.getenv("KEYCLOAK_INTERNAL_URL", KEYCLOAK_ISSUER)

security = HTTPBearer(auto_error=False)

_cache_token_servicio: dict = {"access_token": None, "expira_en": 0.0}


def _get_jwks_client(jwks_base_url: str = KEYCLOAK_INTERNAL_URL) -> PyJWKClient:
    return PyJWKClient(f"{jwks_base_url}/protocol/openid-connect/certs")


# Esta función verifica la autenticidad y vigencia del token y devuelve sus datos.
def validar_token(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Token requerido")

    if not KEYCLOAK_ISSUER or not KEYCLOAK_AUDIENCE:
        raise HTTPException(status_code=503, detail="M1 no configurado")

    try:
        jwks_client = _get_jwks_client(KEYCLOAK_INTERNAL_URL)
        token = credentials.credentials
        signing_key = jwks_client.get_signing_key_from_jwt(token)

        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=KEYCLOAK_AUDIENCE,
            issuer=KEYCLOAK_ISSUER,
            options={"require": ["exp", "sub"]}
        )

    except jwt.PyJWKClientConnectionError:
        raise HTTPException(status_code=503, detail="M1 no disponible")

    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Token inválido")


def validar_token_opcional(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> Optional[dict]:
    if credentials is None:
        return None
    return validar_token(credentials)

def _extraer_roles(payload: dict) -> list[str]:
    realm_roles = payload.get("realm_access", {}).get("roles", [])
    root_roles = payload.get("roles", [])
    roles = []
    for r in (*realm_roles, *root_roles):
        if isinstance(r, str) and r not in roles:
            roles.append(r)
    return roles

def _exigir_roles(payload: dict, *permitidos: str, detalle: str) -> dict:
    if not set(_extraer_roles(payload)) & set(permitidos):
        raise HTTPException(status_code=403, detail=detalle)
    return payload

def validar_cliente(payload: dict = Depends(validar_token)):
    # Obtiene los roles del usuario desde el JWT.
    roles = _extraer_roles(payload)
    # Solo los usuarios con rol CLIENTE pueden solicitar viajes.
    if "CLIENTE" not in roles:
        raise HTTPException(
            status_code=403,
            detail="El usuario no tiene permisos para solicitar viajes",
        )
    return payload

def validar_servicio(payload: dict = Depends(validar_token)):
    return _exigir_roles(payload, "SERVICIO",
                         detalle="Se requiere un token de servicio autorizado")

def validar_conductor(payload: dict = Depends(validar_token)):
    return _exigir_roles(payload, "CONDUCTOR",
                         detalle="El usuario no tiene permisos de conductor")


def obtener_token_servicio() -> str:
    # Verifica que las credenciales estén configuradas.
    if not all([KEYCLOAK_ISSUER, KEYCLOAK_CLIENT_ID, KEYCLOAK_CLIENT_SECRET]):
        raise HTTPException(503, "M1 no configurado")

    ahora = time.time()
    if _cache_token_servicio["access_token"] and ahora < _cache_token_servicio["expira_en"]:
        return _cache_token_servicio["access_token"]

    # Solicita un JWT propio de M5 mediante Client Credentials.
    try:
        respuesta = httpx.post(
            f"{KEYCLOAK_INTERNAL_URL}/protocol/openid-connect/token",
            data={
                "grant_type": "client_credentials",
                "client_id": KEYCLOAK_CLIENT_ID,
                "client_secret": KEYCLOAK_CLIENT_SECRET
            },
            timeout=5.0
        )
        respuesta.raise_for_status()
        datos = respuesta.json()

        token = datos["access_token"]
        expires_in = int(datos.get("expires_in", 60))
        _cache_token_servicio["access_token"] = token
        _cache_token_servicio["expira_en"] = ahora + max(expires_in - 10, 5)
        return token

    except (httpx.HTTPError, KeyError, ValueError):
        raise HTTPException(503, "No se pudo obtener el token de M5")


def validar_cliente_opcional(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if credentials is None:
        return None
    payload = validar_token(credentials)
    return validar_cliente(payload)

def puede_consultar_solicitud(usuario: dict, solicitud) -> bool:
    roles = set(_extraer_roles(usuario))
    if roles & {"OPERADOR", "SERVICIO"}:
        return True
    es_titular = str(solicitud.cliente_id).lower() == str(usuario.get("sub", "")).lower()
    return "CLIENTE" in roles and es_titular