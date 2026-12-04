"""Modelos ORM del módulo profesor: grupos, inscripciones, intentos y tareas (Fase R2)."""
from datetime import datetime
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


# PROFESOR-DB-INICIO
class GrupoClaseDB(Base):
    __tablename__ = "grupo_clase"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profesor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    codigo_acceso: Mapped[str] = mapped_column(String(10), unique=True, index=True, nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    profesor: Mapped["UsuarioDB"] = relationship()
    inscripciones: Mapped[List["InscripcionGrupoDB"]] = relationship(
        back_populates="grupo", cascade="all, delete-orphan", passive_deletes=True
    )


class InscripcionGrupoDB(Base):
    __tablename__ = "inscripcion_grupo"
    __table_args__ = (
        UniqueConstraint("grupo_id", "alumno_id", name="uq_grupo_alumno"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    grupo_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("grupo_clase.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alumno_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    creada_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    grupo: Mapped["GrupoClaseDB"] = relationship(back_populates="inscripciones")
    alumno: Mapped["UsuarioDB"] = relationship()


class IntentoEjercicioDB(Base):
    __tablename__ = "intento_ejercicio"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alumno_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ejercicio_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ejercicio.id", ondelete="CASCADE"), nullable=False, index=True
    )
    correcto: Mapped[bool] = mapped_column(Boolean, nullable=False)
    errores_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    alumno: Mapped["UsuarioDB"] = relationship()
    ejercicio: Mapped["EjercicioDB"] = relationship()


class TareaGrupoDB(Base):
    __tablename__ = "tarea_grupo"
    __table_args__ = (
        UniqueConstraint("grupo_id", "ejercicio_id", name="uq_tarea_grupo_ejercicio"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    grupo_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("grupo_clase.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ejercicio_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ejercicio.id", ondelete="CASCADE"), nullable=False, index=True
    )
    titulo_personalizado: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    fecha_limite: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    creada_en: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    grupo: Mapped["GrupoClaseDB"] = relationship()
    ejercicio: Mapped["EjercicioDB"] = relationship()
# PROFESOR-DB-FIN
