"""Modelo ORM de usuarios (Fase R2)."""
from datetime import datetime
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class UsuarioDB(Base):
    __tablename__ = "usuario"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True, nullable=False)
    nombre: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    rol: Mapped[str] = mapped_column(String(20), nullable=False, default="alumno")
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ultimo_acceso: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    consentimiento_rgpd_en: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    reset_token: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, default=None)
    reset_token_expira: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    # TOTP-DB-INICIO
    totp_secret: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, default=None)
    totp_activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    # TOTP-DB-FIN
    # Modo Demo (acceso en 1 clic sin registro). Las cuentas demo se aíslan,
    # no pueden usar funciones de profesor/admin y se borran a las 24 h.
    es_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")

    hojas: Mapped[List["HojaDB"]] = relationship(
        back_populates="usuario",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
