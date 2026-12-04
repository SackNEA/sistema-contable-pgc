"""Schemas de terceros y subcuentas personalizadas (Fase R2)."""
import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class TerceroCrearIn(BaseModel):
    tipo: str = Field(description="Tipo de tercero: 'cliente' o 'proveedor'")
    nombre: str = Field(min_length=1, max_length=150, description="Razón social o nombre comercial")
    subcuenta: Optional[str] = Field(default=None, description="Subcuenta contable de 7 dígitos")
    cifNif: Optional[str] = Field(default=None, max_length=20, description="NIF o CIF alfanumérico opcional")
    sector: Optional[str] = Field(default=None, max_length=80, description="Sector o actividad comercial")

    @field_validator("tipo")
    @classmethod
    def _validar_tipo(cls, v: str) -> str:
        t = v.strip().lower()
        if t not in ("cliente", "proveedor"):
            raise ValueError("El tipo debe ser 'cliente' o 'proveedor'")
        return t

    @field_validator("nombre")
    @classmethod
    def _validar_nombre(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("El nombre no puede estar vacío")
        return s

    @field_validator("subcuenta")
    @classmethod
    def _validar_subcuenta(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            return None
        if not re.match(r"^[0-9]{7}$", s):
            raise ValueError("La subcuenta debe tener exactamente 7 dígitos numéricos")
        return s

    @field_validator("cifNif")
    @classmethod
    def _validar_cif(cls, v: Optional[str]) -> str:
        if v is None:
            return ""
        s = re.sub(r"\s+", "", str(v)).upper()
        if not s:
            return ""
        if not re.match(r"^[A-Z0-9]+$", s):
            raise ValueError("El NIF/CIF solo puede contener letras y números sin espacios")
        if len(s) > 20:
            raise ValueError("El NIF/CIF no puede superar los 20 caracteres")
        return s

    @field_validator("sector")
    @classmethod
    def _validar_sector(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = str(v).strip()
        return s if s else None


class TerceroActualizarIn(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=1, max_length=150)
    cifNif: Optional[str] = Field(default=None, max_length=20)
    sector: Optional[str] = Field(default=None, max_length=80)
    activo: Optional[bool] = Field(default=None)

    @field_validator("nombre")
    @classmethod
    def _validar_nombre(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("El nombre no puede estar vacío")
        return s

    @field_validator("cifNif")
    @classmethod
    def _validar_cif(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = re.sub(r"\s+", "", str(v)).upper()
        if not s:
            return ""
        if not re.match(r"^[A-Z0-9]+$", s):
            raise ValueError("El NIF/CIF solo puede contener letras y números sin espacios")
        if len(s) > 20:
            raise ValueError("El NIF/CIF no puede superar los 20 caracteres")
        return s

    @field_validator("sector")
    @classmethod
    def _validar_sector(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = str(v).strip()
        return s if s else None


class TerceroOut(BaseModel):
    id: int
    tipo: str
    subcuenta: str
    nombre: str
    cifNif: str = ""
    sector: Optional[str] = None
    activo: bool
    creadoEn: str


class TerceroRespuestaOut(BaseModel):
    tercero: TerceroOut
    aviso: Optional[str] = None


class SubcuentaCrearIn(BaseModel):
    codigo: str = Field(min_length=4, max_length=12, description="Código de subcuenta contable (ej. 6280001, 6290002)")
    descripcion: str = Field(min_length=1, max_length=150, description="Descripción del concepto (ej. Suministro eléctrico)")

    @field_validator("codigo")
    @classmethod
    def _validar_codigo_numerico(cls, v: str) -> str:
        s = v.strip()
        if not re.match(r"^\d{4,12}$", s):
            raise ValueError("El código de subcuenta debe tener entre 4 y 12 dígitos numéricos")
        return s


class SubcuentaOut(BaseModel):
    id: int
    codigo: str
    descripcion: str
    cuentaPadre: str
    activo: bool
    creadaEn: str
