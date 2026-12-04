"""Modelos ORM de empresas, miembros y auditoría (Fase R2)."""
from datetime import datetime
from typing import List, Optional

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


class EmpresaDB(Base):
    __tablename__ = "empresa"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    es_premium: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    creada_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    miembros: Mapped[List["EmpresaUsuarioDB"]] = relationship(
        back_populates="empresa",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class EmpresaUsuarioDB(Base):
    __tablename__ = "empresa_usuario"
    __table_args__ = (
        CheckConstraint("rol IN ('admin', 'contable', 'lector')", name="ck_empresa_usuario_rol"),
        UniqueConstraint("empresa_id", "usuario_id", name="uq_empresa_usuario"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False, index=True
    )
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rol: Mapped[str] = mapped_column(String(20), nullable=False, default="admin")
    creada_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    empresa: Mapped["EmpresaDB"] = relationship(back_populates="miembros")
    usuario: Mapped["UsuarioDB"] = relationship()


# AUDITORIA-DB-INICIO
class RegistroActividadDB(Base):
    __tablename__ = "registro_actividad"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("empresa.id", ondelete="CASCADE"), nullable=True, index=True
    )
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    accion: Mapped[str] = mapped_column(String(50), nullable=False)
    detalle: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True, default=None)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    empresa: Mapped[Optional["EmpresaDB"]] = relationship()
    usuario: Mapped["UsuarioDB"] = relationship()
# AUDITORIA-DB-FIN
