from sqlalchemy import inspect, text

from app.database import engine
from app.models.solicitud import Base, Solicitud
from app.models.oferta import Oferta
from app.models.despacho import HistorialDespacho
from app.models.evento_notificacion import EventoNotificacion
from app.models.trazabilidad import EventoDespacho
from app.models.evento_m6 import EventoM6

Base.metadata.create_all(bind=engine)

inspector = inspect(engine)

columnas = {
    columna["name"]
    for columna in inspector.get_columns("solicitudes")
}

with engine.begin() as conexion:

    if "viaje_id" not in columnas:
        conexion.execute(
            text(
                "ALTER TABLE solicitudes "
                "ADD COLUMN viaje_id VARCHAR(36) NULL"
            )
        )

    if "cuerpo_viaje_m6" not in columnas:
        conexion.execute(
            text(
                "ALTER TABLE solicitudes "
                "ADD COLUMN cuerpo_viaje_m6 JSON NULL"
            )
        )

print("Tablas creadas y actualizadas correctamente")