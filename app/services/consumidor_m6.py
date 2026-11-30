import json
import logging
import os
from threading import Event

import pika

logger = logging.getLogger(__name__)


def consumir_eventos_m6(detener: Event, procesar_evento):
    """Consume eventos de cancelación publicados por M6."""

    url = os.getenv("RABBITMQ_URL")

    if not url:
        logger.info("RabbitMQ no configurado")
        return

    cola = os.getenv(
        "RABBITMQ_QUEUE",
        "m5.g13.trip.cancelled"
    )

    while not detener.is_set():

        conexion = None

        try:
            parametros = pika.URLParameters(url)
            parametros.heartbeat = 60
            parametros.socket_timeout = 5
            parametros.blocked_connection_timeout = 10

            conexion = pika.BlockingConnection(parametros)
            canal = conexion.channel()

            # Exchange compartido con M6.
            canal.exchange_declare(
                exchange="m6.events",
                exchange_type="topic",
                durable=True
            )

            # Cola exclusiva de nuestra implementación.
            canal.queue_declare(
                queue=cola,
                durable=True
            )

            canal.queue_bind(
                exchange="m6.events",
                queue=cola,
                routing_key="trip.cancelled"
            )

            canal.basic_qos(prefetch_count=1)

            logger.info("Consumidor M6 conectado: cola=%s", cola)

            for metodo, propiedades, cuerpo in canal.consume(
                cola,
                inactivity_timeout=1,
                auto_ack=False
            ):

                if detener.is_set():
                    break

                if metodo is None:
                    continue

                try:
                    evento = json.loads(cuerpo)

                    if evento.get("eventType") != "TripCancelled":
                        raise ValueError("Tipo de evento inválido")

                    procesar_evento(evento)

                    # Confirma únicamente eventos procesados.
                    canal.basic_ack(metodo.delivery_tag)

                except (ValueError, KeyError, TypeError):
                    logger.exception("Evento M6 inválido")

                    canal.basic_nack(
                        metodo.delivery_tag,
                        requeue=False
                    )

                except Exception:
                    logger.exception("Error al procesar evento M6")

                    canal.basic_nack(
                        metodo.delivery_tag,
                        requeue=True
                    )

                    detener.wait(5)

        except Exception:
            logger.exception("Error de conexión con RabbitMQ")

        finally:
            if conexion is not None and conexion.is_open:
                try:
                    conexion.close()
                except Exception:
                    logger.exception("Error al cerrar RabbitMQ")

        detener.wait(5)