"""Schemas de ejercicios pedagógicos y propuestas de IA (Fase R2)."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.comun import CENTIMO


class LineaSolucionIn(BaseModel):
    cuenta: str = Field(
        default="",
        max_length=12,
        description="Código de la cuenta contable de la solución",
        examples=["600"],
    )
    monto: Decimal = Field(
        ge=0,
        max_digits=14,
        decimal_places=2,
        description="Importe exacto esperado para la partida",
        examples=[Decimal("8000.00")],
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


class SolucionVarianteIn(BaseModel):
    variante: str = Field(
        min_length=1,
        max_length=10,
        description="Identificador alfabético de la variante (ej. 'A', 'B')",
        examples=["A"],
    )
    debe: List[LineaSolucionIn] = Field(
        default_factory=list,
        description="Partidas esperadas en el Debe para esta variante",
    )
    haber: List[LineaSolucionIn] = Field(
        default_factory=list,
        description="Partidas esperadas en el Haber para esta variante",
    )

    @model_validator(mode="after")
    def _validar_variante(self) -> "SolucionVarianteIn":
        for i, l in enumerate(self.debe):
            if not l.cuenta:
                raise ValueError(f"variante '{self.variante}': la línea {i + 1} del Debe tiene cuenta vacía")
            if l.monto == Decimal("0.00"):
                raise ValueError(f"variante '{self.variante}': la línea {i + 1} del Debe tiene monto 0")
        for i, l in enumerate(self.haber):
            if not l.cuenta:
                raise ValueError(f"variante '{self.variante}': la línea {i + 1} del Haber tiene cuenta vacía")
            if l.monto == Decimal("0.00"):
                raise ValueError(f"variante '{self.variante}': la línea {i + 1} del Haber tiene monto 0")

        total_debe = sum((l.monto for l in self.debe), Decimal("0.00"))
        total_haber = sum((l.monto for l in self.haber), Decimal("0.00"))
        if total_debe != total_haber:
            raise ValueError(
                f"variante '{self.variante}' descuadrada: Debe ({total_debe}) != Haber ({total_haber})"
            )
        return self


class EjercicioIn(BaseModel):
    id: int = Field(
        ge=1,
        description="Identificador único del ejercicio pedagógico",
        examples=[1],
    )
    tema: str = Field(
        min_length=1,
        max_length=50,
        description="Categoría temática del PGC (ej. 'Compras', 'Ventas')",
        examples=["Compras"],
    )
    nivel: int = Field(
        ge=1,
        description="Grado de dificultad del ejercicio (1 = básico)",
        examples=[1],
    )
    titulo: str = Field(
        min_length=1,
        max_length=150,
        description="Título descriptivo del supuesto práctico",
        examples=["Compra de mercaderías a crédito"],
    )
    enunciado: str = Field(
        min_length=1,
        max_length=1000,
        description="Texto con los datos de la transacción comercial",
        examples=["El 15/01 la empresa compra mercaderías por 8.000 € más 21 % de IVA..."],
    )
    pista: str = Field(
        default="",
        max_length=500,
        description="Guía orientativa sin desvelar cuentas ni importes exactos",
        examples=["¿Qué cuenta recoge el IVA que podrás recuperar de Hacienda?"],
    )
    explicacion: str = Field(
        min_length=1,
        max_length=2000,
        description="Justificación técnica de la solución visible tras acertar",
        examples=["Las compras se cargan en la 600 por su base imponible..."],
    )
    validado_por: str = Field(
        default="",
        max_length=100,
        description="Docente o revisor que ha validado el ejercicio",
        examples=[""],
    )
    soluciones: List[SolucionVarianteIn] = Field(
        min_length=1,
        description="Listado de variantes aceptadas como solución correcta",
    )

    @field_validator("soluciones")
    @classmethod
    def _validar_variantes_unicas(cls, v: List[SolucionVarianteIn]) -> List[SolucionVarianteIn]:
        nombres = [sol.variante for sol in v]
        repetidos = sorted(list({n for n in nombres if nombres.count(n) > 1}))
        if repetidos:
            raise ValueError(f"variantes repetidas: {', '.join(repetidos)}")
        return v


# IA-SCHEMAS-INICIO
class PropuestaAsientoIAIn(BaseModel):
    frase: str = Field(min_length=5, max_length=500, description="Descripción de la operación contable en lenguaje humano")
    fecha: Optional[str] = Field(default=None, max_length=10, description="Fecha opcional en formato YYYY-MM-DD")
# IA-SCHEMAS-FIN
