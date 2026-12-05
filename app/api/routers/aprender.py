"""Rutas del módulo Aprender: ejercicios y corrección (Fase R4)."""
from app.models import (
    EjercicioDB,
    GrupoClaseDB,
    InscripcionGrupoDB,
    IntentoEjercicioDB,
    SolucionVarianteDB,
    TareaGrupoDB,
    UsuarioDB,
)
from app.schemas import AsientoCorreccionIn, GuiaAsientoOut
from app.services import _evaluar_variante, _iso, obtener_guias
from app.api.deps import get_usuario_opcional
from app.db import get_session
from app.core import clock
from decimal import Decimal
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload
from typing import List, Optional
import itertools

router = APIRouter()


def _puede_ver_ejercicio(
    ejercicio: EjercicioDB, usuario: Optional[UsuarioDB], session: Session
) -> bool:
    """Reglas de visibilidad para ejercicios del PGC."""
    # 1. Ejercicios oficiales del sistema (sin profesor_id) son públicos si no son borradores
    if ejercicio.profesor_id is None:
        return not ejercicio.es_borrador

    # 2. Si no hay usuario autenticado, no puede ver ejercicios creados por profesores
    if usuario is None:
        return False

    # 3. Administradores o el propio profesor autor siempre pueden verlos (incluso borradores)
    if usuario.rol == "admin" or usuario.id == ejercicio.profesor_id:
        return True

    # 4. Los borradores jamás los ve un alumno
    if ejercicio.es_borrador:
        return False

    # 5. El alumno lo ve si el ejercicio está asignado explícitamente a su grupo
    stmt_asignado = (
        select(TareaGrupoDB)
        .join(InscripcionGrupoDB, InscripcionGrupoDB.grupo_id == TareaGrupoDB.grupo_id)
        .where(
            InscripcionGrupoDB.alumno_id == usuario.id,
            TareaGrupoDB.ejercicio_id == ejercicio.id,
        )
    )
    if session.scalar(stmt_asignado) is not None:
        return True

    # 6. O si el alumno está inscrito en una clase del profesor autor del ejercicio
    stmt_grupo_profesor = (
        select(InscripcionGrupoDB)
        .join(GrupoClaseDB, GrupoClaseDB.id == InscripcionGrupoDB.grupo_id)
        .where(
            InscripcionGrupoDB.alumno_id == usuario.id,
            GrupoClaseDB.profesor_id == ejercicio.profesor_id,
        )
    )
    return session.scalar(stmt_grupo_profesor) is not None


@router.get(
    "/aprender/guias",
    response_model=List[GuiaAsientoOut],
    summary="Listar las guías prácticas de cómo hacer cada asiento (PGC)",
)
def listar_guias():
    """Guías de lectura: explican el Debe | Haber de cada operación con un ejemplo.

    Ruta de sólo lectura alimentada por ``data/guias_asientos.json``. El JSON se
    carga y se valida contra los schemas de ``app.schemas.guias`` en cada
    petición (con caché invalidada por ``mtime``), de modo que una guía
    corrupta falla con un error explícito en vez de servir datos a medias.
    """
    return obtener_guias()


@router.get("/ejercicios", summary="Listar ejercicios disponibles (sin soluciones ni explicación)")
def listar_ejercicios(
    tema: Optional[str] = None,
    nivel: Optional[int] = None,
    session: Session = Depends(get_session),
    usuario: Optional[UsuarioDB] = Depends(get_usuario_opcional),
):
    stmt = select(EjercicioDB).order_by(EjercicioDB.id)
    if tema is not None:
        stmt = stmt.where(EjercicioDB.tema == tema)
    if nivel is not None:
        stmt = stmt.where(EjercicioDB.nivel == nivel)

    todos = session.scalars(stmt).all()
    ejercicios = [ej for ej in todos if _puede_ver_ejercicio(ej, usuario, session)]

    return [
        {
            "id": ej.id,
            "tema": ej.tema,
            "nivel": ej.nivel,
            "titulo": ej.titulo,
        }
        for ej in ejercicios
    ]


@router.get("/ejercicios/{ejercicio_id}", summary="Obtener detalle de un ejercicio (sin soluciones ni explicación)")
def obtener_ejercicio(
    ejercicio_id: int,
    session: Session = Depends(get_session),
    usuario: Optional[UsuarioDB] = Depends(get_usuario_opcional),
):
    ej = session.get(EjercicioDB, ejercicio_id)
    if ej is None or not _puede_ver_ejercicio(ej, usuario, session):
        raise HTTPException(status_code=404, detail="Ejercicio no encontrado")
    return {
        "id": ej.id,
        "tema": ej.tema,
        "nivel": ej.nivel,
        "titulo": ej.titulo,
        "enunciado": ej.enunciado,
        "pista": ej.pista,
    }


@router.post("/ejercicios/{ejercicio_id}/corregir", summary="Corregir el asiento propuesto por el alumno")
def corregir_ejercicio(
    ejercicio_id: int,
    asiento_alumno: AsientoCorreccionIn,
    usuario: Optional[UsuarioDB] = Depends(get_usuario_opcional),
    session: Session = Depends(get_session),
):
    ejercicio = session.scalar(
        select(EjercicioDB)
        .where(EjercicioDB.id == ejercicio_id)
        .options(selectinload(EjercicioDB.soluciones).selectinload(SolucionVarianteDB.lineas))
    )
    if ejercicio is None or not _puede_ver_ejercicio(ejercicio, usuario, session):
        raise HTTPException(status_code=404, detail="Ejercicio no encontrado")

    # Si es un ejercicio de profesor asignado con fecha límite vencida, denegar entrega
    if usuario and usuario.rol != "admin" and ejercicio.profesor_id is not None:
        tarea_vencida = session.scalar(
            select(TareaGrupoDB)
            .join(InscripcionGrupoDB, InscripcionGrupoDB.grupo_id == TareaGrupoDB.grupo_id)
            .where(
                InscripcionGrupoDB.alumno_id == usuario.id,
                TareaGrupoDB.ejercicio_id == ejercicio_id,
                TareaGrupoDB.fecha_limite.isnot(None),
                TareaGrupoDB.fecha_limite < clock._ahora(),
            )
        )
        if tarea_vencida:
            ya_aprobado = session.scalar(
                select(IntentoEjercicioDB).where(
                    IntentoEjercicioDB.alumno_id == usuario.id,
                    IntentoEjercicioDB.ejercicio_id == ejercicio_id,
                    IntentoEjercicioDB.correcto.is_(True),
                )
            )
            if not ya_aprobado:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"El plazo de entrega para esta tarea finalizó el {_iso(tarea_vencida.fecha_limite)}",
                )

    for l in itertools.chain(asiento_alumno.lineasDebe, asiento_alumno.lineasHaber):
        if l.cuenta == "" and l.monto > Decimal("0.00"):
            raise HTTPException(
                status_code=422,
                detail="Hay una línea con importe y sin cuenta",
            )

    debe_alumno = [l for l in asiento_alumno.lineasDebe if not (l.cuenta == "" and l.monto == Decimal("0.00"))]
    haber_alumno = [l for l in asiento_alumno.lineasHaber if not (l.cuenta == "" and l.monto == Decimal("0.00"))]

    alumno_debe: dict[str, Decimal] = {}
    for l in debe_alumno:
        alumno_debe[l.cuenta] = alumno_debe.get(l.cuenta, Decimal("0.00")) + l.monto

    alumno_haber: dict[str, Decimal] = {}
    for l in haber_alumno:
        alumno_haber[l.cuenta] = alumno_haber.get(l.cuenta, Decimal("0.00")) + l.monto

    total_debe = sum(alumno_debe.values(), Decimal("0.00"))
    total_haber = sum(alumno_haber.values(), Decimal("0.00"))
    descuadrado = (total_debe != total_haber)

    variantes_data = []
    for var in ejercicio.soluciones:
        esp_d: dict[str, Decimal] = {}
        esp_h: dict[str, Decimal] = {}
        for l in var.lineas:
            if l.lado == "D":
                esp_d[l.cuenta] = esp_d.get(l.cuenta, Decimal("0.00")) + l.monto
            elif l.lado == "H":
                esp_h[l.cuenta] = esp_h.get(l.cuenta, Decimal("0.00")) + l.monto
        variantes_data.append({
            "variante": var.variante,
            "debe": esp_d,
            "haber": esp_h,
        })

    mejor_evaluacion = None
    for var in variantes_data:
        errores = _evaluar_variante(alumno_debe, alumno_haber, var["debe"], var["haber"], descuadrado)

        coincidencias = 0
        for c, m in alumno_debe.items():
            if c in var["debe"] and var["debe"][c] == m:
                coincidencias += 1
        for c, m in alumno_haber.items():
            if c in var["haber"] and var["haber"][c] == m:
                coincidencias += 1

        candidato = {
            "correcto": len(errores) == 0,
            "variante": var["variante"],
            "descuadrado": descuadrado,
            "totalDebe": float(total_debe),
            "totalHaber": float(total_haber),
            "errores": errores,
            "explicacion": ejercicio.explicacion if len(errores) == 0 else None,
            "_puntuacion": (len(errores), -coincidencias),
        }

        if candidato["correcto"]:
            mejor_evaluacion = candidato
            break

        if mejor_evaluacion is None or candidato["_puntuacion"] < mejor_evaluacion["_puntuacion"]:
            mejor_evaluacion = candidato

    if mejor_evaluacion is None:
        return {
            "correcto": False,
            "variante": None,
            "descuadrado": descuadrado,
            "totalDebe": float(total_debe),
            "totalHaber": float(total_haber),
            "errores": [{"tipo": "descuadrado", "mensaje": "Asiento descuadrado"}] if descuadrado else [],
            "explicacion": None,
        }

    mejor_evaluacion.pop("_puntuacion", None)

    # PROFESOR-REGISTRO-INTENTO-INICIO
    if usuario:
        try:
            intento = IntentoEjercicioDB(
                alumno_id=usuario.id,
                ejercicio_id=ejercicio_id,
                correcto=bool(mejor_evaluacion.get("correcto")),
                errores_count=len(mejor_evaluacion.get("errores", [])),
                creado_en=clock._ahora(),
            )
            session.add(intento)
            session.commit()
        except Exception:  # nosec B110
            # El registro del intento es best-effort: si falla, no debe
            # impedir que el alumno vea la corrección.
            pass
    # PROFESOR-REGISTRO-INTENTO-FIN

    return mejor_evaluacion
