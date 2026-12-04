"""Servicios de dominio de empresas y multi-tenancy (Fase R3).

``_empresa_por_defecto_id`` usa ``clock._ahora()`` mediante lookup de módulo
para que el reloj de pruebas afecte también a este servicio.
"""
from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.db import _escritura
from app.models import EmpresaDB, EmpresaUsuarioDB


def _exigir_rol_empresa(
    session: Session,
    usuario_id: int,
    empresa_id: int,
    roles_permitidos: set[str] | list[str],
) -> EmpresaUsuarioDB:
    membresia = session.scalar(
        select(EmpresaUsuarioDB)
        .where(
            EmpresaUsuarioDB.empresa_id == empresa_id,
            EmpresaUsuarioDB.usuario_id == usuario_id,
        )
        .options(selectinload(EmpresaUsuarioDB.empresa))
    )
    if membresia is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa no encontrada",
        )
    if membresia.rol not in roles_permitidos:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos suficientes en esta empresa",
        )
    return membresia


def _empresa_por_defecto_existente(session: Session, usuario_id: int) -> int | None:
    """Devuelve la empresa por defecto sin crear ninguna (para lecturas)."""
    return session.scalar(
        select(EmpresaUsuarioDB.empresa_id)
        .where(
            EmpresaUsuarioDB.usuario_id == usuario_id,
            EmpresaUsuarioDB.rol == "admin",
        )
        .order_by(EmpresaUsuarioDB.id.asc())
    )


def _filtro_empresa_id(session: Session, usuario_id: int, empresa_id: int, columna):
    """Condición SQL de aislamiento multi-empresa para una columna ``empresa_id``.

    Los registros heredados con ``empresa_id`` NULL se consideran de la empresa
    por defecto del usuario, nunca de cualquier otra empresa.
    """
    condiciones = [columna == empresa_id]
    default_id = _empresa_por_defecto_existente(session, usuario_id)
    if default_id is not None:
        condiciones.append(and_(columna.is_(None), empresa_id == default_id))
    return or_(*condiciones)


def _empresa_por_defecto_id(session: Session, usuario_id: int) -> int:
    with _escritura:
        stmt = (
            select(EmpresaUsuarioDB.empresa_id)
            .where(
                EmpresaUsuarioDB.usuario_id == usuario_id,
                EmpresaUsuarioDB.rol == "admin",
            )
            .order_by(EmpresaUsuarioDB.id.asc())
        )
        eid = session.scalar(stmt)
        if eid is not None:
            return eid

        empresa_def = EmpresaDB(nombre="Mi empresa", creada_en=clock._ahora())
        session.add(empresa_def)
        session.flush()
        membresia_def = EmpresaUsuarioDB(
            empresa_id=empresa_def.id,
            usuario_id=usuario_id,
            rol="admin",
            creada_en=clock._ahora(),
        )
        session.add(membresia_def)
        session.commit()
        return empresa_def.id
