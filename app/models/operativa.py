"""Modelos ORM de operativa: inmovilizado, subcuentas, recurrentes y presupuestos (Fase R2)."""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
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


class ActivoInmovilizadoDB(Base):
    __tablename__ = "activo_inmovilizado"
    __table_args__ = (
        CheckConstraint("precio_adquisicion > 0", name="ck_activo_precio_positivo"),
        CheckConstraint("vida_util_anios >= 1", name="ck_activo_vida_util"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    empresa_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("empresa.id"), nullable=True, index=True
    )
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    cuenta_activo: Mapped[str] = mapped_column(String(12), nullable=False, default="217")
    cuenta_amortizacion: Mapped[str] = mapped_column(String(12), nullable=False, default="281")
    cuenta_gasto: Mapped[str] = mapped_column(String(12), nullable=False, default="681")
    fecha_adquisicion: Mapped[str] = mapped_column(String(10), nullable=False)
    precio_adquisicion: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    valor_residual: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    vida_util_anios: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    usuario: Mapped["UsuarioDB"] = relationship()
    empresa: Mapped[Optional["EmpresaDB"]] = relationship()


class SubcuentaPersonalizadaDB(Base):
    __tablename__ = "subcuenta_personalizada"
    __table_args__ = (
        UniqueConstraint("empresa_id", "codigo", name="uq_empresa_subcuenta_codigo"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    empresa_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("empresa.id"), nullable=True, index=True
    )
    codigo: Mapped[str] = mapped_column(String(12), nullable=False)
    descripcion: Mapped[str] = mapped_column(String(150), nullable=False)
    cuenta_padre: Mapped[str] = mapped_column(String(4), nullable=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creada_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    usuario: Mapped["UsuarioDB"] = relationship()
    empresa: Mapped[Optional["EmpresaDB"]] = relationship()


class AsientoRecurrenteDB(Base):
    __tablename__ = "asiento_recurrente"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    empresa_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("empresa.id"), nullable=True, index=True
    )
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    periodicidad: Mapped[str] = mapped_column(String(20), nullable=False, default="mensual")
    concepto_defecto: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    lineas_json: Mapped[str] = mapped_column(String(3000), nullable=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    usuario: Mapped["UsuarioDB"] = relationship()
    empresa: Mapped[Optional["EmpresaDB"]] = relationship()


class PresupuestoPartidaDB(Base):
    __tablename__ = "presupuesto_partida"
    __table_args__ = (
        UniqueConstraint("empresa_id", "anio", "cuenta", name="uq_empresa_anio_cuenta_presupuesto"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    empresa_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("empresa.id"), nullable=True, index=True
    )
    anio: Mapped[int] = mapped_column(Integer, nullable=False, default=2026)
    cuenta: Mapped[str] = mapped_column(String(12), nullable=False)
    descripcion: Mapped[str] = mapped_column(String(100), nullable=False)
    importe_presupuestado: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    usuario: Mapped["UsuarioDB"] = relationship()
    empresa: Mapped[Optional["EmpresaDB"]] = relationship()
