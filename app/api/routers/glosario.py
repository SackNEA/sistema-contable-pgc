"""Ruta del glosario interactivo del PGC (Fase R4)."""
from fastapi import APIRouter
from fastapi import Query
from typing import Optional
import unicodedata

router = APIRouter()


GLOSARIO_PGC_CATALOGO = [
    {
        "cuenta": "100",
        "nombre": "Capital social",
        "grupo": 1,
        "masa": "Patrimonio Neto",
        "saldoNatural": "Acreedor",
        "seCarga": "Por la reducción de capital o liquidación de la sociedad.",
        "seAbona": "Por las aportaciones dinerarias o no dinerarias de los socios en la constitución o ampliación.",
        "ejemplo": "Constitución de SL: 572 (Bancos) a 100 (Capital social).",
    },
    {
        "cuenta": "217",
        "nombre": "Equipos para procesos de información",
        "grupo": 2,
        "masa": "Activo No Corriente (Inmovilizado material)",
        "saldoNatural": "Deudor",
        "seCarga": "Por el precio de adquisición de ordenadores, servidores y hardware (más gastos de transporte e instalación).",
        "seAbona": "Por la venta, baja o traspaso por obsolescencia del equipo.",
        "ejemplo": "Compra de portátil: 217 y 472 (IVA) a 572 (Bancos).",
    },
    {
        "cuenta": "281",
        "nombre": "Amortización acumulada del inmovilizado material",
        "grupo": 2,
        "masa": "Activo No Corriente (Cuenta correctora con signo negativo)",
        "saldoNatural": "Acreedor",
        "seCarga": "Por la baja del bien en el balance tras su venta, donación o destrucción total.",
        "seAbona": "Por la dotación anual a la amortización que se realiza a 31 de diciembre con cargo a la 681.",
        "ejemplo": "Cierre de año: 681 (Amortización) a 281 (Amortización acumulada).",
    },
    {
        "cuenta": "300",
        "nombre": "Mercaderías",
        "grupo": 3,
        "masa": "Activo Corriente (Existencias)",
        "saldoNatural": "Deudor",
        "seCarga": "A 31 de diciembre, por el reconocimiento de las existencias finales de almacén con abono a la 610.",
        "seAbona": "A 31 de diciembre, por la baja de las existencias iniciales con cargo a la 610.",
        "ejemplo": "Alta de stock final: 300 (Mercaderías) a 610 (Variación de existencias).",
    },
    {
        "cuenta": "400",
        "nombre": "Proveedores",
        "grupo": 4,
        "masa": "Pasivo Corriente",
        "saldoNatural": "Acreedor",
        "seCarga": "Por el pago de las facturas (a través de banco 572) o por devoluciones de compras.",
        "seAbona": "Por la recepción de facturas de compras de mercaderías o materias primas a crédito.",
        "ejemplo": "Pago de deuda: 400 (Proveedores) a 572 (Bancos).",
    },
    {
        "cuenta": "430",
        "nombre": "Clientes",
        "grupo": 4,
        "masa": "Activo Corriente",
        "saldoNatural": "Deudor",
        "seCarga": "Por la emisión de facturas por ventas de bienes o prestaciones de servicios a crédito.",
        "seAbona": "Por el cobro de la deuda en banco (572) o por devoluciones y descuentos comerciales.",
        "ejemplo": "Cobro de factura: 572 (Bancos) a 430 (Clientes).",
    },
    {
        "cuenta": "472",
        "nombre": "H.P. IVA soportado",
        "grupo": 4,
        "masa": "Activo Corriente (Crédito frente a Hacienda)",
        "saldoNatural": "Deudor",
        "seCarga": "Por el importe del IVA deducible en las facturas de compras o gastos recibidos.",
        "seAbona": "En la liquidación trimestral del IVA (Modelo 303) al compensarlo contra la 477.",
        "ejemplo": "Factura recibida con IVA: 600 (Gasto) y 472 (IVA) a 400 (Proveedor).",
    },
    {
        "cuenta": "4751",
        "nombre": "H.P. acreedora por retenciones practicadas",
        "grupo": 4,
        "masa": "Pasivo Corriente (Deuda con Hacienda)",
        "saldoNatural": "Acreedor",
        "seCarga": "Por el pago de los modelos 111 (trabajadores/profesionales) o 115 (alquileres) con abono a banco.",
        "seAbona": "Por las retenciones de IRPF aplicadas en nóminas o en facturas de profesionales recibidas.",
        "ejemplo": "Nómina: Cargo en 640 y abono en 4751 por el IRPF retenido.",
    },
    {
        "cuenta": "476",
        "nombre": "Organismos de la Seguridad Social acreedores",
        "grupo": 4,
        "masa": "Pasivo Corriente (Deuda con la Seguridad Social)",
        "saldoNatural": "Acreedor",
        "seCarga": "Por el pago mensual de los seguros sociales a la Tesorería General con abono a banco (572).",
        "seAbona": "Por la cuota obrera (descontada al trabajador) y la cuota patronal (a cargo de la empresa).",
        "ejemplo": "Nómina mensual: Gasto en 640 y 649 con abono en 476.",
    },
    {
        "cuenta": "477",
        "nombre": "H.P. IVA repercutido",
        "grupo": 4,
        "masa": "Pasivo Corriente (Obligación de ingreso en Hacienda)",
        "saldoNatural": "Acreedor",
        "seCarga": "En la liquidación trimestral del IVA (Modelo 303) contra la 472 y el pago bancario.",
        "seAbona": "Por el IVA cobrado a los clientes en las facturas emitidas por ventas o servicios.",
        "ejemplo": "Factura emitida: 430 (Cliente) a 700 (Ventas) y 477 (IVA).",
    },
    {
        "cuenta": "480",
        "nombre": "Gastos anticipados",
        "grupo": 4,
        "masa": "Activo Corriente (Ajuste por periodificación)",
        "saldoNatural": "Deudor",
        "seCarga": "A 31 de diciembre, por la parte de gastos contabilizados en el año que corresponden al año siguiente.",
        "seAbona": "A 1 de enero del año siguiente, al imputar de nuevo el gasto al ejercicio correspondiente.",
        "ejemplo": "Periodificar seguro: 480 (Gastos anticipados) a 625 (Primas de seguros).",
    },
    {
        "cuenta": "572",
        "nombre": "Bancos e instituciones de crédito c/c vista, euros",
        "grupo": 5,
        "masa": "Activo Corriente (Disponible / Tesorería)",
        "saldoNatural": "Deudor",
        "seCarga": "Por los cobros, transferencias recibidas y entradas de dinero en la cuenta bancaria.",
        "seAbona": "Por los pagos de facturas, nóminas, recibos, tributos y salidas de dinero.",
        "ejemplo": "Cobro de cliente: 572 (Bancos) a 430 (Clientes).",
    },
    {
        "cuenta": "600",
        "nombre": "Compras de mercaderías",
        "grupo": 6,
        "masa": "Cuenta de Gestión (Pérdidas y Ganancias / Gasto)",
        "saldoNatural": "Deudor",
        "seCarga": "Por el precio de compra de los bienes destinados a ser revendidos sin transformación.",
        "seAbona": "A 31 de diciembre, al regularizar los gastos contra la cuenta 129 (Resultado del ejercicio).",
        "ejemplo": "Compra de stock: 600 y 472 a 400 (Proveedores).",
    },
    {
        "cuenta": "626",
        "nombre": "Servicios bancarios y similares",
        "grupo": 6,
        "masa": "Cuenta de Gestión (Pérdidas y Ganancias / Gasto)",
        "saldoNatural": "Deudor",
        "seCarga": "Por las comisiones de mantenimiento, gastos de transferencia o comisiones de tarjeta del banco.",
        "seAbona": "A 31 de diciembre, en la regularización anual contra la cuenta 129.",
        "ejemplo": "Comisión bancaria: 626 (Servicios bancarios) a 572 (Bancos).",
    },
    {
        "cuenta": "640",
        "nombre": "Sueldos y salarios",
        "grupo": 6,
        "masa": "Cuenta de Gestión (Pérdidas y Ganancias / Gasto)",
        "saldoNatural": "Deudor",
        "seCarga": "Por el importe íntegro (bruto) de las remuneraciones devengadas por el personal de la empresa.",
        "seAbona": "A 31 de diciembre, en la regularización anual contra la cuenta 129.",
        "ejemplo": "Contabilizar nómina: 640 por el sueldo bruto pactado.",
    },
    {
        "cuenta": "681",
        "nombre": "Amortización del inmovilizado material",
        "grupo": 6,
        "masa": "Cuenta de Gestión (Pérdidas y Ganancias / Gasto)",
        "saldoNatural": "Deudor",
        "seCarga": "A 31 de diciembre, por la depreciación sistemática y efectiva anual de los activos del grupo 2.",
        "seAbona": "A 31 de diciembre, al regularizar contra la cuenta 129.",
        "ejemplo": "Dotación anual: 681 (Amortización) a 281 (Amortización acumulada).",
    },
    {
        "cuenta": "700",
        "nombre": "Ventas de mercaderías",
        "grupo": 7,
        "masa": "Cuenta de Gestión (Pérdidas y Ganancias / Ingreso)",
        "saldoNatural": "Acreedor",
        "seCarga": "A 31 de diciembre, al regularizar los ingresos contra la cuenta 129 (Resultado del ejercicio).",
        "seAbona": "Por el importe de las ventas de productos o mercaderías entregadas a clientes.",
        "ejemplo": "Venta facturada: 430 (Clientes) a 700 (Ventas) y 477 (IVA).",
    },
]


def _quitar_tildes(texto: str) -> str:
    """Normaliza texto eliminando acentos y diacríticos para búsquedas flexibles."""
    return "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    ).lower()


@router.get("/pgc/glosario", summary="Consultar el glosario interactivo oficial del Plan General Contable (PGC)")
def consultar_glosario_pgc(
    q: Optional[str] = Query(None, description="Búsqueda por código numérico (ej. 430) o nombre (ej. clientes)"),
):
    """Devuelve las fichas pedagógicas oficiales del PGC con reglas de cargo, abono y ejemplos."""
    if not q:
        return GLOSARIO_PGC_CATALOGO

    termino_original = q.strip().lower()
    termino = _quitar_tildes(termino_original)

    # Si es un código numérico exacto de cuenta (ej. "430", "572"), devolver directamente esa cuenta
    if termino_original.isdigit() and any(c["cuenta"] == termino_original for c in GLOSARIO_PGC_CATALOGO):
        return [c for c in GLOSARIO_PGC_CATALOGO if c["cuenta"] == termino_original]

    coincidentes = [
        c for c in GLOSARIO_PGC_CATALOGO
        if termino in _quitar_tildes(c["cuenta"])
        or termino in _quitar_tildes(c["nombre"])
        or termino in _quitar_tildes(c["masa"])
        or termino in _quitar_tildes(c["ejemplo"])
    ]
    return coincidentes
