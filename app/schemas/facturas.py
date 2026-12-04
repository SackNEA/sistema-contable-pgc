"""Schemas de facturación, libro IVA y resúmenes fiscales (Fase R2)."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.comun import CENTIMO


class FacturaBorradorIn(BaseModel):
    tipo: str = Field(description="Tipo de factura: 'emitida' o 'recibida'")
    terceroId: int = Field(ge=1, description="ID del cliente o proveedor en la tabla tercero")
    numeroFactura: str = Field(min_length=1, max_length=40, description="Número identificativo de la factura")
    fecha: str = Field(max_length=10, description="Fecha de devengo en formato YYYY-MM-DD")
    baseImponible: Decimal = Field(gt=0, max_digits=14, decimal_places=2, description="Base imponible positiva en euros")
    tipoIva: Decimal = Field(description="Tipo de IVA aplicable: 0, 4, 10 o 21 %")
    cuentaContrapartida: Optional[str] = Field(default=None, description="Subcuenta PGC de ingresos (7xx) o gastos/inmovilizado (6xx/2xx)")
    concepto: Optional[str] = Field(default=None, max_length=150, description="Descripción comercial opcional")

    @field_validator("baseImponible", mode="before")
    @classmethod
    def _validar_base(cls, v):
        try:
            d = Decimal(str(v)).quantize(CENTIMO, rounding=ROUND_HALF_UP)
        except InvalidOperation:
            raise ValueError("baseImponible no es un número válido")
        if d <= Decimal("0.00"):
            raise ValueError("baseImponible debe ser mayor que 0")
        return d

    @field_validator("tipoIva", mode="before")
    @classmethod
    def _validar_tipo_iva(cls, v):
        try:
            d = Decimal(str(v)).quantize(CENTIMO, rounding=ROUND_HALF_UP)
        except InvalidOperation:
            raise ValueError("tipoIva no es un número válido")
        return d


class FacturaCrearIn(FacturaBorradorIn):
    asientoNum: int = Field(ge=1, description="Número de asiento correlativo asignado a la factura en el diario")


class LineaBorradorOut(BaseModel):
    cuenta: str
    monto: float


class AsientoBorradorOut(BaseModel):
    fecha: str
    concepto: str
    lineasDebe: List[LineaBorradorOut]
    lineasHaber: List[LineaBorradorOut]


class FacturaBorradorRespuestaOut(BaseModel):
    baseImponible: Decimal
    tipoIva: Decimal
    cuotaIva: Decimal
    total: Decimal
    asiento: AsientoBorradorOut


class FacturaOut(BaseModel):
    id: int
    tipo: str
    terceroId: int
    terceroNombre: str
    terceroSubcuenta: str
    numeroFactura: str
    fecha: str
    concepto: str
    baseImponible: Decimal
    tipoIva: Decimal
    cuotaIva: Decimal
    total: Decimal
    cuentaContrapartida: str
    asientoNum: int
    anulada: bool
    hashRegistro: Optional[str] = None
    hashAnterior: Optional[str] = None
    creadoEn: str


class FacturaRespuestaOut(BaseModel):
    factura: FacturaOut
    aviso: Optional[str] = None


class FacturaLibroOut(BaseModel):
    id: int
    tipo: str
    terceroId: int
    terceroNombre: str
    terceroNif: str
    terceroSubcuenta: str
    numeroFactura: str
    fecha: str
    concepto: str
    baseImponible: Decimal
    tipoIva: Decimal
    cuotaIva: Decimal
    total: Decimal
    asientoNum: int
    anulada: bool


class TotalesTipoLibroOut(BaseModel):
    tipoIva: Decimal
    base: Decimal
    cuota: Decimal
    total: Decimal
    numFacturas: int


class TotalesGeneralesLibroOut(BaseModel):
    base: Decimal
    cuota: Decimal
    total: Decimal
    numFacturas: int


class LibroIvaRespuestaOut(BaseModel):
    libro: str
    desde: Optional[str] = None
    hasta: Optional[str] = None
    facturas: List[FacturaLibroOut]
    totalesPorTipo: List[TotalesTipoLibroOut]
    totales: TotalesGeneralesLibroOut
    numAnuladas: int


class ResumenIvaTipoOut(BaseModel):
    tipoIva: Decimal
    base: Decimal
    cuota: Decimal


class ResumenIvaBloqueOut(BaseModel):
    porTipo: List[ResumenIvaTipoOut]
    base: Decimal
    cuota: Decimal


class ResumenTrimestreOut(BaseModel):
    trimestre: int
    desde: str
    hasta: str
    repercutido: ResumenIvaBloqueOut
    soportado: ResumenIvaBloqueOut
    resultado: Decimal
    estado: str
    numAnuladasExcluidas: int


class ResumenAnualOut(BaseModel):
    repercutido: ResumenIvaBloqueOut
    soportado: ResumenIvaBloqueOut
    resultado: Decimal
    estado: str
    numAnuladasExcluidas: int


class ResumenIvaRespuestaOut(BaseModel):
    anio: int
    trimestres: List[ResumenTrimestreOut]
    anual: ResumenAnualOut
