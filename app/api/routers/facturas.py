"""Rutas de facturación y Veri*Factu (Fase R4)."""
from app.models import FacturaDB, UsuarioDB
from app.schemas import (
    AsientoBorradorOut,
    FacturaBorradorIn,
    FacturaBorradorRespuestaOut,
    FacturaCrearIn,
    FacturaOut,
    FacturaRespuestaOut,
    LineaBorradorOut,
)
from app.services import (
    _asientos_anuladores_hoja,
    _calcular_hash_verifactu,
    _cargar_hoja,
    _registrar_actividad,
    _serializar_factura,
    _validar_fecha_factura,
    _validar_y_resolver_factura,
)
from app.api.deps import (
    empresa_id_para_escritura,
    empresa_id_para_lectura,
    get_usuario_actual,
)
from app.db import _escritura, get_session
from app.core import clock
from decimal import Decimal
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload
from typing import List
from typing import Optional

router = APIRouter()


@router.post(
    "/hoja/{hoja_id}/facturas/borrador",
    response_model=FacturaBorradorRespuestaOut,
    summary="Generar asiento borrador para una factura",
)
def generar_borrador_factura(
    hoja_id: int,
    datos: FacturaBorradorIn,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    tercero, cta, cuota_iva, total, concepto = _validar_y_resolver_factura(
        session, usuario.id, hoja.pk, datos, empresa_id=hoja.empresa_id
    )

    if datos.tipo.strip().lower() == "emitida":
        debe = [LineaBorradorOut(cuenta=tercero.subcuenta, monto=float(total))]
        haber = [LineaBorradorOut(cuenta=cta, monto=float(datos.baseImponible))]
        if cuota_iva > Decimal("0.00"):
            haber.append(LineaBorradorOut(cuenta="477", monto=float(cuota_iva)))
    else:
        debe = [LineaBorradorOut(cuenta=cta, monto=float(datos.baseImponible))]
        if cuota_iva > Decimal("0.00"):
            debe.append(LineaBorradorOut(cuenta="472", monto=float(cuota_iva)))
        haber = [LineaBorradorOut(cuenta=tercero.subcuenta, monto=float(total))]

    asiento_borrador = AsientoBorradorOut(
        fecha=datos.fecha.strip(),
        concepto=concepto,
        lineasDebe=debe,
        lineasHaber=haber,
    )

    return {
        "baseImponible": datos.baseImponible,
        "tipoIva": datos.tipoIva,
        "cuotaIva": cuota_iva,
        "total": total,
        "asiento": asiento_borrador,
    }


@router.post(
    "/hoja/{hoja_id}/facturas",
    status_code=status.HTTP_201_CREATED,
    response_model=FacturaRespuestaOut,
    summary="Registrar factura asociada a un asiento",
)
def registrar_factura(
    hoja_id: int,
    datos: FacturaCrearIn,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
        if hoja is None:
            raise HTTPException(status_code=404, detail="Hoja no encontrada")

        tercero, cta, cuota_iva, total, concepto = _validar_y_resolver_factura(
            session, usuario.id, hoja.pk, datos, empresa_id=hoja.empresa_id
        )

        existente_asiento = session.scalar(
            select(FacturaDB).where(
                FacturaDB.hoja_id == hoja.pk,
                FacturaDB.asiento_num == datos.asientoNum,
            )
        )
        if existente_asiento is not None:
            raise HTTPException(
                status_code=409,
                detail=f"El asiento nº {datos.asientoNum} ya está asociado a otra factura",
            )

        num_fac = datos.numeroFactura.strip()
        asientos_anuladores = _asientos_anuladores_hoja(session, hoja.pk)

        coincidentes = session.scalars(
            select(FacturaDB).where(
                FacturaDB.hoja_id == hoja.pk,
                FacturaDB.tipo == datos.tipo.strip().lower(),
                FacturaDB.tercero_id == tercero.id,
                FacturaDB.numero_factura == num_fac,
            )
        ).all()

        aviso = None
        for f_coinc in coincidentes:
            if f_coinc.asiento_num not in asientos_anuladores:
                aviso = f"Ya existe una factura {f_coinc.tipo} activa con el número '{num_fac}' para este tercero"
                break

        ahora_fac = clock._ahora()
        tipo_norm = datos.tipo.strip().lower()

        # Encadenamiento Veri*Factu: buscar la última factura emitida de la hoja
        ultima_emitida = session.scalar(
            select(FacturaDB)
            .where(FacturaDB.hoja_id == hoja.pk, FacturaDB.tipo == "emitida")
            .order_by(FacturaDB.id.desc())
        )
        hash_ant = (ultima_emitida.hash_registro if ultima_emitida and ultima_emitida.hash_registro else "") if tipo_norm == "emitida" else None
        hash_reg = _calcular_hash_verifactu(
            hash_ant,
            tercero.cif_nif or "",
            num_fac,
            datos.fecha.strip(),
            total,
            cuota_iva,
            ahora_fac,
        ) if tipo_norm == "emitida" else None

        nueva_factura = FacturaDB(
            # EMPRESA-FACTURA-ALTA-INICIO
            empresa_id=hoja.empresa_id,
            # EMPRESA-FACTURA-ALTA-FIN
            usuario_id=usuario.id,
            hoja_id=hoja.pk,
            tercero_id=tercero.id,
            tipo=tipo_norm,
            numero_factura=num_fac,
            fecha=datos.fecha.strip(),
            concepto=concepto,
            base_imponible=datos.baseImponible,
            tipo_iva=datos.tipoIva,
            cuota_iva=cuota_iva,
            total=total,
            cuenta_contrapartida=cta,
            asiento_num=datos.asientoNum,
            hash_registro=hash_reg,
            hash_anterior=hash_ant,
            creado_en=ahora_fac,
        )
        session.add(nueva_factura)
        # AUDITORIA-FACTURA-INICIO
        _registrar_actividad(
            session,
            usuario.id,
            "registrar_factura",
            f"Factura {nueva_factura.tipo} {nueva_factura.numero_factura} (asiento {nueva_factura.asiento_num})",
            empresa_id=hoja.empresa_id,
        )
        # AUDITORIA-FACTURA-FIN

        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"El asiento nº {datos.asientoNum} ya está asociado a otra factura",
            )

        session.refresh(nueva_factura)

    return {"factura": _serializar_factura(nueva_factura, anulada=False), "aviso": aviso}


@router.get(
    "/hoja/{hoja_id}/facturas",
    response_model=List[FacturaOut],
    summary="Listar facturas registradas en una hoja",
)
def listar_facturas(
    hoja_id: int,
    tipo: Optional[str] = None,
    desde: Optional[str] = None,
    hasta: Optional[str] = None,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    stmt = select(FacturaDB).where(FacturaDB.hoja_id == hoja.pk).options(selectinload(FacturaDB.tercero))

    if tipo is not None:
        t = tipo.strip().lower()
        if t in ("emitida", "recibida"):
            stmt = stmt.where(FacturaDB.tipo == t)

    if desde is not None:
        d = _validar_fecha_factura(desde)
        stmt = stmt.where(FacturaDB.fecha >= d)

    if hasta is not None:
        h = _validar_fecha_factura(hasta)
        stmt = stmt.where(FacturaDB.fecha <= h)

    stmt = stmt.order_by(FacturaDB.fecha.asc(), FacturaDB.asiento_num.asc())
    facturas = session.scalars(stmt).all()

    asientos_anuladores = _asientos_anuladores_hoja(session, hoja.pk)

    return [_serializar_factura(f, anulada=(f.asiento_num in asientos_anuladores)) for f in facturas]


@router.get("/hoja/{hoja_id}/facturas/verificar-cadena", summary="Auditar y certificar la integridad de la cadena Veri*Factu de facturas emitidas")
def verificar_cadena_verifactu(
    hoja_id: int,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Verifica que ninguna factura emitida haya sido alterada, manipulada o borrada por detrás."""
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    facturas = session.scalars(
        select(FacturaDB)
        .where(FacturaDB.hoja_id == hoja.pk, FacturaDB.tipo == "emitida")
        .options(selectinload(FacturaDB.tercero))
        .order_by(FacturaDB.id.asc())
    ).all()

    cadena_valida = True
    hash_esperado_anterior = ""
    factura_invalida_id = None
    motivo_error = None

    for f in facturas:
        if not f.hash_registro:
            continue

        # 1. Comprobar que apunta a la huella de la factura anterior
        if (f.hash_anterior or "") != hash_esperado_anterior:
            cadena_valida = False
            factura_invalida_id = f.id
            motivo_error = f"Rotura de cadena en factura nº {f.numero_factura}: el enlace anterior no coincide."
            break

        # 2. Recalcular el hash para asegurar que nadie alteró importes en la base de datos
        recalculado = _calcular_hash_verifactu(
            f.hash_anterior or "",
            f.tercero.cif_nif or "" if f.tercero else "",
            f.numero_factura,
            f.fecha,
            f.total,
            f.cuota_iva,
            f.creado_en,
        )
        if recalculado != f.hash_registro:
            cadena_valida = False
            factura_invalida_id = f.id
            motivo_error = f"Manipulación detectada en factura nº {f.numero_factura}: el hash SHA-256 no coincide con los importes."
            break

        hash_esperado_anterior = f.hash_registro

    return {
        "normativa": "Reglamento Veri*Factu (Real Decreto 1007/2023 / Ley 11/2021 Antifraude)",
        "hojaId": hoja.id,
        "numFacturasAuditadas": len(facturas),
        "cadenaIntegra": cadena_valida,
        "estado": "CERTIFICADO_VALIDO" if cadena_valida else "CADENA_ALTERADA",
        "facturaInvalidaId": factura_invalida_id,
        "detalle": motivo_error or "Todos los registros de facturación conservan su trazabilidad e inalterabilidad legal.",
        "ultimaHuella": hash_esperado_anterior or None,
    }
