"""Servicio de dominio de facturación y Veri*Factu (Fase R3)."""
import hashlib
import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AsientoDB, FacturaDB, TerceroDB
from app.schemas import CENTIMO, FacturaBorradorIn
from app.services.util import _iso


TIPOS_IVA_PERMITIDOS = {Decimal("0.00"), Decimal("4.00"), Decimal("10.00"), Decimal("21.00")}


def _validar_fecha_factura(f_str: str) -> str:
    s = f_str.strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        raise HTTPException(status_code=422, detail="Formato de fecha inválido (use YYYY-MM-DD)")
    y, m, d = [int(x) for x in s.split("-")]
    if y < 1900 or y > 2100:
        raise HTTPException(status_code=422, detail="Año de la fecha fuera del rango 1900-2100")
    if m < 1 or m > 12:
        raise HTTPException(status_code=422, detail="Mes de la fecha inválido")
    bisiesto = (y % 4 == 0 and y % 100 != 0) or (y % 400 == 0)
    dias_mes = [0, 31, 29 if bisiesto else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if d < 1 or d > dias_mes[m]:
        raise HTTPException(status_code=422, detail=f"Día inválido para el mes {m}/{y}")
    return s


def _validar_y_resolver_factura(
    session: Session,
    usuario_id: int,
    hoja_pk: int,
    datos: FacturaBorradorIn,
    empresa_id: int | None = None,
) -> tuple[TerceroDB, str, Decimal, Decimal, str]:
    tipo = datos.tipo.strip().lower()
    if tipo not in ("emitida", "recibida"):
        raise HTTPException(status_code=422, detail="El tipo de factura debe ser 'emitida' o 'recibida'")

    # Validación de formato de fecha (el resultado no se usa aquí, pero la
    # comprobación debe fallar antes de tocar la base de datos).
    _validar_fecha_factura(datos.fecha)

    tercero = session.get(TerceroDB, datos.terceroId)
    if tercero is None or tercero.usuario_id != usuario_id:
        raise HTTPException(status_code=404, detail="Tercero no encontrado")
    if (
        empresa_id is not None
        and tercero.empresa_id is not None
        and tercero.empresa_id != empresa_id
    ):
        raise HTTPException(status_code=404, detail="Tercero no encontrado")
    if not tercero.activo:
        raise HTTPException(status_code=422, detail="El tercero seleccionado está dado de baja")

    if tipo == "emitida" and tercero.tipo != "cliente":
        raise HTTPException(status_code=422, detail="Una factura emitida debe asociarse a un cliente")
    if tipo == "recibida" and tercero.tipo != "proveedor":
        raise HTTPException(status_code=422, detail="Una factura recibida debe asociarse a un proveedor")

    if datos.tipoIva not in TIPOS_IVA_PERMITIDOS:
        raise HTTPException(status_code=422, detail="Tipo de IVA no permitido (solo se admiten 0, 4, 10 y 21 %)")

    cuota_iva = (datos.baseImponible * datos.tipoIva / Decimal("100")).quantize(CENTIMO, rounding=ROUND_HALF_UP)
    total = datos.baseImponible + cuota_iva

    if datos.cuentaContrapartida:
        cta = datos.cuentaContrapartida.strip()
        if not re.match(r"^[0-9]{3,12}$", cta):
            raise HTTPException(status_code=422, detail="La cuenta de contrapartida debe tener entre 3 y 12 dígitos numéricos")
        if tipo == "emitida" and not cta.startswith("7"):
            raise HTTPException(status_code=422, detail="En facturas emitidas la contrapartida debe ser del grupo 7")
        if tipo == "recibida" and not (cta.startswith("6") or cta.startswith("2")):
            raise HTTPException(status_code=422, detail="En facturas recibidas la contrapartida debe ser del grupo 6 o del grupo 2")
    else:
        cta = "700" if tipo == "emitida" else "600"

    concepto = (datos.concepto or "").strip()
    if not concepto:
        num = datos.numeroFactura.strip()
        concepto = f"Factura emitida nº {num} - {tercero.nombre}" if tipo == "emitida" else f"Factura recibida nº {num} - {tercero.nombre}"
    concepto = concepto[:150]

    return tercero, cta, cuota_iva, total, concepto


def _asientos_anuladores_hoja(session: Session, hoja_pk: int) -> set[int]:
    return set(
        session.scalars(
            select(AsientoDB.anula_a).where(
                AsientoDB.hoja_id == hoja_pk,
                AsientoDB.anula_a.isnot(None),
            )
        ).all()
    )


def _calcular_hash_verifactu(
    hash_anterior: str,
    nif_tercero: str,
    numero_factura: str,
    fecha: str,
    total: Decimal,
    cuota_iva: Decimal,
    fecha_creacion: datetime,
) -> str:
    """Calcula la huella SHA-256 encadenada según el reglamento Veri*Factu (RD 1007/2023)."""
    h_ant = hash_anterior or "INICIO_CADENA_VERIFACTU"
    cadena = f"{h_ant}|{nif_tercero.strip()}|{numero_factura.strip()}|{fecha}|{total:.2f}|{cuota_iva:.2f}|{fecha_creacion.strftime('%Y%m%d%H%M%S')}"
    return hashlib.sha256(cadena.encode("utf-8")).hexdigest()


def _serializar_factura(f: FacturaDB, anulada: bool) -> dict:
    return {
        "id": f.id,
        "tipo": f.tipo,
        "terceroId": f.tercero_id,
        "terceroNombre": f.tercero.nombre,
        "terceroSubcuenta": f.tercero.subcuenta,
        "numeroFactura": f.numero_factura,
        "fecha": f.fecha,
        "concepto": f.concepto,
        "baseImponible": f.base_imponible,
        "tipoIva": f.tipo_iva,
        "cuotaIva": f.cuota_iva,
        "total": f.total,
        "cuentaContrapartida": f.cuenta_contrapartida,
        "asientoNum": f.asiento_num,
        "anulada": anulada,
        "hashRegistro": getattr(f, "hash_registro", None),
        "hashAnterior": getattr(f, "hash_anterior", None),
        "creadoEn": _iso(f.creado_en),
    }
