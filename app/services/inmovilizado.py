"""Servicio de dominio del inmovilizado y sus amortizaciones (Fase R3)."""
from decimal import Decimal, ROUND_HALF_UP

from app.models import ActivoInmovilizadoDB
from app.schemas import CENTIMO
from app.services.util import _iso


def _calcular_cuadro_amortizacion(activo: ActivoInmovilizadoDB) -> list[dict]:
    """Genera el cuadro de amortización lineal año por año según el PGC."""
    base_amortizable = activo.precio_adquisicion - activo.valor_residual
    if base_amortizable <= Decimal("0.00") or activo.vida_util_anios <= 0:
        return []

    cuota_estandar = (base_amortizable / Decimal(activo.vida_util_anios)).quantize(CENTIMO, rounding=ROUND_HALF_UP)
    anio_inicio = int(activo.fecha_adquisicion[:4])
    cuadro = []
    acumulada = Decimal("0.00")

    for i in range(activo.vida_util_anios):
        anio = anio_inicio + i
        if i == activo.vida_util_anios - 1:
            # En el último año se ajusta el céntimo residual exacto
            cuota = base_amortizable - acumulada
        else:
            cuota = cuota_estandar

        acumulada += cuota
        vnc = activo.precio_adquisicion - acumulada  # Valor Neto Contable

        cuadro.append({
            "anio": anio,
            "cuota": float(cuota),
            "amortizacionAcumulada": float(acumulada),
            "valorNetoContable": float(vnc),
        })

    return cuadro


def _serializar_activo(a: ActivoInmovilizadoDB) -> dict:
    base = a.precio_adquisicion - a.valor_residual
    cuota = (base / Decimal(max(a.vida_util_anios, 1))).quantize(CENTIMO, rounding=ROUND_HALF_UP)
    return {
        "id": a.id,
        "nombre": a.nombre,
        "cuentaActivo": a.cuenta_activo,
        "cuentaAmortizacion": a.cuenta_amortizacion,
        "cuentaGasto": a.cuenta_gasto,
        "fechaAdquisicion": a.fecha_adquisicion,
        "precioAdquisicion": a.precio_adquisicion,
        "valorResidual": a.valor_residual,
        "vidaUtilAnios": a.vida_util_anios,
        "cuotaAnualEstimada": cuota,
        "activo": a.activo,
        "creadoEn": _iso(a.creado_en),
    }
