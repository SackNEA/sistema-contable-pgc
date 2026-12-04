"""Modelos ORM de ejercicios pedagógicos y sus soluciones (Fase R2)."""
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class EjercicioDB(Base):
    __tablename__ = "ejercicio"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    tema: Mapped[str] = mapped_column(String(50), nullable=False)
    nivel: Mapped[int] = mapped_column(Integer, nullable=False)
    titulo: Mapped[str] = mapped_column(String(150), nullable=False)
    enunciado: Mapped[str] = mapped_column(String(1000), nullable=False)
    pista: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    explicacion: Mapped[str] = mapped_column(String(2000), nullable=False)
    validado_por: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    profesor_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("usuario.id"), nullable=True
    )
    es_borrador: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    soluciones: Mapped[List["SolucionVarianteDB"]] = relationship(
        back_populates="ejercicio",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="SolucionVarianteDB.variante",
    )


class SolucionVarianteDB(Base):
    __tablename__ = "solucion_variante"
    __table_args__ = (
        UniqueConstraint("ejercicio_id", "variante", name="uq_solucion_ejercicio_variante"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ejercicio_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ejercicio.id", ondelete="CASCADE"), nullable=False
    )
    variante: Mapped[str] = mapped_column(String(10), nullable=False, default="A")

    ejercicio: Mapped["EjercicioDB"] = relationship(back_populates="soluciones")
    lineas: Mapped[List["SolucionLineaDB"]] = relationship(
        back_populates="solucion_variante",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="SolucionLineaDB.posicion",
    )


class SolucionLineaDB(Base):
    __tablename__ = "solucion_linea"
    __table_args__ = (
        CheckConstraint("monto >= 0", name="ck_solucion_linea_monto_no_negativo"),
        CheckConstraint("lado IN ('D', 'H')", name="ck_solucion_linea_lado"),
        UniqueConstraint("variante_id", "lado", "posicion", name="uq_solucion_linea_posicion"),
        {"sqlite_autoincrement": True},
    )

    pk: Mapped[int] = mapped_column(Integer, primary_key=True)
    variante_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("solucion_variante.id", ondelete="CASCADE"), nullable=False
    )
    lado: Mapped[str] = mapped_column(String(1), nullable=False)
    posicion: Mapped[int] = mapped_column(Integer, nullable=False)
    cuenta: Mapped[str] = mapped_column(String(12), nullable=False, default="")
    monto: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))

    solucion_variante: Mapped["SolucionVarianteDB"] = relationship(back_populates="lineas")
