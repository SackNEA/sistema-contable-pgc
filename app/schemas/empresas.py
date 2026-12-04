"""Schemas de empresas y miembros (Fase R2)."""
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

ROLES_EMPRESA = {"admin", "contable", "lector"}
MAX_EMPRESAS_POR_USUARIO = 10


class EmpresaCrearIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100, description="Nombre de la empresa")

    @field_validator("nombre")
    @classmethod
    def _limpiar_nombre(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("El nombre no puede estar vacío")
        return s


class EmpresaActualizarIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100, description="Nuevo nombre de la empresa")

    @field_validator("nombre")
    @classmethod
    def _limpiar_nombre(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("El nombre no puede estar vacío")
        return s


class MiembroCrearIn(BaseModel):
    email: EmailStr = Field(description="Correo electrónico del usuario a añadir")
    rol: str = Field(default="lector", description="Rol en la empresa: admin, contable, lector")

    @field_validator("rol")
    @classmethod
    def _validar_rol(cls, v: str) -> str:
        r = v.strip().lower()
        if r not in ROLES_EMPRESA:
            raise ValueError(f"Rol no válido. Permitidos: {', '.join(sorted(ROLES_EMPRESA))}")
        return r


class MiembroActualizarIn(BaseModel):
    rol: str = Field(description="Nuevo rol en la empresa: admin, contable, lector")

    @field_validator("rol")
    @classmethod
    def _validar_rol(cls, v: str) -> str:
        r = v.strip().lower()
        if r not in ROLES_EMPRESA:
            raise ValueError(f"Rol no válido. Permitidos: {', '.join(sorted(ROLES_EMPRESA))}")
        return r


class EmpresaOut(BaseModel):
    id: int
    nombre: str
    rol: str
    esPremium: bool = False
    creadaEn: str


class EmpresaPremiumIn(BaseModel):
    esPremium: Optional[bool] = Field(default=None, description="Valor booleano o None para alternar")


class MiembroOut(BaseModel):
    id: int
    usuarioId: int
    email: str
    nombre: Optional[str] = None
    rol: str
    creadaEn: str
