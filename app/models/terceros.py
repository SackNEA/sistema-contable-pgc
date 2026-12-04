"""Modelo ORM de terceros: clientes y proveedores (Fase R2)."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class TerceroDB(Base):
    __tablename__ = "tercero"
    __table_args__ = (
        CheckConstraint("tipo IN ('cliente', 'proveedor')", name="ck_tercero_tipo"),
        CheckConstraint("length(subcuenta) = 7", name="ck_tercero_subcuenta_7_digitos"),
        UniqueConstraint("usuario_id", "subcuenta", name="uq_usuario_tercero_subcuenta"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    subcuenta: Mapped[str] = mapped_column(String(7), nullable=False)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    cif_nif: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    # EMPRESA-TERCERO-INICIO
    empresa_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("empresa.id"), nullable=True, index=True
    )
    # EMPRESA-TERCERO-FIN
    sector: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, default=None)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    usuario: Mapped["UsuarioDB"] = relationship()
