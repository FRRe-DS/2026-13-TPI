from opentelemetry import metrics

_meter = metrics.get_meter("m5.despacho")

# Métrica 1: Tiempo total desde creación de solicitud hasta asignación (Histograma)
tiempo_asignacion_hist = _meter.create_histogram(
    name="m5.solicitud.tiempo_asignacion",
    unit="s",
    description="Tiempo transcurrido desde la creacion de la solicitud hasta la asignacion",
)

# Métrica 2: Desenlace final de solicitudes (Contador)
solicitudes_cerradas_counter = _meter.create_counter(
    name="m5.solicitudes.cerradas",
    description="Cantidad de solicitudes finalizadas por estado terminal",
)

# Métrica 2: Cantidad de solicitudes creadas (Contador)
solicitudes_creadas_counter = _meter.create_counter(
    name="m5.solicitudes.creadas",
    description="Cantidad de solicitudes registradas exitosamente",
)

# Métrica 3: Desenlace final de ofertas (Contador)
ofertas_finalizadas_counter = _meter.create_counter(
    name="m5.ofertas.finalizadas",
    description="Cantidad de ofertas finalizadas por desenlace",
)


def registrar_tiempo_asignacion(
    segundos: float,
    origen: str,
    tipo_vehiculo: str,
) -> None:
    """
    Registra el tiempo transcurrido desde la creación
    de la solicitud hasta su asignación.

    Origen: 'inmediata' o 'reserva'.
    Tipo de vehículo: 'auto' o 'moto'.
    """
    if segundos >= 0:
        tiempo_asignacion_hist.record(
            segundos,
            {
                "m5.impl": "G13",
                "origen": origen,
                "tipo_vehiculo": tipo_vehiculo.lower(),
            },
        )

def registrar_solicitud_cerrada(
    resultado: str,
    origen: str,
    tipo_vehiculo: str,
) -> None:
    """
    Registra el cierre de una solicitud.

    Resultado: 'asignada', 'sin_disponibilidad' o 'cancelada'.
    Origen: 'inmediata' o 'reserva'.
    Tipo de vehículo: 'auto' o 'moto'.
    """
    solicitudes_cerradas_counter.add(
        1,
        {
            "m5.impl": "G13",
            "resultado": resultado,
            "origen": origen,
            "tipo_vehiculo": tipo_vehiculo.lower(),
        },
    )

def registrar_oferta_finalizada(resultado: str, cantidad: int = 1) -> None:
    """
    Registra el desenlace de una o más ofertas.
    Valores válidos para `resultado`: 'aceptada', 'rechazada', 'vencida', 'cancelada'.
    """
    if cantidad > 0:
        ofertas_finalizadas_counter.add(
            cantidad, {"resultado": resultado, "m5.impl": "G13"}
        )

def registrar_solicitud_creada(origen: str, tipo_vehiculo: str) -> None:
    """
    Registra la creación exitosa de una solicitud.

    Origen: 'inmediata' o 'reserva'.
    Tipo de vehículo: 'auto' o 'moto'.

    Debe invocarse después de confirmar la persistencia
    de una nueva solicitud mediante db.commit().
    """
    solicitudes_creadas_counter.add(
        1,
        {
            "m5.impl": "G13",
            "origen": origen,
            "tipo_vehiculo": tipo_vehiculo.lower(),
        },
    )

tiempo_asignacion_hist = _meter.create_histogram(
    name="m5.solicitud.tiempo_asignacion",
    unit="s",
    description="Tiempo transcurrido desde la creacion de la solicitud hasta la asignacion",
    explicit_bucket_boundaries_advisory=[
        0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 600
    ],
)