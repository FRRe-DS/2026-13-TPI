import os
import time
import httpx

from uuid import UUID


class ErrorIntegracionM6(Exception):
    """Error de comunicación con el módulo M6."""


def crear_viaje(
    cuerpo: dict,
    token_servicio: str,
) -> str:
    """Crea un viaje en M6 y devuelve su identificador."""

    base_url = os.getenv("M6_URL")

    if not base_url:
        raise ErrorIntegracionM6("M6 no configurado")

    url = f"{base_url.rstrip('/')}/api/v1/trips"

    cabeceras = {
        "Authorization": f"Bearer {token_servicio}",
        "X-Correlation-Id": cuerpo["requestId"],
    }

    ultimo_error = "M6 no disponible"

    # Hasta tres intentos conservando el mismo requestId
    # y el mismo cuerpo para garantizar la idempotencia.
    for intento in range(3):

        try:
            respuesta = httpx.post(
                url,
                json=cuerpo,
                headers=cabeceras,
                timeout=5.0,
            )

            # 201: viaje creado.
            # 200: viaje existente por idempotencia.
            if respuesta.status_code in (200, 201):
                try:
                    return str(UUID(respuesta.json()["id"]))
                except (KeyError, ValueError, TypeError):
                    raise ErrorIntegracionM6(
                        "M6 devolvió un identificador inválido"
                    )

            ultimo_error = (
                f"M6 respondió HTTP {respuesta.status_code}"
            )

            # No reintentar errores de datos, permisos
            # o conflictos de idempotencia.
            if respuesta.status_code not in (
                408, 429, 500, 502, 503, 504
            ):
                raise ErrorIntegracionM6(ultimo_error)

        except httpx.RequestError:
            ultimo_error = "M6 no disponible"

        if intento < 2:
            time.sleep(0.5)

    raise ErrorIntegracionM6(ultimo_error)