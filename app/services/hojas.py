"""Servicio de dominio del diario: hojas, asientos y su sincronización (Fase R3)."""
import itertools
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.models import AsientoDB, HojaDB, LineaDB
from app.schemas import MAX_NOMBRE, Asiento, HojaDiario
from app.services.empresas import _filtro_empresa_id
from app.services.util import _iso


def _totales(asiento: Asiento):
    debe = sum((l.monto for l in asiento.lineasDebe), Decimal("0"))
    haber = sum((l.monto for l in asiento.lineasHaber), Decimal("0"))
    return debe, haber


def _descuadrados(asientos: List[Asiento]) -> List[int]:
    salida = []
    for a in asientos:
        debe, haber = _totales(a)
        if debe != haber:
            salida.append(a.id)
    return salida


def _firma_modelo(hoja: HojaDiario) -> tuple:
    return (
        hoja.nombre,
        tuple(
            (
                a.id,
                a.fecha,
                a.concepto,
                a.anulaA,
                tuple((l.cuenta, l.monto) for l in a.lineasDebe),
                tuple((l.cuenta, l.monto) for l in a.lineasHaber),
            )
            for a in hoja.asientos
        ),
    )


def _firma_orm(hoja: HojaDB) -> tuple:
    return (
        hoja.nombre,
        tuple(
            (
                a.num,
                a.fecha,
                a.concepto,
                a.anula_a,
                tuple((l.cuenta, l.monto) for l in a.lineas if l.lado == "D"),
                tuple((l.cuenta, l.monto) for l in a.lineas if l.lado == "H"),
            )
            for a in hoja.asientos
        ),
    )


def _asiento_db(hoja_pk: int, posicion: int, a: Asiento) -> AsientoDB:
    lineas = [
        LineaDB(lado="D", posicion=i, cuenta=l.cuenta, monto=l.monto)
        for i, l in enumerate(a.lineasDebe)
    ]
    lineas += [
        LineaDB(lado="H", posicion=i, cuenta=l.cuenta, monto=l.monto)
        for i, l in enumerate(a.lineasHaber)
    ]
    return AsientoDB(
        hoja_id=hoja_pk,
        num=a.id,
        posicion=posicion,
        fecha=a.fecha,
        concepto=a.concepto,
        anula_a=a.anulaA,
        lineas=lineas,
    )


def _cargar_hoja(
    session: Session,
    usuario_id: int,
    hoja_id: int,
    empresa_id: Optional[int] = None,
) -> Optional[HojaDB]:
    stmt = (
        select(HojaDB)
        .where(HojaDB.usuario_id == usuario_id, HojaDB.id == hoja_id)
        .options(selectinload(HojaDB.asientos).selectinload(AsientoDB.lineas))
    )
    if empresa_id is not None:
        stmt = stmt.where(_filtro_empresa_id(session, usuario_id, empresa_id, HojaDB.empresa_id))
    return session.scalar(stmt)


def _validar_anulaciones(asientos: List[Asiento]) -> None:
    asientos_por_id = {a.id: a for a in asientos}
    anulados = set()
    for a in asientos:
        if a.anulaA is not None:
            if a.anulaA == a.id:
                raise HTTPException(
                    status_code=400,
                    detail=f"El asiento {a.id} no puede anularse a sí mismo",
                )
            if a.anulaA not in asientos_por_id:
                raise HTTPException(
                    status_code=400,
                    detail=f"El asiento {a.id} anula al asiento {a.anulaA}, que no existe en la hoja",
                )
            objetivo = asientos_por_id[a.anulaA]
            if objetivo.anulaA is not None:
                raise HTTPException(
                    status_code=400,
                    detail=f"No se puede anular el asiento {a.anulaA} porque es un contra-asiento",
                )
            if a.anulaA in anulados:
                raise HTTPException(
                    status_code=400,
                    detail=f"El asiento {a.anulaA} ya ha sido anulado por otro asiento",
                )
            anulados.add(a.anulaA)


def _alta_hoja(
    session: Session,
    usuario_id: int,
    hoja_id: int,
    nombre: str,
    asientos: List[Asiento],
    ahora: datetime,
    ultimo_num_asiento: int = 0,
) -> HojaDB:
    max_asiento = max((a.id for a in asientos), default=0)
    ultimo = max(ultimo_num_asiento or 0, max_asiento)
    hoja_db = HojaDB(
        usuario_id=usuario_id,
        id=hoja_id,
        nombre=nombre,
        version=1,
        ultimo_num_asiento=ultimo,
        creada_en=ahora,
        actualizada_en=ahora,
    )
    session.add(hoja_db)
    session.flush()
    for posicion, a in enumerate(asientos):
        session.add(_asiento_db(hoja_db.pk, posicion, a))
    return hoja_db


def _reescribir_hoja(session: Session, hoja_db: HojaDB, nueva: HojaDiario, ahora: datetime) -> None:
    subconsulta = select(AsientoDB.pk).where(AsientoDB.hoja_id == hoja_db.pk)
    session.execute(delete(LineaDB).where(LineaDB.asiento_pk.in_(subconsulta)))
    session.execute(delete(AsientoDB).where(AsientoDB.hoja_id == hoja_db.pk))
    session.expire(hoja_db, ["asientos"])
    for posicion, a in enumerate(nueva.asientos):
        session.add(_asiento_db(hoja_db.pk, posicion, a))
    hoja_db.nombre = nueva.nombre
    hoja_db.version += 1
    hoja_db.actualizada_en = ahora
    max_asiento = max((a.id for a in nueva.asientos), default=0)
    recibido = nueva.ultimoNumAsiento or 0
    guardado = hoja_db.ultimo_num_asiento or 0
    hoja_db.ultimo_num_asiento = max(recibido, guardado, max_asiento)


def _siguiente_id_hoja(session: Session, usuario_id: int) -> int:
    return (
        session.scalar(
            select(func.max(HojaDB.id)).where(HojaDB.usuario_id == usuario_id)
        )
        or 0
    ) + 1


def _nombre_copia(session: Session, usuario_id: int, nombre: str) -> str:
    usados = set(
        session.scalars(
            select(HojaDB.nombre).where(HojaDB.usuario_id == usuario_id)
        )
    )
    for n in itertools.count(1):
        sufijo = " (copia local)" if n == 1 else f" (copia local {n})"
        candidato = nombre[: MAX_NOMBRE - len(sufijo)] + sufijo
        if candidato not in usados:
            return candidato


def _resumen(hoja: HojaDB) -> dict:
    return {
        "id": hoja.id,
        "nombre": hoja.nombre,
        "version": hoja.version,
        "actualizadaEn": _iso(hoja.actualizada_en),
    }


def _serializar_hoja(hoja: HojaDB) -> dict:
    def lineas(asiento: AsientoDB, lado: str):
        return [
            {"cuenta": l.cuenta, "monto": float(l.monto)} for l in asiento.lineas if l.lado == lado
        ]

    return {
        **_resumen(hoja),
        "ultimoNumAsiento": hoja.ultimo_num_asiento,
        "asientos": [
            {
                "id": a.num,
                "fecha": a.fecha,
                "concepto": a.concepto,
                "anulaA": a.anula_a,
                "lineasDebe": lineas(a, "D"),
                "lineasHaber": lineas(a, "H"),
            }
            for a in hoja.asientos
        ],
    }


MENSAJES = {
    "creada": "Hoja creada",
    "actualizada": "Hoja sincronizada",
    "sin_cambios": "Hoja sin cambios (ya estaba sincronizada)",
    "copia_local": "Conflicto de versiones: se conserva la hoja del servidor y tu copia se guardó aparte",
}
