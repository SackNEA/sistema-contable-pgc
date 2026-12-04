"""Modelos ORM del diario contable: hojas, asientos y líneas (Fase R2)."""
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class HojaDB(Base):
    __tablename__ = "hoja"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_hoja_version"),
        UniqueConstraint("usuario_id", "id", name="uq_usuario_hoja_id"),
        {"sqlite_autoincrement": True},
    )

    pk: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    id: Mapped[int] = mapped_column(Integer, nullable=False)
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    ultimo_num_asiento: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # EMPRESA-HOJA-INICIO
    empresa_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("empresa.id"), nullable=True, index=True
    )
    # EMPRESA-HOJA-FIN
    creada_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    actualizada_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    usuario: Mapped["UsuarioDB"] = relationship(back_populates="hojas")
    asientos: Mapped[List["AsientoDB"]] = relationship(
        back_populates="hoja",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AsientoDB.posicion",
    )


class AsientoDB(Base):
    __tablename__ = "asiento"
    __table_args__ = (
        UniqueConstraint("hoja_id", "num", name="uq_asiento_hoja_num"),
        {"sqlite_autoincrement": True},
    )

    pk: Mapped[int] = mapped_column(Integer, primary_key=True)
    hoja_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("hoja.pk", ondelete="CASCADE"), nullable=False
    )
    num: Mapped[int] = mapped_column(Integer, nullable=False)
    posicion: Mapped[int] = mapped_column(Integer, nullable=False)
    fecha: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    concepto: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    anula_a: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None)

    hoja: Mapped["HojaDB"] = relationship(back_populates="asientos")
    lineas: Mapped[List["LineaDB"]] = relationship(
        back_populates="asiento",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="LineaDB.posicion",
    )


class LineaDB(Base):
    __tablename__ = "linea"
    __table_args__ = (
        CheckConstraint("monto >= 0", name="ck_linea_monto_no_negativo"),
        CheckConstraint("lado IN ('D', 'H')", name="ck_linea_lado"),
        UniqueConstraint("asiento_pk", "lado", "posicion", name="uq_linea_posicion"),
        {"sqlite_autoincrement": True},
    )

    pk: Mapped[int] = mapped_column(Integer, primary_key=True)
    asiento_pk: Mapped[int] = mapped_column(
        Integer, ForeignKey("asiento.pk", ondelete="CASCADE"), nullable=False
    )
    lado: Mapped[str] = mapped_column(String(1), nullable=False)
    posicion: Mapped[int] = mapped_column(Integer, nullable=False)
    cuenta: Mapped[str] = mapped_column(String(12), nullable=False, default="")
    monto: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))

    asiento: Mapped["AsientoDB"] = relationship(back_populates="lineas")
