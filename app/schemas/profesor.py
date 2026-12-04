"""Schemas del módulo profesor (Fase R2)."""
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.ejercicios import SolucionVarianteIn


# PROFESOR-SCHEMAS-INICIO
class GrupoClaseCrearIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100, description="Nombre descriptivo del grupo o clase")

    @field_validator("nombre")
    @classmethod
    def _limpiar_nombre(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("El nombre del grupo no puede estar vacío")
        return s


class GrupoClaseOut(BaseModel):
    id: int
    nombre: str
    codigoAcceso: str
    creadoEn: str
    numAlumnos: int = 0


class GrupoUnirseIn(BaseModel):
    codigoAcceso: str = Field(min_length=4, max_length=10, description="Código de acceso proporcionado por el profesor")

    @field_validator("codigoAcceso")
    @classmethod
    def _limpiar_codigo(cls, v: str) -> str:
        return v.strip().upper()


class AlumnoGrupoOut(BaseModel):
    id: int
    alumnoId: int
    email: str
    nombre: Optional[str] = None
    inscritoEn: str
    intentosTotal: int = 0
    aciertosTotal: int = 0


class GrupoDetalleOut(BaseModel):
    id: int
    nombre: str
    codigoAcceso: str
    creadoEn: str
    alumnos: List[AlumnoGrupoOut]


class IntentoResumenOut(BaseModel):
    ejercicioId: int
    titulo: str
    correcto: bool
    erroresCount: int
    fecha: str


class ProgresoAlumnoOut(BaseModel):
    alumnoId: int
    nombre: Optional[str] = None
    email: str
    intentos: List[IntentoResumenOut]
    porcentajeAcierto: float = 0.0


class EjercicioCrearProfesorIn(BaseModel):
    tema: str = Field(min_length=1, max_length=50, description="Categoría temática del PGC")
    nivel: int = Field(ge=1, le=5, default=1, description="Dificultad (1 a 5)")
    titulo: str = Field(min_length=1, max_length=150, description="Título del ejercicio")
    enunciado: str = Field(min_length=1, max_length=1000, description="Enunciado comercial")
    pista: Optional[str] = Field(default="", max_length=500)
    explicacion: str = Field(min_length=1, max_length=2000, description="Justificación pedagógica tras acertar")
    soluciones: List[SolucionVarianteIn] = Field(min_length=1, description="Variantes de asiento correctas")
    es_borrador: bool = Field(default=False, description="Indica si el ejercicio es un borrador")
# PROFESOR-SCHEMAS-FIN
