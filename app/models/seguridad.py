"""Modelos de seguridad (Fase R6).

``TokenRevocadoDB`` permite revocar un JWT concreto por su ``jti`` sin esperar
a que caduque. La tabla se crea automáticamente con ``Base.metadata.create_all``
en el arranque de la aplicación.
"""
from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class TokenRevocadoDB(Base):
    __tablename__ = "token_revocado"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expira_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revocado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)
