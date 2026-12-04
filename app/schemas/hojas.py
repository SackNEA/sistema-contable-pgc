"""Schemas del diario: asientos y hojas (Fase R2)."""
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.comun import MAX_NOMBRE, VERSION_MAX, LineaAsiento


class Asiento(BaseModel):
    id: int = Field(
        ge=1,
        description="Identificador correlativo del asiento dentro de la hoja",
        examples=[1],
    )
    fecha: str = Field(
        max_length=10,
        description="Fecha del apunte contable en formato YYYY-MM-DD",
        examples=["2026-01-15"],
    )
    concepto: str = Field(
        default="",
        max_length=255,
        description="Descripción o concepto comercial de la operación",
        examples=["Compra de mercaderías a crédito"],
    )
    anulaA: Optional[int] = Field(
        default=None,
        ge=1,
        description="Número correlativo del asiento al que anula este contra-asiento",
        examples=[1],
    )
    lineasDebe: List[LineaAsiento] = Field(
        default_factory=list,
        max_length=200,
        description="Partidas contables imputadas al Debe",
    )
    lineasHaber: List[LineaAsiento] = Field(
        default_factory=list,
        max_length=200,
        description="Partidas contables imputadas al Haber",
    )


class HojaDiario(BaseModel):
    id: int = Field(
        ge=1,
        description="Identificador numérico de la hoja contable asignado por el cliente",
        examples=[1],
    )
    nombre: str = Field(
        min_length=1,
        max_length=MAX_NOMBRE,
        description="Nombre identificativo de la hoja o ejercicio",
        examples=["Diario Principal 2026"],
    )
    version: Optional[int] = Field(
        default=None,
        ge=0,
        le=VERSION_MAX,
        description="Última versión conocida para control de concurrencia optimista",
        examples=[1],
    )
    ultimoNumAsiento: Optional[int] = Field(
        default=None,
        ge=0,
        description="Último número de asiento emitido para mantener la numeración correlativa",
        examples=[5],
    )
    asientos: List[Asiento] = Field(
        default_factory=list,
        max_length=5000,
        description="Colección ordenada de asientos contables contenidos en la hoja",
    )

    @field_validator("nombre", mode="before")
    @classmethod
    def _limpiar_nombre(cls, v):
        return v.strip() if isinstance(v, str) else v


class AsientoCorreccionIn(BaseModel):
    lineasDebe: List[LineaAsiento] = Field(
        default_factory=list,
        max_length=200,
        description="Partidas propuestas por el alumno en el Debe",
    )
    lineasHaber: List[LineaAsiento] = Field(
        default_factory=list,
        max_length=200,
        description="Partidas propuestas por el alumno en el Haber",
    )
