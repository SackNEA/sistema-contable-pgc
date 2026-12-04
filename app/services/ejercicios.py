"""Servicio de dominio de ejercicios pedagógicos (Fase R3)."""
import json
from decimal import Decimal
from pathlib import Path
from typing import List

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db import _escritura
from app.models import EjercicioDB, SolucionLineaDB, SolucionVarianteDB
from app.schemas import EjercicioIn


def cargar_ejercicios(session: Session, ruta: str | Path) -> int:
    p = Path(ruta)
    if not p.is_file():
        raise FileNotFoundError(f"No se encontró el archivo de ejercicios en '{ruta}'")

    try:
        with open(p, "r", encoding="utf-8") as f:
            datos = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"Error de sintaxis en el archivo JSON '{ruta}': {e}") from e

    if not isinstance(datos, list):
        raise ValueError(f"El archivo '{ruta}' debe contener una lista de ejercicios")

    ejercicios_validados: List[EjercicioIn] = []
    for idx, item in enumerate(datos):
        ej_id = item.get("id") if isinstance(item, dict) else idx + 1
        try:
            ej = EjercicioIn.model_validate(item)
            ejercicios_validados.append(ej)
        except ValidationError as err:
            detalles = []
            for error in err.errors():
                loc = " -> ".join(str(x) for x in error["loc"])
                detalles.append(f"campo '{loc}': {error['msg']}")
            raise ValueError(
                f"Error en ejercicio id={ej_id}: {'; '.join(detalles)}"
            ) from err

    ids = [ej.id for ej in ejercicios_validados]
    ids_repetidos = sorted(list({str(i) for i in ids if ids.count(i) > 1}))
    if ids_repetidos:
        raise ValueError(
            f"Hay ejercicios con id repetido en el archivo: {', '.join(ids_repetidos)}"
        )

    with _escritura:
        for ej in ejercicios_validados:
            existente = session.get(EjercicioDB, ej.id)
            if existente is None:
                ej_db = EjercicioDB(
                    id=ej.id,
                    tema=ej.tema,
                    nivel=ej.nivel,
                    titulo=ej.titulo,
                    enunciado=ej.enunciado,
                    pista=ej.pista,
                    explicacion=ej.explicacion,
                    validado_por=ej.validado_por,
                )
                session.add(ej_db)
                session.flush()
            else:
                existente.tema = ej.tema
                existente.nivel = ej.nivel
                existente.titulo = ej.titulo
                existente.enunciado = ej.enunciado
                existente.pista = ej.pista
                existente.explicacion = ej.explicacion
                existente.validado_por = ej.validado_por
                ej_db = existente

                sub_var = select(SolucionVarianteDB.id).where(
                    SolucionVarianteDB.ejercicio_id == ej.id
                )
                session.execute(
                    delete(SolucionLineaDB).where(SolucionLineaDB.variante_id.in_(sub_var))
                )
                session.execute(
                    delete(SolucionVarianteDB).where(SolucionVarianteDB.ejercicio_id == ej.id)
                )
                session.expire(ej_db, ["soluciones"])
                session.flush()

            for sol in ej.soluciones:
                var_db = SolucionVarianteDB(
                    ejercicio_id=ej_db.id,
                    variante=sol.variante,
                )
                session.add(var_db)
                session.flush()

                for pos, l in enumerate(sol.debe):
                    session.add(
                        SolucionLineaDB(
                            variante_id=var_db.id,
                            lado="D",
                            posicion=pos,
                            cuenta=l.cuenta,
                            monto=l.monto,
                        )
                    )
                for pos, l in enumerate(sol.haber):
                    session.add(
                        SolucionLineaDB(
                            variante_id=var_db.id,
                            lado="H",
                            posicion=pos,
                            cuenta=l.cuenta,
                            monto=l.monto,
                        )
                    )

        session.commit()

    return len(ejercicios_validados)


def _evaluar_variante(
    alumno_debe: dict[str, Decimal],
    alumno_haber: dict[str, Decimal],
    esperado_debe: dict[str, Decimal],
    esperado_haber: dict[str, Decimal],
    descuadrado: bool,
) -> List[dict]:
    errores = []

    invertidos_h = set()
    for c in sorted(alumno_haber.keys()):
        if c in esperado_debe and c not in alumno_debe and c not in esperado_haber:
            invertidos_h.add(c)
            errores.append({
                "tipo": "lado_invertido",
                "cuenta": c,
                "lado": "H",
                "mensaje": f"La cuenta {c} está en el lado contrario",
            })

    invertidos_d = set()
    for c in sorted(alumno_debe.keys()):
        if c in esperado_haber and c not in alumno_haber and c not in esperado_debe:
            invertidos_d.add(c)
            errores.append({
                "tipo": "lado_invertido",
                "cuenta": c,
                "lado": "D",
                "mensaje": f"La cuenta {c} está en el lado contrario",
            })

    for c in sorted(set(alumno_debe.keys()) & set(esperado_debe.keys())):
        if alumno_debe[c] != esperado_debe[c]:
            errores.append({
                "tipo": "importe_distinto",
                "cuenta": c,
                "lado": "D",
                "mensaje": f"El importe de la cuenta {c} no es correcto",
            })

    for c in sorted(set(alumno_haber.keys()) & set(esperado_haber.keys())):
        if alumno_haber[c] != esperado_haber[c]:
            errores.append({
                "tipo": "importe_distinto",
                "cuenta": c,
                "lado": "H",
                "mensaje": f"El importe de la cuenta {c} no es correcto",
            })

    for c in sorted(esperado_debe.keys()):
        if c not in alumno_debe and c not in invertidos_h:
            errores.append({
                "tipo": "cuenta_falta",
                "lado": "D",
                "mensaje": "Falta una cuenta en el Debe",
            })

    for c in sorted(esperado_haber.keys()):
        if c not in alumno_haber and c not in invertidos_d:
            errores.append({
                "tipo": "cuenta_falta",
                "lado": "H",
                "mensaje": "Falta una cuenta en el Haber",
            })

    for c in sorted(alumno_debe.keys()):
        if c not in esperado_debe and c not in invertidos_d:
            errores.append({
                "tipo": "cuenta_sobrante",
                "cuenta": c,
                "lado": "D",
                "mensaje": f"La cuenta {c} no debería estar en el Debe",
            })

    for c in sorted(alumno_haber.keys()):
        if c not in esperado_haber and c not in invertidos_h:
            errores.append({
                "tipo": "cuenta_sobrante",
                "cuenta": c,
                "lado": "H",
                "mensaje": f"La cuenta {c} no debería estar en el Haber",
            })

    if descuadrado:
        errores.append({
            "tipo": "descuadrado",
            "mensaje": "El asiento está descuadrado: el Debe y el Haber no suman lo mismo",
        })

    return errores
