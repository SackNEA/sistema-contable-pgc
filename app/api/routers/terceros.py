"""Rutas de terceros y subcuentas (Fase R4)."""
from app.models import TerceroDB, UsuarioDB
from app.schemas import TerceroActualizarIn, TerceroCrearIn, TerceroOut, TerceroRespuestaOut
from app.services import (
    _filtro_empresa_id,
    _generar_siguiente_subcuenta_tercero,
    _registrar_actividad,
    _serializar_tercero,
)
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
from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import List
from typing import Optional

router = APIRouter()


def _cargar_tercero(
    session: Session, usuario_id: int, tercero_id: int, empresa_id: int
) -> Optional[TerceroDB]:
    return session.scalar(
        select(TerceroDB).where(
            TerceroDB.id == tercero_id,
            TerceroDB.usuario_id == usuario_id,
            _filtro_empresa_id(session, usuario_id, empresa_id, TerceroDB.empresa_id),
        )
    )


@router.get("/terceros", response_model=List[TerceroOut], summary="Listar terceros del usuario")
def listar_terceros(
    tipo: Optional[str] = None,
    incluir_baja: bool = False,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    stmt = select(TerceroDB).where(
        TerceroDB.usuario_id == usuario.id,
        _filtro_empresa_id(session, usuario.id, empresa_id, TerceroDB.empresa_id),
    )
    if not incluir_baja:
        stmt = stmt.where(TerceroDB.activo.is_(True))
    if tipo is not None:
        t = tipo.strip().lower()
        if t in ("cliente", "proveedor"):
            stmt = stmt.where(TerceroDB.tipo == t)

    stmt = stmt.order_by(TerceroDB.subcuenta)
    terceros = session.scalars(stmt).all()
    return [_serializar_tercero(t) for t in terceros]


@router.get("/terceros/siguiente-subcuenta", summary="Obtener la siguiente subcuenta disponible")
def obtener_siguiente_subcuenta_tercero(
    tipo: str,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    t = tipo.strip().lower()
    if t not in ("cliente", "proveedor"):
        raise HTTPException(status_code=400, detail="El tipo debe ser 'cliente' o 'proveedor'")

    siguiente = _generar_siguiente_subcuenta_tercero(session, usuario.id, t)
    return {"siguiente": siguiente}


@router.get("/terceros/{tercero_id}", response_model=TerceroOut, summary="Obtener detalle de un tercero")
def obtener_tercero(
    tercero_id: int,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    t = _cargar_tercero(session, usuario.id, tercero_id, empresa_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Tercero no encontrado")
    return _serializar_tercero(t)


@router.post("/terceros", status_code=status.HTTP_201_CREATED, response_model=TerceroRespuestaOut, summary="Crear tercero")
def crear_tercero(
    datos: TerceroCrearIn,
    # EMPRESA-PARAM-TERCERO-INICIO
    empresa_id: int = Depends(empresa_id_para_escritura),
    # EMPRESA-PARAM-TERCERO-FIN
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    prefijo = "430" if datos.tipo == "cliente" else "400"
    limite_min = 4300001 if datos.tipo == "cliente" else 4000001
    limite_max = 4309999 if datos.tipo == "cliente" else 4009999

    with _escritura:
        if datos.subcuenta:
            sub = datos.subcuenta
            if not sub.startswith(prefijo):
                raise HTTPException(
                    status_code=400,
                    detail=f"La subcuenta de un {datos.tipo} debe comenzar por {prefijo}",
                )
            num_corr = int(sub)
            if num_corr < limite_min or num_corr > limite_max:
                raise HTTPException(
                    status_code=400,
                    detail=f"La subcuenta debe estar entre {prefijo}0001 y {prefijo}9999",
                )
            existente = session.scalar(
                select(TerceroDB).where(
                    TerceroDB.usuario_id == usuario.id,
                    TerceroDB.subcuenta == sub,
                )
            )
            if existente is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"La subcuenta {sub} ya está en uso",
                )
        else:
            sub = _generar_siguiente_subcuenta_tercero(session, usuario.id, datos.tipo)

        aviso = None
        cif_limpio = datos.cifNif or ""
        if cif_limpio:
            coincidente = session.scalar(
                select(TerceroDB).where(
                    TerceroDB.usuario_id == usuario.id,
                    TerceroDB.activo.is_(True),
                    TerceroDB.cif_nif == cif_limpio,
                )
            )
            if coincidente is not None:
                aviso = f"Ya existe un {coincidente.tipo} activo ({coincidente.nombre}) con el NIF/CIF {cif_limpio}"

        nuevo = TerceroDB(
            # EMPRESA-TERCERO-ALTA-INICIO
            empresa_id=empresa_id,
            # EMPRESA-TERCERO-ALTA-FIN
            usuario_id=usuario.id,
            tipo=datos.tipo,
            subcuenta=sub,
            nombre=datos.nombre,
            cif_nif=cif_limpio,
            sector=datos.sector,
            activo=True,
            creado_en=clock._ahora(),
        )
        session.add(nuevo)
        # AUDITORIA-TERCERO-INICIO
        _registrar_actividad(
            session,
            usuario.id,
            "crear_tercero",
            f"Tercero {sub}: {datos.nombre}",
            empresa_id=empresa_id,
        )
        # AUDITORIA-TERCERO-FIN
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(status_code=409, detail=f"La subcuenta {sub} ya está en uso")

        session.refresh(nuevo)

    return {"tercero": _serializar_tercero(nuevo), "aviso": aviso}


@router.put("/terceros/{tercero_id}", response_model=TerceroRespuestaOut, summary="Actualizar datos de un tercero")
def actualizar_tercero(
    tercero_id: int,
    datos: TerceroActualizarIn,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        t = _cargar_tercero(session, usuario.id, tercero_id, empresa_id)
        if t is None:
            raise HTTPException(status_code=404, detail="Tercero no encontrado")

        if datos.nombre is not None:
            t.nombre = datos.nombre
        if datos.sector is not None:
            t.sector = datos.sector
        if datos.activo is not None:
            t.activo = datos.activo

        aviso = None
        if datos.cifNif is not None:
            cif_limpio = datos.cifNif
            t.cif_nif = cif_limpio
            if cif_limpio and t.activo:
                coincidente = session.scalar(
                    select(TerceroDB).where(
                        TerceroDB.usuario_id == usuario.id,
                        TerceroDB.activo.is_(True),
                        TerceroDB.cif_nif == cif_limpio,
                        TerceroDB.id != t.id,
                    )
                )
                if coincidente is not None:
                    aviso = f"Ya existe otro {coincidente.tipo} activo ({coincidente.nombre}) con el NIF/CIF {cif_limpio}"

        session.commit()
        session.refresh(t)

    return {"tercero": _serializar_tercero(t), "aviso": aviso}


@router.delete("/terceros/{tercero_id}", summary="Baja lógica de un tercero")
def eliminar_tercero(
    tercero_id: int,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        t = _cargar_tercero(session, usuario.id, tercero_id, empresa_id)
        if t is None:
            raise HTTPException(status_code=404, detail="Tercero no encontrado")

        t.activo = False
        # AUDITORIA-DELTERCERO-INICIO
        _registrar_actividad(
            session,
            usuario.id,
            "eliminar_tercero",
            f"Baja de tercero {t.subcuenta}: {t.nombre}",
            empresa_id=t.empresa_id,
        )
        # AUDITORIA-DELTERCERO-FIN
        session.commit()

    return {"desactivado": True, "id": tercero_id}
