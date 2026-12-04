"""Rutas del diario contable: estado, hojas y asientos (Fase R4)."""
from app.models import AsientoDB, HojaDB, UsuarioDB
from app.schemas import Asiento, HojaDiario
from app.services import (
    MENSAJES,
    _alta_hoja,
    _asiento_db,
    _cargar_hoja,
    _descuadrados,
    _firma_modelo,
    _firma_orm,
    _nombre_copia,
    _reescribir_hoja,
    _registrar_actividad,
    _resumen,
    _serializar_hoja,
    _siguiente_id_hoja,
    _totales,
    _validar_anulaciones,
)
from app.services import _filtro_empresa_id
from app.api.deps import (
    empresa_id_para_escritura,
    empresa_id_para_lectura,
    get_usuario_actual,
)
from app.db import _escritura, get_session
from app.core import clock
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload

router = APIRouter()


@router.get("/estado", summary="Obtener el estado completo de la contabilidad")
def obtener_estado(
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hojas = session.scalars(
        select(HojaDB)
        .where(
            HojaDB.usuario_id == usuario.id,
            _filtro_empresa_id(session, usuario.id, empresa_id, HojaDB.empresa_id),
        )
        .options(selectinload(HojaDB.asientos).selectinload(AsientoDB.lineas))
        .order_by(HojaDB.id)
    ).all()
    activa = max(hojas, key=lambda h: (h.actualizada_en, h.id), default=None)
    return {
        "hojas": [_serializar_hoja(h) for h in hojas],
        "hojaActivaId": activa.id if activa else None,
    }


@router.get("/hoja/{hoja_id}", summary="Obtener una hoja con su versión actual")
def obtener_hoja(
    hoja_id: int,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")
    return _serializar_hoja(hoja)


@router.put("/hoja/{hoja_id}", summary="Sincronizar una hoja completa con control de versiones (admite borradores)")
def guardar_hoja(
    hoja_id: int,
    hoja: HojaDiario,
    # EMPRESA-PARAM-INICIO
    empresa_id: int = Depends(empresa_id_para_escritura),
    # EMPRESA-PARAM-FIN
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    if hoja.id != hoja_id:
        raise HTTPException(status_code=400, detail="El id de la URL no coincide con el id de la hoja")

    ids = [a.id for a in hoja.asientos]
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=400, detail="Hay asientos con id repetido en la hoja")

    _validar_anulaciones(hoja.asientos)

    descuadrados = _descuadrados(hoja.asientos)
    copia = None

    with _escritura:
        ahora = clock._ahora()
        actual = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)

        if actual is None:
            # Si existe una hoja con el mismo id pero en otra empresa, no se
            # sobrescribe ni se revela: se comporta como inexistente.
            if session.scalar(
                select(HojaDB).where(
                    HojaDB.usuario_id == usuario.id, HojaDB.id == hoja_id
                )
            ) is not None:
                raise HTTPException(status_code=404, detail="Hoja no encontrada")
            resultado, destino = "creada", _alta_hoja(
                session,
                usuario.id,
                hoja_id,
                hoja.nombre,
                hoja.asientos,
                ahora,
                hoja.ultimoNumAsiento or 0,
            )
        elif _firma_orm(actual) == _firma_modelo(hoja):
            resultado, destino = "sin_cambios", actual
            actual.ultimo_num_asiento = max(actual.ultimo_num_asiento or 0, hoja.ultimoNumAsiento or 0)
        elif hoja.version is None or hoja.version == actual.version:
            _reescribir_hoja(session, actual, hoja, ahora)
            resultado, destino = "actualizada", actual
        else:
            copia = _alta_hoja(
                session,
                usuario.id,
                _siguiente_id_hoja(session, usuario.id),
                _nombre_copia(session, usuario.id, hoja.nombre),
                hoja.asientos,
                ahora,
                hoja.ultimoNumAsiento or 0,
            )
            resultado, destino = "copia_local", actual

        # EMPRESA-HOJA-ALTA-INICIO
        if destino.empresa_id is None:
            destino.empresa_id = empresa_id
        if copia is not None and copia.empresa_id is None:
            copia.empresa_id = empresa_id
        # EMPRESA-HOJA-ALTA-FIN

        # AUDITORIA-HOJA-INICIO
        accion_hoja = "crear_hoja" if resultado == "creada" else ("modificar_hoja" if resultado == "actualizada" else "conflicto_hoja")
        _registrar_actividad(
            session,
            usuario.id,
            accion_hoja,
            f"Hoja {destino.id}: {destino.nombre}",
            empresa_id=destino.empresa_id,
        )
        # AUDITORIA-HOJA-FIN

        session.commit()
        resumen_hoja = {**_resumen(destino), "ultimoNumAsiento": destino.ultimo_num_asiento}
        resumen_copia = (
            {**_resumen(copia), "ultimoNumAsiento": copia.ultimo_num_asiento}
            if copia is not None
            else None
        )

    return {
        "mensaje": MENSAJES[resultado],
        "resultado": resultado,
        "hoja": resumen_hoja,
        "copia": resumen_copia,
        "asientos": len(hoja.asientos),
        "descuadrados": descuadrados,
    }


@router.delete("/hoja/{hoja_id}", summary="Eliminar una hoja (idempotente)")
def eliminar_hoja(
    hoja_id: int,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
        if hoja is None:
            return {"eliminada": False}
        # AUDITORIA-DELHOJA-INICIO
        _registrar_actividad(
            session,
            usuario.id,
            "eliminar_hoja",
            f"Hoja {hoja_id}: {hoja.nombre}",
            empresa_id=hoja.empresa_id,
        )
        # AUDITORIA-DELHOJA-FIN
        session.delete(hoja)
        session.commit()
    return {"eliminada": True}


@router.post("/asiento/{hoja_id}", summary="Guardar un asiento validado (descuadre = error)", deprecated=True)
def guardar_asiento(
    hoja_id: int,
    asiento: Asiento,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    debe, haber = _totales(asiento)
    if debe != haber:
        raise HTTPException(
            status_code=400,
            detail=f"El asiento está descuadrado (Debe: {debe:.2f}€, Haber: {haber:.2f}€)",
        )

    with _escritura:
        hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
        if hoja is None:
            raise HTTPException(status_code=404, detail="Hoja no encontrada")

        if asiento.anulaA is not None:
            if asiento.anulaA == asiento.id:
                raise HTTPException(status_code=400, detail="Un asiento no puede anularse a sí mismo")
            objetivo = session.scalar(
                select(AsientoDB).where(AsientoDB.hoja_id == hoja.pk, AsientoDB.num == asiento.anulaA)
            )
            if objetivo is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"El asiento {asiento.anulaA} al que anula no existe en la hoja",
                )
            if objetivo.anula_a is not None:
                raise HTTPException(
                    status_code=400,
                    detail=f"No se puede anular el asiento {asiento.anulaA} porque es un contra-asiento",
                )
            ya_anulado = session.scalar(
                select(AsientoDB).where(
                    AsientoDB.hoja_id == hoja.pk,
                    AsientoDB.anula_a == asiento.anulaA,
                    AsientoDB.num != asiento.id,
                )
            )
            if ya_anulado is not None:
                raise HTTPException(
                    status_code=400,
                    detail=f"El asiento {asiento.anulaA} ya ha sido anulado por otro asiento",
                )

        existente = session.scalar(
            select(AsientoDB).where(AsientoDB.hoja_id == hoja.pk, AsientoDB.num == asiento.id)
        )
        if existente is not None:
            posicion = existente.posicion
            session.delete(existente)
            session.flush()
        else:
            ultima = session.scalar(
                select(func.max(AsientoDB.posicion)).where(AsientoDB.hoja_id == hoja.pk)
            )
            posicion = 0 if ultima is None else ultima + 1

        session.add(_asiento_db(hoja.pk, posicion, asiento))
        hoja.version += 1
        hoja.ultimo_num_asiento = max(hoja.ultimo_num_asiento or 0, asiento.id)
        hoja.actualizada_en = clock._ahora()
        # AUDITORIA-ASIENTO-INICIO
        accion_asiento = "anular_asiento" if asiento.anulaA is not None else "guardar_asiento"
        detalle_asiento = (
            f"Asiento {asiento.id} anula al asiento {asiento.anulaA} en hoja {hoja.id}"
            if asiento.anulaA is not None
            else f"Asiento {asiento.id} en hoja {hoja.id}"
        )
        _registrar_actividad(
            session,
            usuario.id,
            accion_asiento,
            detalle_asiento,
            empresa_id=hoja.empresa_id,
        )
        # AUDITORIA-ASIENTO-FIN
        session.commit()

    return {"mensaje": "Asiento procesado con éxito por el servidor Python", "asiento": asiento.model_dump()}
