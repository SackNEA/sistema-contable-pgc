"""Rutas de empresas, miembros, auditoría y backup (Fase R4)."""
from app.models import (
    AsientoDB,
    EmpresaDB,
    EmpresaUsuarioDB,
    FacturaDB,
    HojaDB,
    RegistroActividadDB,
    TerceroDB,
    UsuarioDB,
)
from app.schemas import (
    AuditoriaExportarIn,
    EmpresaActualizarIn,
    EmpresaCrearIn,
    EmpresaOut,
    EmpresaPremiumIn,
    MAX_EMPRESAS_POR_USUARIO,
    MiembroActualizarIn,
    MiembroCrearIn,
    MiembroOut,
    ROLES_EMPRESA,
    RegistroActividadOut,
)
from app.services import (
    _asientos_anuladores_hoja,
    _exigir_rol_empresa,
    _iso,
    _registrar_actividad,
    _serializar_factura,
    _serializar_hoja,
    _serializar_tercero,
    _validar_fecha_factura,
)
from app.api.deps import _empresa_id_de_cabecera, exigir_no_demo, get_usuario_actual
from app.db import _escritura, get_session
from app.core import clock
from datetime import datetime
from fastapi import APIRouter
from fastapi import Body
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Request
from fastapi import status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload
from typing import List
from typing import Optional

router = APIRouter()


@router.post("/empresas", status_code=status.HTTP_201_CREATED, response_model=EmpresaOut, summary="Crear una nueva empresa")
def crear_empresa(
    datos: EmpresaCrearIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    with _escritura:
        num_empresas = session.scalar(
            select(func.count(EmpresaUsuarioDB.id)).where(EmpresaUsuarioDB.usuario_id == usuario.id)
        ) or 0
        if num_empresas >= MAX_EMPRESAS_POR_USUARIO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Límite alcanzado: máximo {MAX_EMPRESAS_POR_USUARIO} empresas por usuario",
            )

        nueva_empresa = EmpresaDB(
            nombre=datos.nombre,
            creada_en=clock._ahora(),
        )
        session.add(nueva_empresa)
        session.flush()

        nueva_membresia = EmpresaUsuarioDB(
            empresa_id=nueva_empresa.id,
            usuario_id=usuario.id,
            rol="admin",
            creada_en=clock._ahora(),
        )
        session.add(nueva_membresia)
        session.commit()
        session.refresh(nueva_empresa)

    return {
        "id": nueva_empresa.id,
        "nombre": nueva_empresa.nombre,
        "rol": "admin",
        "esPremium": getattr(nueva_empresa, "es_premium", False),
        "creadaEn": _iso(nueva_empresa.creada_en),
    }


@router.get("/empresas", response_model=List[EmpresaOut], summary="Listar empresas del usuario autenticado")
def listar_mis_empresas(
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        stmt = (
            select(EmpresaUsuarioDB)
            .where(EmpresaUsuarioDB.usuario_id == usuario.id)
            .options(selectinload(EmpresaUsuarioDB.empresa))
            .order_by(EmpresaUsuarioDB.id.asc())
        )
        membresias = session.scalars(stmt).all()

        if not membresias:
            empresa_def = EmpresaDB(nombre="Mi empresa", creada_en=clock._ahora())
            session.add(empresa_def)
            session.flush()
            membresia_def = EmpresaUsuarioDB(
                empresa_id=empresa_def.id,
                usuario_id=usuario.id,
                rol="admin",
                creada_en=clock._ahora(),
            )
            session.add(membresia_def)
            session.commit()
            session.refresh(empresa_def)
            membresias = [membresia_def]

    return [
        {
            "id": m.empresa.id,
            "nombre": m.empresa.nombre,
            "rol": m.rol,
            "esPremium": getattr(m.empresa, "es_premium", False),
            "creadaEn": _iso(m.empresa.creada_en),
        }
        for m in membresias
    ]


@router.get("/empresas/activa", response_model=EmpresaOut, summary="Obtener empresa activa indicada en X-Empresa-Id")
def obtener_empresa_activa(
    empresa_id: int = Depends(_empresa_id_de_cabecera),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    membresia = _exigir_rol_empresa(session, usuario.id, empresa_id, ROLES_EMPRESA)
    return {
        "id": membresia.empresa.id,
        "nombre": membresia.empresa.nombre,
        "rol": membresia.rol,
        "esPremium": getattr(membresia.empresa, "es_premium", False),
        "creadaEn": _iso(membresia.empresa.creada_en),
    }


@router.put("/empresas/{id}", response_model=EmpresaOut, summary="Renombrar empresa (solo admin)")
def actualizar_empresa(
    id: int,
    datos: EmpresaActualizarIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    with _escritura:
        membresia = _exigir_rol_empresa(session, usuario.id, id, {"admin"})
        membresia.empresa.nombre = datos.nombre
        session.commit()
        session.refresh(membresia.empresa)

    return {
        "id": membresia.empresa.id,
        "nombre": membresia.empresa.nombre,
        "rol": membresia.rol,
        "esPremium": getattr(membresia.empresa, "es_premium", False),
        "creadaEn": _iso(membresia.empresa.creada_en),
    }


@router.put("/empresas/{id}/premium", response_model=EmpresaOut, summary="Activar o alternar estado premium de la empresa (solo admin)")
def alternar_premium_empresa(
    id: int,
    datos: Optional[EmpresaPremiumIn] = Body(None),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    # A5: el rol "admin" de una empresa no es un rol de plataforma. Solo un
    # administrador global puede cambiar el estado premium para evitar que un
    # admin de empresa se autoconceda privilegios de pago.
    if usuario.rol != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador de la plataforma puede cambiar el estado premium",
        )

    with _escritura:
        membresia = _exigir_rol_empresa(session, usuario.id, id, {"admin"})
        if datos is not None and datos.esPremium is not None:
            membresia.empresa.es_premium = bool(datos.esPremium)
        else:
            membresia.empresa.es_premium = not bool(getattr(membresia.empresa, "es_premium", False))

        _registrar_actividad(
            session,
            usuario.id,
            "cambiar_premium",
            f"Estado premium cambiado a {membresia.empresa.es_premium}",
            empresa_id=id,
        )
        session.commit()
        session.refresh(membresia.empresa)

    return {
        "id": membresia.empresa.id,
        "nombre": membresia.empresa.nombre,
        "rol": membresia.rol,
        "esPremium": membresia.empresa.es_premium,
        "creadaEn": _iso(membresia.empresa.creada_en),
    }


@router.get("/empresas/{id}/miembros", response_model=List[MiembroOut], summary="Listar miembros de una empresa")
def listar_miembros_empresa(
    id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    _exigir_rol_empresa(session, usuario.id, id, ROLES_EMPRESA)

    stmt = (
        select(EmpresaUsuarioDB)
        .where(EmpresaUsuarioDB.empresa_id == id)
        .options(selectinload(EmpresaUsuarioDB.usuario))
        .order_by(EmpresaUsuarioDB.id.asc())
    )
    miembros = session.scalars(stmt).all()

    return [
        {
            "id": m.id,
            "usuarioId": m.usuario_id,
            "email": m.usuario.email,
            "nombre": m.usuario.nombre,
            "rol": m.rol,
            "creadaEn": _iso(m.creada_en),
        }
        for m in miembros
    ]


@router.post("/empresas/{id}/miembros", status_code=status.HTTP_201_CREATED, response_model=MiembroOut, summary="Añadir miembro a la empresa (solo admin)")
def anadir_miembro_empresa(
    id: int,
    datos: MiembroCrearIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    with _escritura:
        _exigir_rol_empresa(session, usuario.id, id, {"admin"})

        email_limpio = datos.email.strip().lower()
        invitado = session.scalar(select(UsuarioDB).where(UsuarioDB.email == email_limpio))
        # A2: misma respuesta para email inexistente/inactivo y para miembro ya
        # existente. Así un admin no puede usar este endpoint para averiguar si
        # una dirección está registrada en la plataforma.
        if invitado is None or not invitado.activo:
            raise HTTPException(status_code=409, detail="No se pudo añadir el miembro")

        existente = session.scalar(
            select(EmpresaUsuarioDB).where(
                EmpresaUsuarioDB.empresa_id == id,
                EmpresaUsuarioDB.usuario_id == invitado.id,
            )
        )
        if existente is not None:
            raise HTTPException(status_code=409, detail="No se pudo añadir el miembro")

        num_empresas_invitado = session.scalar(
            select(func.count(EmpresaUsuarioDB.id)).where(EmpresaUsuarioDB.usuario_id == invitado.id)
        ) or 0
        if num_empresas_invitado >= MAX_EMPRESAS_POR_USUARIO:
            raise HTTPException(
                status_code=400,
                detail=f"El usuario ha alcanzado el límite de {MAX_EMPRESAS_POR_USUARIO} empresas",
            )

        nuevo_miembro = EmpresaUsuarioDB(
            empresa_id=id,
            usuario_id=invitado.id,
            rol=datos.rol,
            creada_en=clock._ahora(),
        )
        session.add(nuevo_miembro)
        session.commit()
        session.refresh(nuevo_miembro)

    return {
        "id": nuevo_miembro.id,
        "usuarioId": nuevo_miembro.usuario_id,
        "email": invitado.email,
        "nombre": invitado.nombre,
        "rol": nuevo_miembro.rol,
        "creadaEn": _iso(nuevo_miembro.creada_en),
    }


@router.put("/empresas/{id}/miembros/{usuario_id}", response_model=MiembroOut, summary="Cambiar rol de un miembro (solo admin)")
def actualizar_rol_miembro(
    id: int,
    usuario_id: int,
    datos: MiembroActualizarIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    with _escritura:
        _exigir_rol_empresa(session, usuario.id, id, {"admin"})

        objetivo = session.scalar(
            select(EmpresaUsuarioDB)
            .where(
                EmpresaUsuarioDB.empresa_id == id,
                EmpresaUsuarioDB.usuario_id == usuario_id,
            )
            .options(selectinload(EmpresaUsuarioDB.usuario))
        )
        if objetivo is None:
            raise HTTPException(status_code=404, detail="Miembro no encontrado en esta empresa")

        if objetivo.rol == "admin" and datos.rol != "admin":
            num_admins = session.scalar(
                select(func.count(EmpresaUsuarioDB.id)).where(
                    EmpresaUsuarioDB.empresa_id == id,
                    EmpresaUsuarioDB.rol == "admin",
                )
            ) or 0
            if num_admins <= 1:
                raise HTTPException(
                    status_code=400,
                    detail="No se puede cambiar el rol al último administrador de la empresa",
                )

        objetivo.rol = datos.rol
        session.commit()
        session.refresh(objetivo)

    return {
        "id": objetivo.id,
        "usuarioId": objetivo.usuario_id,
        "email": objetivo.usuario.email,
        "nombre": objetivo.usuario.nombre,
        "rol": objetivo.rol,
        "creadaEn": _iso(objetivo.creada_en),
    }


@router.delete("/empresas/{id}/miembros/{usuario_id}", summary="Quitar miembro de la empresa")
def eliminar_miembro_empresa(
    id: int,
    usuario_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    with _escritura:
        membresia_actual = _exigir_rol_empresa(session, usuario.id, id, ROLES_EMPRESA)

        if membresia_actual.rol != "admin" and usuario.id != usuario_id:
            raise HTTPException(
                status_code=403,
                detail="Solo un administrador puede quitar a otros miembros",
            )

        objetivo = session.scalar(
            select(EmpresaUsuarioDB).where(
                EmpresaUsuarioDB.empresa_id == id,
                EmpresaUsuarioDB.usuario_id == usuario_id,
            )
        )
        if objetivo is None:
            raise HTTPException(status_code=404, detail="Miembro no encontrado en esta empresa")

        if objetivo.rol == "admin":
            num_admins = session.scalar(
                select(func.count(EmpresaUsuarioDB.id)).where(
                    EmpresaUsuarioDB.empresa_id == id,
                    EmpresaUsuarioDB.rol == "admin",
                )
            ) or 0
            if num_admins <= 1:
                raise HTTPException(
                    status_code=400,
                    detail="No se puede eliminar al último administrador de la empresa",
                )

        session.delete(objetivo)
        session.commit()

    return {"eliminado": True}


@router.get(
    "/empresas/{id}/actividad",
    response_model=List[RegistroActividadOut],
    summary="Listar historial de actividad de una empresa (solo admin)",
)
def listar_actividad_empresa(
    id: int,
    desde: Optional[str] = None,
    hasta: Optional[str] = None,
    limite: int = 100,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    _exigir_rol_empresa(session, usuario.id, id, {"admin"})

    stmt = (
        select(RegistroActividadDB)
        .where(RegistroActividadDB.empresa_id == id)
        .options(selectinload(RegistroActividadDB.usuario))
        .order_by(RegistroActividadDB.creado_en.desc(), RegistroActividadDB.id.desc())
        .limit(min(max(limite, 1), 500))
    )
    if desde:
        d = _validar_fecha_factura(desde)
        stmt = stmt.where(RegistroActividadDB.creado_en >= datetime.strptime(d, "%Y-%m-%d"))
    if hasta:
        h = _validar_fecha_factura(hasta)
        stmt = stmt.where(RegistroActividadDB.creado_en <= datetime.strptime(h + " 23:59:59", "%Y-%m-%d %H:%M:%S"))

    registros = session.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "usuarioId": r.usuario_id,
            "usuarioEmail": r.usuario.email if r.usuario else "",
            "usuarioNombre": r.usuario.nombre if r.usuario else None,
            "accion": r.accion,
            "detalle": r.detalle,
            "ip": r.ip,
            "creadoEn": _iso(r.creado_en),
        }
        for r in registros
    ]


@router.post(
    "/empresas/{id}/actividad/exportar",
    status_code=status.HTTP_201_CREATED,
    summary="Registrar evento de exportación en la auditoría",
)
def registrar_exportacion_actividad(
    id: int,
    datos: AuditoriaExportarIn,
    request: Request,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    with _escritura:
        _exigir_rol_empresa(session, usuario.id, id, ROLES_EMPRESA)
        client_ip = request.client.host if request.client else None
        reg = _registrar_actividad(
            session,
            usuario.id,
            f"exportar_{datos.tipo.strip().lower()}",
            datos.detalle or f"Exportación de {datos.tipo}",
            empresa_id=id,
            ip=client_ip,
        )
        session.commit()
        session.refresh(reg)

    return {"registrado": True, "id": reg.id}


@router.get(
    "/empresas/{id}/backup",
    summary="Descargar copia de seguridad completa de la empresa en JSON (solo admin)",
)
def exportar_backup_empresa(
    id: int,
    request: Request,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    no_demo: UsuarioDB = Depends(exigir_no_demo),
):
    """Genera un archivo de respaldo integral con toda la contabilidad de la empresa."""
    membresia = _exigir_rol_empresa(session, usuario.id, id, {"admin"})
    empresa = membresia.empresa
    ahora_dt = clock._ahora()

    # 1. Miembros de la empresa
    miembros = session.scalars(
        select(EmpresaUsuarioDB)
        .where(EmpresaUsuarioDB.empresa_id == id)
        .options(selectinload(EmpresaUsuarioDB.usuario))
        .order_by(EmpresaUsuarioDB.id.asc())
    ).all()
    miembros_out = [
        {
            "id": m.id,
            "usuarioId": m.usuario_id,
            "email": m.usuario.email,
            "nombre": m.usuario.nombre,
            "rol": m.rol,
            "creadaEn": _iso(m.creada_en),
        }
        for m in miembros
    ]

    # 2. Hojas de diario y asientos de esta empresa
    hojas_db = session.scalars(
        select(HojaDB)
        .where(HojaDB.empresa_id == id)
        .options(selectinload(HojaDB.asientos).selectinload(AsientoDB.lineas))
        .order_by(HojaDB.id.asc())
    ).all()
    hojas_out = [_serializar_hoja(h) for h in hojas_db]

    # 3. Terceros (clientes y proveedores)
    terceros_db = session.scalars(
        select(TerceroDB)
        .where(TerceroDB.empresa_id == id)
        .order_by(TerceroDB.subcuenta.asc())
    ).all()
    terceros_out = [_serializar_tercero(t) for t in terceros_db]

    # 4. Facturas
    facturas_db = session.scalars(
        select(FacturaDB)
        .where(FacturaDB.empresa_id == id)
        .options(selectinload(FacturaDB.tercero))
        .order_by(FacturaDB.fecha.asc(), FacturaDB.asiento_num.asc())
    ).all()
    anuladores_set = set()
    for h in hojas_db:
        anuladores_set.update(_asientos_anuladores_hoja(session, h.pk))
    facturas_out = [_serializar_factura(f, anulada=(f.asiento_num in anuladores_set)) for f in facturas_db]

    # Registrar en auditoría la descarga de la copia de seguridad
    client_ip = request.client.host if request.client else None
    with _escritura:
        _registrar_actividad(
            session,
            usuario.id,
            "backup_empresa",
            f"Descarga de copia de seguridad de '{empresa.nombre}'",
            empresa_id=id,
            ip=client_ip,
        )
        session.commit()

    fecha_nom = ahora_dt.strftime("%Y%m%d_%H%M%S")
    nombre_archivo = f"backup_empresa_{id}_{fecha_nom}.json"

    backup_payload = {
        "sistema": "Classic Apunte",
        "tipo": "copia_seguridad_empresa",
        "fechaGeneracion": _iso(ahora_dt),
        "generadoPor": {
            "usuarioId": usuario.id,
            "email": usuario.email,
            "nombre": usuario.nombre,
        },
        "empresa": {
            "id": empresa.id,
            "nombre": empresa.nombre,
            "esPremium": getattr(empresa, "es_premium", False),
            "creadaEn": _iso(empresa.creada_en),
        },
        "miembros": miembros_out,
        "hojasContables": hojas_out,
        "terceros": terceros_out,
        "facturas": facturas_out,
    }

    return JSONResponse(
        content=jsonable_encoder(backup_payload),
        headers={"Content-Disposition": f'attachment; filename="{nombre_archivo}"'},
    )
