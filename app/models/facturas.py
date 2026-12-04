"""Modelo ORM de facturas emitidas y recibidas (Fase R2)."""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class FacturaDB(Base):
    __tablename__ = "factura"
    __table_args__ = (
        CheckConstraint("tipo IN ('emitida', 'recibida')", name="ck_factura_tipo"),
        CheckConstraint("base_imponible > 0", name="ck_factura_base_positiva"),
        CheckConstraint("asiento_num >= 1", name="ck_factura_asiento_num"),
        UniqueConstraint("hoja_id", "asiento_num", name="uq_factura_hoja_asiento_num"),
        Index("ix_factura_hoja_fecha", "hoja_id", "fecha"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hoja_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("hoja.pk", ondelete="CASCADE"), nullable=False, index=True
    )
    tercero_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tercero.id"), nullable=False, index=True
    )
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    numero_factura: Mapped[str] = mapped_column(String(40), nullable=False)
    fecha: Mapped[str] = mapped_column(String(10), nullable=False)
    concepto: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    base_imponible: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    tipo_iva: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    cuota_iva: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cuenta_contrapartida: Mapped[str] = mapped_column(String(12), nullable=False)
    asiento_num: Mapped[int] = mapped_column(Integer, nullable=False)
    # EMPRESA-FACTURA-INICIO
    empresa_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("empresa.id"), nullable=True, index=True
    )
    # EMPRESA-FACTURA-FIN
    hash_registro: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, default=None)
    hash_anterior: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, default=None)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    usuario: Mapped["UsuarioDB"] = relationship()
    hoja: Mapped["HojaDB"] = relationship()
    tercero: Mapped["TerceroDB"] = relationship()
