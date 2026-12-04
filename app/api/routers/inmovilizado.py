"""Rutas de inmovilizado y amortizaciones (Fase R4)."""
from app.models import ActivoInmovilizadoDB, UsuarioDB
from app.schemas import ActivoInmovilizadoCrearIn, ActivoInmovilizadoOut, CENTIMO
from app.services import (
    _calcular_cuadro_amortizacion,
    _cargar_hoja,
    _registrar_actividad,
    _serializar_activo,
    _validar_fecha_factura,
)
from app.api.deps import empresa_id_para_escritura, get_usuario_actual
from app.db import _escritura, get_session
from app.core import clock
from decimal import Decimal
from decimal import ROUND_HALF_UP
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import List

router = APIRouter()


@router.post("/inmovilizado", status_code=status.HTTP_201_CREATED, response_model=ActivoInmovilizadoOut, summary="Dar de alta un bien de inmovilizado")
def crear_activo_inmovilizado(
    datos: ActivoInmovilizadoCrearIn,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    fecha = _validar_fecha_factura(datos.fechaAdquisicion)

    with _escritura:
        activo = ActivoInmovilizadoDB(
            usuario_id=usuario.id,
            empresa_id=empresa_id,
            nombre=datos.nombre.strip(),
            cuenta_activo=datos.cuentaActivo.strip(),
            cuenta_amortizacion="281",
            cuenta_gasto="681",
            fecha_adquisicion=fecha,
            precio_adquisicion=datos.precioAdquisicion,
            valor_residual=datos.valorResidual,
            vida_util_anios=datos.vidaUtilAnios,
            activo=True,
            creado_en=clock._ahora(),
        )
        session.add(activo)
        _registrar_actividad(
            session,
            usuario.id,
            "crear_inmovilizado",
            f"Alta inmovilizado {activo.nombre} ({activo.cuenta_activo}): {activo.precio_adquisicion}€",
            empresa_id=empresa_id,
        )
        session.commit()
        session.refresh(activo)

    return _serializar_activo(activo)


@router.get("/inmovilizado", response_model=List[ActivoInmovilizadoOut], summary="Listar elementos de inmovilizado de la empresa")
def listar_activos_inmovilizado(
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    activos = session.scalars(
        select(ActivoInmovilizadoDB)
        .where(ActivoInmovilizadoDB.empresa_id == empresa_id, ActivoInmovilizadoDB.activo.is_(True))
        .order_by(ActivoInmovilizadoDB.fecha_adquisicion.asc())
    ).all()
    return [_serializar_activo(a) for a in activos]


@router.get("/inmovilizado/{activo_id}/cuadro", summary="Obtener cuadro de amortización proyectado de un bien")
def obtener_cuadro_amortizacion_activo(
    activo_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    activo = session.get(ActivoInmovilizadoDB, activo_id)
    if activo is None or activo.usuario_id != usuario.id:
        raise HTTPException(status_code=404, detail="Elemento de inmovilizado no encontrado")

    cuadro = _calcular_cuadro_amortizacion(activo)
    return {
        "activo": _serializar_activo(activo),
        "cuadro": cuadro,
    }


@router.post("/hoja/{hoja_id}/inmovilizado/asiento-borrador", summary="Generar asiento borrador de amortización anual (681 a 281)")
def generar_asiento_amortizacion_anual(
    hoja_id: int,
    anio: int = Query(..., description="Año para el que se calcula la dotación a la amortización"),
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Calcula la suma de amortizaciones del ejercicio y devuelve el asiento borrador del PGC (681 a 281)."""
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    activos = session.scalars(
        select(ActivoInmovilizadoDB)
        .where(ActivoInmovilizadoDB.empresa_id == empresa_id, ActivoInmovilizadoDB.activo.is_(True))
    ).all()

    total_amortizacion = Decimal("0.00")
    desglose_bienes = []

    for a in activos:
        cuadro = _calcular_cuadro_amortizacion(a)
        cuota_anio = next((fila["cuota"] for fila in cuadro if fila["anio"] == anio), 0.0)
        if cuota_anio > 0:
            total_amortizacion += Decimal(str(cuota_anio))
            desglose_bienes.append({
                "nombre": a.nombre,
                "cuenta": a.cuenta_activo,
                "cuota": cuota_anio,
            })

    if total_amortizacion <= Decimal("0.00"):
        raise HTTPException(status_code=400, detail=f"No hay cuotas de amortización pendientes para el año {anio}")

    total_float = float(total_amortizacion.quantize(CENTIMO, rounding=ROUND_HALF_UP))
    asiento_borrador = {
        "fecha": f"{anio}-12-31",
        "concepto": f"Dotación a la amortización del inmovilizado material ({anio})",
        "lineasDebe": [
            {"cuenta": "681", "monto": total_float}
        ],
        "lineasHaber": [
            {"cuenta": "281", "monto": total_float}
        ]
    }

    return {
        "anio": anio,
        "totalAmortizacion": total_float,
        "desglose": desglose_bienes,
        "asiento": asiento_borrador,
    }
