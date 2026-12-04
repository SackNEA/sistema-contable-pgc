"""Servicio de dominio de terceros y subcuentas (Fase R3)."""
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import TerceroDB
from app.services.util import _iso


def _generar_siguiente_subcuenta_tercero(session: Session, usuario_id: int, tipo: str) -> str:
    prefijo = "430" if tipo == "cliente" else "400"
    limite_max = 4309999 if tipo == "cliente" else 4009999

    stmt = select(func.max(TerceroDB.subcuenta)).where(
        TerceroDB.usuario_id == usuario_id,
        TerceroDB.tipo == tipo,
        TerceroDB.subcuenta.like(f"{prefijo}%"),
    )
    max_actual = session.scalar(stmt)
    if not max_actual:
        return f"{prefijo}0001"

    siguiente = int(max_actual) + 1
    if siguiente > limite_max:
        raise HTTPException(
            status_code=400,
            detail=f"Se ha alcanzado el límite de subcuentas para {tipo}s ({prefijo}9999)",
        )
    return str(siguiente)


def _serializar_tercero(t: TerceroDB) -> dict:
    return {
        "id": t.id,
        "tipo": t.tipo,
        "subcuenta": t.subcuenta,
        "nombre": t.nombre,
        "cifNif": t.cif_nif or "",
        "sector": t.sector,
        "activo": t.activo,
        "creadoEn": _iso(t.creado_en),
    }
