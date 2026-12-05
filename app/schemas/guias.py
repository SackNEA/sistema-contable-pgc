"""Schemas de las guías prácticas del PGC: cómo hacer cada asiento.

Estos modelos sirven para dos cosas:

1. Validar el contenido de ``data/guias_asientos.json`` al cargarlo (si el
   fichero está mal, la app no arranca con una guía corrupta).
2. Tipar la respuesta de ``GET /aprender/guias`` (la PWA sólo lee; no escribe).

Todos los importes del ejemplo deben cuadrar al céntimo: el Debe y el Haber
suman exactamente lo mismo, como en cualquier asiento del PGC.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import List

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.comun import CENTIMO


class LineaEsquemaGuiaOut(BaseModel):
    """Una cuenta dentro del esquema visual Debe | Haber de la guía."""

    cuenta: str = Field(
        min_length=1,
        max_length=12,
        description="Código de la cuenta contable del PGC (ej. '600', '472', '400')",
        examples=["600"],
    )
    nombre: str = Field(
        min_length=1,
        max_length=100,
        description="Denominación oficial de la cuenta en el PGC",
        examples=["Compras de mercaderías"],
    )
    explicacion: str = Field(
        min_length=1,
        max_length=500,
        description="Cuándo se usa esa cuenta en el asiento y por qué va en ese lado",
        examples=["Precio de compra de las mercaderías, SIN IVA."],
    )

    @field_validator("cuenta", mode="before")
    @classmethod
    def _normalizar_cuenta(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("nombre", "explicacion", mode="before")
    @classmethod
    def _limpiar_texto(cls, v):
        return "" if v is None else str(v).strip()


class LineaAsientoGuiaOut(BaseModel):
    """Una partida concreta del asiento de ejemplo de la guía."""

    cuenta: str = Field(
        min_length=1,
        max_length=12,
        description="Código de la cuenta contable del PGC",
        examples=["600"],
    )
    monto: Decimal = Field(
        ge=0,
        max_digits=14,
        decimal_places=2,
        description="Importe en euros de la partida (máximo 2 decimales)",
        examples=[Decimal("2100.00")],
    )

    @field_validator("cuenta", mode="before")
    @classmethod
    def _normalizar_cuenta(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("monto", mode="before")
    @classmethod
    def _monto_a_centimos(cls, v):
        if v is None or v == "":
            return Decimal("0.00")
        try:
            d = Decimal(str(v)).quantize(CENTIMO, rounding=ROUND_HALF_UP)
        except InvalidOperation:
            raise ValueError("monto no es un número válido")
        if not d.is_finite() or d < 0:
            raise ValueError("monto debe ser mayor o igual a 0")
        return d


class AsientoGuiaOut(BaseModel):
    """Asiento de ejemplo: las partidas del Debe y del Haber, cuadrados."""

    debe: List[LineaAsientoGuiaOut] = Field(
        min_length=1,
        description="Partidas del Debe del asiento de ejemplo",
    )
    haber: List[LineaAsientoGuiaOut] = Field(
        min_length=1,
        description="Partidas del Haber del asiento de ejemplo",
    )

    @model_validator(mode="after")
    def _validar_asiento(self) -> "AsientoGuiaOut":
        for i, l in enumerate(self.debe):
            if not l.cuenta:
                raise ValueError(f"la línea {i + 1} del Debe tiene cuenta vacía")
            if l.monto == Decimal("0.00"):
                raise ValueError(f"la línea {i + 1} del Debe tiene monto 0")
        for i, l in enumerate(self.haber):
            if not l.cuenta:
                raise ValueError(f"la línea {i + 1} del Haber tiene cuenta vacía")
            if l.monto == Decimal("0.00"):
                raise ValueError(f"la línea {i + 1} del Haber tiene monto 0")

        total_debe = sum((l.monto for l in self.debe), Decimal("0.00"))
        total_haber = sum((l.monto for l in self.haber), Decimal("0.00"))
        if total_debe != total_haber:
            raise ValueError(
                f"asiento descuadrado: Debe ({total_debe}) != Haber ({total_haber})"
            )
        return self


class EjemploGuiaOut(BaseModel):
    """Ejemplo numérico resuelto paso a paso."""

    enunciado: str = Field(
        min_length=1,
        max_length=1000,
        description="Texto del supuesto con todos los datos",
        examples=["El 20/04 la empresa vende 100 uds. de mercaderías a 15,00 € con 21 % de IVA."],
    )
    calculos: List[str] = Field(
        min_length=1,
        description="Pasos numerados del cálculo, del dato al importe",
        examples=["Paso 1 · IVA: 1.500,00 x 0,21 = 315,00 € (cuenta 477)."],
    )
    asiento: AsientoGuiaOut = Field(
        description="Asiento final del ejemplo, cuadrado al céntimo",
    )

    @field_validator("enunciado", mode="before")
    @classmethod
    def _limpiar_enunciado(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("calculos")
    @classmethod
    def _validar_calculos(cls, v: List[str]) -> List[str]:
        for i, paso in enumerate(v):
            limpio = paso.strip()
            if not limpio:
                raise ValueError(f"el paso {i + 1} está vacío")
            if len(limpio) > 300:
                raise ValueError(f"el paso {i + 1} supera los 300 caracteres")
        return [p.strip() for p in v]


class GuiaAsientoOut(BaseModel):
    """Guía práctica completa de un tipo de asiento del PGC."""

    id: int = Field(
        ge=1,
        description="Identificador único de la guía",
        examples=[1],
    )
    tema: str = Field(
        min_length=1,
        max_length=50,
        description="Temática de la guía (ej. 'Compras', 'Ventas')",
        examples=["Compras"],
    )
    titulo: str = Field(
        min_length=1,
        max_length=150,
        description="Título de la guía",
        examples=["Compra de mercaderías: contado, crédito y portes"],
    )
    resumen: str = Field(
        min_length=1,
        max_length=800,
        description="Resumen en lenguaje claro de cómo se hace el asiento",
        examples=["La compra se carga en la 600 por su base imponible..."],
    )
    cuando_se_usa: str = Field(
        min_length=1,
        max_length=800,
        description="Situaciones en las que hay que aplicar este asiento",
        examples=["Cuando la empresa adquiere mercaderías para revenderlas..."],
    )
    esquema_debe: List[LineaEsquemaGuiaOut] = Field(
        min_length=1,
        description="Cuentas que van en el Debe y por qué",
    )
    esquema_haber: List[LineaEsquemaGuiaOut] = Field(
        min_length=1,
        description="Cuentas que van en el Haber y por qué",
    )
    ejemplo: EjemploGuiaOut = Field(
        description="Ejemplo numérico completo, paso a paso y con el asiento cuadrado",
    )
    errores_frecuentes: List[str] = Field(
        min_length=1,
        description="Errores típicos de examen con esta operación",
        examples=["Colocar el total con IVA en la 700."],
    )
    filtro_tema: str = Field(
        min_length=1,
        max_length=50,
        description="Tema del catálogo de ejercicios al que lleva el botón de práctica",
        examples=["Compras"],
    )

    @field_validator("tema", "titulo", "resumen", "cuando_se_usa", "filtro_tema", mode="before")
    @classmethod
    def _limpiar_texto(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("errores_frecuentes")
    @classmethod
    def _validar_errores(cls, v: List[str]) -> List[str]:
        for i, err in enumerate(v):
            limpio = err.strip()
            if not limpio:
                raise ValueError(f"el error {i + 1} está vacío")
            if len(limpio) > 300:
                raise ValueError(f"el error {i + 1} supera los 300 caracteres")
        return [e.strip() for e in v]
