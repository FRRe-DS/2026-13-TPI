from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.solicitud import Base


class EventoM6(Base):
    __tablename__ = "eventos_m6"

    evento_id: Mapped[str] = mapped_column(
        String(36), primary_key=True
    )

    viaje_id: Mapped[str] = mapped_column(
        String(36), unique=True, nullable=False
    )

    nueva_solicitud_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True
    )