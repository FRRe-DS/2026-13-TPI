import os
import time
import httpx

from datetime import datetime, timezone
from app.schemas.oferta import LoteOfertasM3
from uuid import UUID


class ErrorIntegracionM3(Exception):
    """Error de comunicación con el módulo M3."""


def enviar_lote_ofertas(
    lote: LoteOfertasM3,
    token_servicio: str,
) -> None:
    """Envía a M3 las ofertas generadas para una solicitud."""

    base_url = os.getenv("M3_URL")

    if not base_url:
        raise ErrorIntegracionM3("M3 no configurado")

    url = f"{base_url.rstrip('/')}/api/v1/solicitudes/ofertas/lotes"

    # Conservar el mismo cuerpo durante todos los reintentos.
    cuerpo = lote.model_dump(mode="json")

    cabeceras = {
        "Authorization": f"Bearer {token_servicio}"
    }

    ultimo_error = "El lote venció antes de completar el envío"

    # Realizar hasta tres intentos mientras el lote siga vigente.
    for intento in range(3):

        segundos_restantes = (
            lote.vence_en - datetime.now(timezone.utc)
        ).total_seconds()

        if segundos_restantes <= 0:
            break

        try:
            respuesta = httpx.post(
                url,
                json=cuerpo,
                headers=cabeceras,
                timeout=min(5.0, segundos_restantes),
            )

            if respuesta.status_code == 200:
                return

            ultimo_error = (
                f"M3 respondió HTTP {respuesta.status_code}"
            )

            # No reintentar errores que requieren corregir la petición.
            if respuesta.status_code not in (408, 429, 500, 502, 503, 504):
                raise ErrorIntegracionM3(ultimo_error)

        except httpx.RequestError:
            ultimo_error = "M3 no disponible"

        if intento < 2:
            time.sleep(0.5)

    raise ErrorIntegracionM3(ultimo_error)

def obtener_vehiculo_activo(
    conductor_id: str,
    token_servicio: str,
) -> str:
    """Consulta el identificador del vehículo activo del conductor."""

    base_url = os.getenv("M3_URL")

    if not base_url:
        raise ErrorIntegracionM3("M3 no configurado")

    url = (
        f"{base_url.rstrip('/')}/api/v1/"
        f"conductores/{conductor_id}/estado"
    )

    cabeceras = {
        "Authorization": f"Bearer {token_servicio}"
    }

    try:
        respuesta = httpx.get(
            url,
            headers=cabeceras,
            timeout=5.0,
        )

        respuesta.raise_for_status()

        vehiculo_id = respuesta.json().get("id_vehiculo_activo")

        # El conductor debe tener un vehículo activo.
        if not vehiculo_id:
            raise ErrorIntegracionM3(
                "El conductor no tiene un vehículo activo"
            )

        return str(UUID(str(vehiculo_id)))

    except httpx.HTTPError as error:
        raise ErrorIntegracionM3(
            "No se pudo consultar el vehículo activo en M3"
        ) from error

    except (ValueError, TypeError) as error:
        raise ErrorIntegracionM3(
            "M3 devolvió un identificador de vehículo inválido"
        ) from error