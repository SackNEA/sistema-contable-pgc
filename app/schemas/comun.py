"""Constantes y schemas compartidos por el resto de esquemas (Fase R2)."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from pydantic import BaseModel, Field, field_validator

CENTIMO = Decimal("0.01")
VERSION_MAX = 2_147_483_646
MAX_NOMBRE = 100


class LineaAsiento(BaseModel):
    cuenta: str = Field(
        default="",
        max_length=12,
        description="Código de la cuenta contable según el PGC (ej. '572', '600', '400')",
        examples=["600", "472", "400"],
    )
    monto: Decimal = Field(
        default=Decimal("0"),
        ge=0,
        max_digits=14,
        decimal_places=2,
        description="Importe monetario positivo o cero en euros, redondeado a 2 decimales",
        examples=[Decimal("8000.00"), Decimal("1680.00")],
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
