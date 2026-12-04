"""Schemas de operativa contable: recurrentes, ajustes, modelos fiscales, presupuestos,
conciliación, nóminas e inmovilizado (Fase R2)."""
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class LineaRecurrenteIn(BaseModel):
    cuenta: str = Field(min_length=3, max_length=12)
    monto: Decimal = Field(gt=0, max_digits=14, decimal_places=2)


class AsientoRecurrenteCrearIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100, description="Nombre de la plantilla (ej. Alquiler mensual oficina)")
    periodicidad: str = Field(default="mensual", description="mensual, trimestral o anual")
    conceptoDefecto: Optional[str] = Field(default="", max_length=150)
    lineasDebe: List[LineaRecurrenteIn] = Field(min_length=1)
    lineasHaber: List[LineaRecurrenteIn] = Field(min_length=1)

    @model_validator(mode="after")
    def _validar_cuadre_plantilla(self) -> "AsientoRecurrenteCrearIn":
        debe = sum((l.monto for l in self.lineasDebe), Decimal("0.00"))
        haber = sum((l.monto for l in self.lineasHaber), Decimal("0.00"))
        if debe != haber:
            raise ValueError(f"La plantilla debe estar cuadrada: Debe ({debe}€) != Haber ({haber}€)")
        return self


class AsientoRecurrenteOut(BaseModel):
    id: int
    nombre: str
    periodicidad: str
    conceptoDefecto: str
    lineasDebe: list
    lineasHaber: list
    activo: bool
    creadoEn: str


class AjusteExistenciasIn(BaseModel):
    existenciasIniciales: Decimal = Field(ge=0, max_digits=14, decimal_places=2, description="Valor del stock a 1 de enero")
    existenciasFinales: Decimal = Field(ge=0, max_digits=14, decimal_places=2, description="Valor del stock recontado a 31 de diciembre")
    cuentaExistencias: str = Field(default="300", max_length=12, description="Cuenta del subgrupo 30 (Mercaderías)")
    cuentaVariacion: str = Field(default="610", max_length=12, description="Cuenta de variación de existencias (610)")
    fecha: str = Field(default="2026-12-31", max_length=10)


class AjustePeriodificacionIn(BaseModel):
    importeGastoTotal: Decimal = Field(gt=0, max_digits=14, decimal_places=2, description="Importe total pagado")
    mesesTotales: int = Field(default=12, ge=1, le=60, description="Meses que cubre el contrato o póliza")
    mesesSiguienteAnio: int = Field(ge=1, le=60, description="Meses que corresponden al año siguiente")
    cuentaGasto: str = Field(default="625", max_length=12, description="Cuenta original de gasto del PGC (ej. 625 Seguros, 621 Arrendamientos)")
    cuentaPeriodificacion: str = Field(default="480", max_length=12, description="Cuenta 480 (Gastos anticipados)")
    fecha: str = Field(default="2026-12-31", max_length=10)


class RendimientosTrabajo111Out(BaseModel):
    numPerceptores: int
    importePercepciones: float
    importeRetenciones: float


class RendimientosProfesionales111Out(BaseModel):
    numPerceptores: int
    importePercepciones: float
    importeRetenciones: float


class Modelo111LiquidacionOut(BaseModel):
    trimestre: int
    anio: int
    desde: str
    hasta: str
    rendimientosTrabajo: RendimientosTrabajo111Out
    rendimientosProfesionales: RendimientosProfesionales111Out
    totalAIngresarCasilla30: float


class Modelo115LiquidacionOut(BaseModel):
    trimestre: int
    anio: int
    desde: str
    hasta: str
    numPerceptoresCasilla01: int
    baseRetencionesCasilla02: float
    retencionesPracticadasCasilla03: float
    totalAIngresarCasilla05: float


class ModelosFiscalesTrimestralesOut(BaseModel):
    modelo111: Modelo111LiquidacionOut
    modelo115: Modelo115LiquidacionOut


class PresupuestoPartidaCrearIn(BaseModel):
    anio: int = Field(ge=2000, le=2100, default=2026, description="Año del ejercicio presupuestario")
    cuenta: str = Field(min_length=3, max_length=12, description="Cuenta del PGC (ej. 700, 640, 628, 627)")
    descripcion: str = Field(min_length=1, max_length=100, description="Descripción del concepto presupuestado")
    importePresupuestado: Decimal = Field(gt=0, max_digits=14, decimal_places=2, description="Importe anual presupuestado")


class PresupuestoPartidaOut(BaseModel):
    id: int
    anio: int
    cuenta: str
    descripcion: str
    importePresupuestado: Decimal
    creadoEn: str


class ImpuestoSociedadesPeticionIn(BaseModel):
    tipoImpositivo: Decimal = Field(default=Decimal("25.0"), ge=0, le=50, max_digits=5, decimal_places=2, description="Tipo del IS (25% general, 15% nuevas empresas, 23% pymes)")
    pagosFraccionados473: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2, description="Pagos a cuenta ya adelantados (Mod. 202 / Retenciones)")
    fecha: str = Field(default="2026-12-31", max_length=10)


class AjusteDeterioroIn(BaseModel):
    importe: Decimal = Field(gt=0, max_digits=14, decimal_places=2, description="Importe estimado de insolvencia")
    clienteSubcuenta: Optional[str] = Field(default="430", max_length=12, description="Subcuenta del cliente deudor")
    cuentaGastoDeterioro: str = Field(default="694", max_length=12, description="Cuenta 694 (Pérdidas por deterioro de créditos)")
    cuentaCorrectora: str = Field(default="490", max_length=12, description="Cuenta 490 (Deterioro de valor de créditos)")
    concepto: Optional[str] = Field(default="", max_length=150)
    fecha: str = Field(default="2026-12-31", max_length=10)


class MovimientoBancoIn(BaseModel):
    fecha: str = Field(max_length=10, description="Fecha de la operación bancaria YYYY-MM-DD")
    concepto: str = Field(min_length=1, max_length=150, description="Concepto del extracto bancario")
    importe: Decimal = Field(max_digits=14, decimal_places=2, description="Importe (positivo = ingreso, negativo = cargo)")


class ConciliacionPeticionIn(BaseModel):
    cuentaBancaria: str = Field(default="572", max_length=12, description="Subcuenta contable de banco a conciliar (ej. 572, 5720001)")
    toleranciaDias: int = Field(default=4, ge=0, le=30, description="Margen de días de diferencia aceptable entre banco y contabilidad")
    movimientos: List[MovimientoBancoIn] = Field(min_length=1, description="Lista de movimientos del extracto bancario")


class NominaCalculoIn(BaseModel):
    sueldoBruto: Decimal = Field(gt=0, max_digits=14, decimal_places=2, description="Sueldo bruto pactado")
    porcentajeIrpf: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2, description="Retención IRPF (ej. 15.0)")
    ssTrabajadorPorcentaje: Decimal = Field(default=Decimal("6.35"), ge=0, le=100, max_digits=5, decimal_places=2, description="Cotización obrera SS")
    ssEmpresaPorcentaje: Decimal = Field(default=Decimal("30.00"), ge=0, le=100, max_digits=5, decimal_places=2, description="Cotización patronal SS")
    fecha: str = Field(max_length=10, description="Fecha de la nómina YYYY-MM-DD")
    concepto: Optional[str] = Field(default="", max_length=150, description="Concepto del apunte")
    cuentaPago: str = Field(default="572", max_length=12, description="Cuenta de pago: 572 (Bancos) o 465 (Pendiente de pago)")

    @field_validator("cuentaPago")
    @classmethod
    def _validar_cuenta_pago(cls, v: str) -> str:
        c = v.strip()
        if c not in ("572", "465", "570"):
            raise ValueError("La cuenta de pago debe ser 572 (Bancos), 465 (Remuneraciones pendientes) o 570 (Caja)")
        return c


class ActivoInmovilizadoCrearIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100, description="Nombre del bien (ej. Portátil Lenovo, Furgoneta)")
    cuentaActivo: str = Field(default="217", max_length=12, description="Cuenta del PGC grupo 2 (ej. 213, 216, 217, 218)")
    fechaAdquisicion: str = Field(max_length=10, description="Fecha de compra YYYY-MM-DD")
    precioAdquisicion: Decimal = Field(gt=0, max_digits=14, decimal_places=2, description="Precio de compra sin IVA")
    valorResidual: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2, description="Valor estimado al final de su vida útil")
    vidaUtilAnios: int = Field(ge=1, le=100, default=4, description="Años estimados de uso")

    @field_validator("cuentaActivo")
    @classmethod
    def _validar_cuenta_grupo_2(cls, v: str) -> str:
        s = v.strip()
        if not s.startswith("2"):
            raise ValueError("La cuenta de inmovilizado debe pertenecer al Grupo 2 del PGC (ej. 213, 216, 217, 218)")
        return s


class ActivoInmovilizadoOut(BaseModel):
    id: int
    nombre: str
    cuentaActivo: str
    cuentaAmortizacion: str
    cuentaGasto: str
    fechaAdquisicion: str
    precioAdquisicion: Decimal
    valorResidual: Decimal
    vidaUtilAnios: int
    cuotaAnualEstimada: Decimal
    activo: bool
    creadoEn: str
