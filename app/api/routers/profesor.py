"""Rutas del módulo Profesor y Alumnos (Fase R4)."""
from app.models import (
    EjercicioDB,
    GrupoClaseDB,
    InscripcionGrupoDB,
    IntentoEjercicioDB,
    SolucionLineaDB,
    SolucionVarianteDB,
    TareaGrupoDB,
    UsuarioDB,
)
from app.schemas import (
    EjercicioCrearProfesorIn,
    GrupoClaseCrearIn,
    GrupoClaseOut,
    GrupoDetalleOut,
    GrupoUnirseIn,
    ProgresoAlumnoOut,
)
from app.services import _iso, _validar_fecha_factura
from app.api.deps import exigir_no_demo, get_usuario_actual
from app.db import _escritura, get_session
from app.core import clock
from datetime import datetime
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from fastapi import Response
from fastapi import status
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload
from typing import List
from typing import Optional
import secrets

# El Modo Demo es de uso individual: sus cuentas no pueden gestionar grupos
# de clase ni otras funciones de profesor.
router = APIRouter(dependencies=[Depends(exigir_no_demo)])


def _generar_codigo_grupo(session: Session) -> str:
    for _ in range(25):
        letras = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(3))
        nums = "".join(secrets.choice("23456789") for _ in range(4))
        cand = f"{letras}-{nums}"
        if session.scalar(select(GrupoClaseDB).where(GrupoClaseDB.codigo_acceso == cand)) is None:
            return cand
    return secrets.token_hex(4).upper()


@router.post("/profesor/grupos", status_code=status.HTTP_201_CREATED, response_model=GrupoClaseOut, summary="Crear un nuevo grupo de clase")
def profesor_crear_grupo(
    datos: GrupoClaseCrearIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        codigo = _generar_codigo_grupo(session)
        grupo = GrupoClaseDB(
            profesor_id=usuario.id,
            nombre=datos.nombre,
            codigo_acceso=codigo,
            creado_en=clock._ahora(),
        )
        session.add(grupo)
        session.commit()
        session.refresh(grupo)

    return {
        "id": grupo.id,
        "nombre": grupo.nombre,
        "codigoAcceso": grupo.codigo_acceso,
        "creadoEn": _iso(grupo.creado_en),
        "numAlumnos": 0,
    }


@router.get("/profesor/grupos", response_model=List[GrupoClaseOut], summary="Listar grupos creados por el profesor")
def profesor_listar_mis_grupos(
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    grupos = session.scalars(
        select(GrupoClaseDB)
        .where(GrupoClaseDB.profesor_id == usuario.id)
        .options(selectinload(GrupoClaseDB.inscripciones))
        .order_by(GrupoClaseDB.id.desc())
    ).all()

    return [
        {
            "id": g.id,
            "nombre": g.nombre,
            "codigoAcceso": g.codigo_acceso,
            "creadoEn": _iso(g.creado_en),
            "numAlumnos": len(g.inscripciones),
        }
        for g in grupos
    ]


@router.get("/profesor/grupos/{grupo_id}", response_model=GrupoDetalleOut, summary="Obtener detalle de un grupo y sus alumnos")
def profesor_obtener_grupo(
    grupo_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    grupo = session.scalar(
        select(GrupoClaseDB)
        .where(GrupoClaseDB.id == grupo_id, GrupoClaseDB.profesor_id == usuario.id)
        .options(
            selectinload(GrupoClaseDB.inscripciones).selectinload(InscripcionGrupoDB.alumno)
        )
    )
    if grupo is None:
        raise HTTPException(status_code=404, detail="Grupo no encontrado")

    alumnos_out = []
    for ins in grupo.inscripciones:
        stats = session.execute(
            select(
                func.count(IntentoEjercicioDB.id).label("total"),
                func.sum(
                    func.case((IntentoEjercicioDB.correcto.is_(True), 1), else_=0)
                ).label("aciertos"),
            ).where(IntentoEjercicioDB.alumno_id == ins.alumno_id)
        ).first()

        alumnos_out.append({
            "id": ins.id,
            "alumnoId": ins.alumno_id,
            "email": ins.alumno.email,
            "nombre": ins.alumno.nombre,
            "inscritoEn": _iso(ins.creada_en),
            "intentosTotal": stats.total or 0,
            "aciertosTotal": stats.aciertos or 0,
        })

    return {
        "id": grupo.id,
        "nombre": grupo.nombre,
        "codigoAcceso": grupo.codigo_acceso,
        "creadoEn": _iso(grupo.creado_en),
        "alumnos": alumnos_out,
    }


@router.delete("/profesor/grupos/{grupo_id}", summary="Eliminar grupo de clase")
def profesor_eliminar_grupo(
    grupo_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        grupo = session.scalar(
            select(GrupoClaseDB).where(GrupoClaseDB.id == grupo_id, GrupoClaseDB.profesor_id == usuario.id)
        )
        if grupo is None:
            raise HTTPException(status_code=404, detail="Grupo no encontrado")
        session.delete(grupo)
        session.commit()
    return {"eliminado": True}


@router.post("/alumnos/unirse-grupo", summary="Unirse a un grupo con código de acceso")
def alumno_unirse_grupo(
    datos: GrupoUnirseIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        grupo = session.scalar(
            select(GrupoClaseDB).where(GrupoClaseDB.codigo_acceso == datos.codigoAcceso)
        )
        if grupo is None:
            raise HTTPException(status_code=404, detail="Código de acceso no válido o grupo inexistente")

        if grupo.profesor_id == usuario.id:
            raise HTTPException(status_code=400, detail="El creador del grupo no puede unirse como alumno")

        existente = session.scalar(
            select(InscripcionGrupoDB).where(
                InscripcionGrupoDB.grupo_id == grupo.id,
                InscripcionGrupoDB.alumno_id == usuario.id,
            )
        )
        if existente is not None:
            raise HTTPException(status_code=409, detail="Ya estás inscrito en este grupo")

        ins = InscripcionGrupoDB(
            grupo_id=grupo.id,
            alumno_id=usuario.id,
            creada_en=clock._ahora(),
        )
        session.add(ins)
        session.commit()

    return {
        "mensaje": f"Te has unido con éxito al grupo '{grupo.nombre}'",
        "grupoId": grupo.id,
        "nombre": grupo.nombre,
    }


@router.get("/alumnos/mis-grupos", summary="Listar grupos en los que participa el alumno")
def alumno_listar_mis_grupos(
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    inscripciones = session.scalars(
        select(InscripcionGrupoDB)
        .where(InscripcionGrupoDB.alumno_id == usuario.id)
        .options(selectinload(InscripcionGrupoDB.grupo).selectinload(GrupoClaseDB.profesor))
        .order_by(InscripcionGrupoDB.id.desc())
    ).all()

    return [
        {
            "id": ins.grupo.id,
            "nombre": ins.grupo.nombre,
            "codigoAcceso": ins.grupo.codigo_acceso,
            "profesor": ins.grupo.profesor.nombre or ins.grupo.profesor.email,
            "inscritoEn": _iso(ins.creada_en),
        }
        for ins in inscripciones
    ]


@router.get("/profesor/grupos/{grupo_id}/progreso", response_model=List[ProgresoAlumnoOut], summary="Matriz de progreso de los alumnos de un grupo")
def profesor_progreso_grupo(
    grupo_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    grupo = session.scalar(
        select(GrupoClaseDB)
        .where(GrupoClaseDB.id == grupo_id, GrupoClaseDB.profesor_id == usuario.id)
        .options(selectinload(GrupoClaseDB.inscripciones).selectinload(InscripcionGrupoDB.alumno))
    )
    if grupo is None:
        raise HTTPException(status_code=404, detail="Grupo no encontrado")

    resultado = []
    for ins in grupo.inscripciones:
        intentos = session.scalars(
            select(IntentoEjercicioDB)
            .where(IntentoEjercicioDB.alumno_id == ins.alumno_id)
            .options(selectinload(IntentoEjercicioDB.ejercicio))
            .order_by(IntentoEjercicioDB.creado_en.desc())
            .limit(100)
        ).all()

        tot = len(intentos)
        aciertos = sum(1 for i in intentos if i.correcto)
        porcentaje = round((aciertos / tot) * 100, 1) if tot > 0 else 0.0

        resultado.append({
            "alumnoId": ins.alumno_id,
            "nombre": ins.alumno.nombre,
            "email": ins.alumno.email,
            "intentos": [
                {
                    "ejercicioId": i.ejercicio_id,
                    "titulo": i.ejercicio.titulo if i.ejercicio else f"Ejercicio #{i.ejercicio_id}",
                    "correcto": i.correcto,
                    "erroresCount": i.errores_count,
                    "fecha": _iso(i.creado_en),
                }
                for i in intentos
            ],
            "porcentajeAcierto": porcentaje,
        })

    return resultado


@router.get("/profesor/grupos/{grupo_id}/exportar-notas", summary="Exportar calificaciones de la clase a CSV (compatible con Excel)")
def profesor_exportar_notas_grupo(
    grupo_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Genera un archivo CSV con las notas de los alumnos, porcentaje y calificación sobre 10."""
    grupo = session.scalar(
        select(GrupoClaseDB)
        .where(GrupoClaseDB.id == grupo_id)
        .options(
            selectinload(GrupoClaseDB.inscripciones).selectinload(InscripcionGrupoDB.alumno)
        )
    )
    if grupo is None or (grupo.profesor_id != usuario.id and usuario.rol != "admin"):
        raise HTTPException(status_code=404, detail="Grupo no encontrado")

    # Delimitador ';' y BOM UTF-8 (\ufeff) para que Excel en España/Europa lo abra perfecto con tildes
    lineas = [
        "\ufeffNombre del Alumno;Email;Fecha Inscripción;Ejercicios Intentados;Aciertos;Tasa de Acierto (%);Nota (0-10);Calificación"
    ]

    for ins in grupo.inscripciones:
        alumno = ins.alumno
        if not alumno:
            continue

        intentos = session.scalars(
            select(IntentoEjercicioDB).where(IntentoEjercicioDB.alumno_id == ins.alumno_id)
        ).all()

        tot = len(intentos)
        aciertos = sum(1 for i in intentos if i.correcto)
        pct = round((aciertos / tot) * 100, 1) if tot > 0 else 0.0
        nota = round((aciertos / tot) * 10, 2) if tot > 0 else 0.0

        if tot == 0:
            calificacion = "Sin intentos"
        elif nota >= 9.0:
            calificacion = "Sobresaliente"
        elif nota >= 7.0:
            calificacion = "Notable"
        elif nota >= 5.0:
            calificacion = "Aprobado"
        else:
            calificacion = "Suspenso"

        nombre_limpio = (alumno.nombre or "Sin nombre").replace(";", ",")
        email_limpio = alumno.email.replace(";", ",")
        fecha_ins = ins.creada_en.strftime("%Y-%m-%d")

        lineas.append(
            f"{nombre_limpio};{email_limpio};{fecha_ins};{tot};{aciertos};{pct}%;{nota};{calificacion}"
        )

    csv_data = "\r\n".join(lineas)
    nombre_seguro = grupo.nombre.replace(" ", "_")[:30]
    nombre_fichero = f"calificaciones_{nombre_seguro}_{clock._ahora().strftime('%Y%m%d')}.csv"

    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nombre_fichero}"'},
    )


@router.post("/profesor/ejercicios", status_code=status.HTTP_201_CREATED, summary="Crear un ejercicio práctico personalizado")
def profesor_crear_ejercicio(
    datos: EjercicioCrearProfesorIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        max_id = session.scalar(select(func.max(EjercicioDB.id))) or 1000
        nuevo_id = max_id + 1

        ej_db = EjercicioDB(
                id=nuevo_id,
                tema=datos.tema,
                nivel=datos.nivel,
                titulo=datos.titulo,
                enunciado=datos.enunciado,
                pista=datos.pista or "",
                explicacion=datos.explicacion,
                validado_por=f"Docente: {usuario.nombre or usuario.email}",
                profesor_id=usuario.id,
                es_borrador=datos.es_borrador,
            )
        session.add(ej_db)
        session.flush()

        for sol in datos.soluciones:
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
        session.refresh(ej_db)

    return {
        "id": ej_db.id,
        "tema": ej_db.tema,
        "nivel": ej_db.nivel,
        "titulo": ej_db.titulo,
        "enunciado": ej_db.enunciado,
        "pista": ej_db.pista,
        "validado_por": ej_db.validado_por,
    }


@router.post("/profesor/grupos/{grupo_id}/ejercicios/{ejercicio_id}", summary="Asignar ejercicio a un grupo con fecha límite opcional")
def profesor_asignar_ejercicio_grupo(
    grupo_id: int,
    ejercicio_id: int,
    fecha_limite: Optional[str] = Query(None, description="Fecha límite en formato YYYY-MM-DD o ISO"),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    grupo = session.get(GrupoClaseDB, grupo_id)
    if not grupo or (grupo.profesor_id != usuario.id and usuario.rol != "admin"):
        raise HTTPException(status_code=404, detail="Grupo no encontrado")

    ej = session.get(EjercicioDB, ejercicio_id)
    if not ej:
        raise HTTPException(status_code=404, detail="Ejercicio no encontrado")

    limite_dt = None
    if fecha_limite:
        try:
            limite_dt = datetime.fromisoformat(fecha_limite.replace("Z", "+00:00")).replace(tzinfo=None)
        except Exception:
            limite_dt = datetime.strptime(_validar_fecha_factura(fecha_limite[:10]) + " 23:59:59", "%Y-%m-%d %H:%M:%S")

    existente = session.scalar(
        select(TareaGrupoDB).where(
            TareaGrupoDB.grupo_id == grupo_id,
            TareaGrupoDB.ejercicio_id == ejercicio_id,
        )
    )
    if existente:
        existente.fecha_limite = limite_dt
    else:
        tarea = TareaGrupoDB(
            grupo_id=grupo_id,
            ejercicio_id=ejercicio_id,
            fecha_limite=limite_dt,
            creada_en=clock._ahora(),
        )
        session.add(tarea)

    session.commit()
    return {"asignado": True, "fechaLimite": _iso(limite_dt) if limite_dt else None}


@router.delete("/profesor/grupos/{grupo_id}/ejercicios/{ejercicio_id}", summary="Desasignar ejercicio de un grupo")
def profesor_desasignar_ejercicio_grupo(
    grupo_id: int,
    ejercicio_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    grupo = session.get(GrupoClaseDB, grupo_id)
    if not grupo or (grupo.profesor_id != usuario.id and usuario.rol != "admin"):
        raise HTTPException(status_code=404, detail="Grupo no encontrado")

    tarea = session.scalar(
        select(TareaGrupoDB).where(
            TareaGrupoDB.grupo_id == grupo_id,
            TareaGrupoDB.ejercicio_id == ejercicio_id,
        )
    )
    if tarea:
        session.delete(tarea)
        session.commit()

    return {"desasignado": True}


@router.post("/alumnos/grupos/{grupo_id}/salir", summary="Salir de un grupo de clase")
def alumno_salir_grupo(
    grupo_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    inscripcion = session.scalar(
        select(InscripcionGrupoDB).where(
            InscripcionGrupoDB.grupo_id == grupo_id,
            InscripcionGrupoDB.alumno_id == usuario.id,
        )
    )
    if not inscripcion:
        raise HTTPException(status_code=404, detail="No perteneces a este grupo")

    session.delete(inscripcion)
    session.commit()
    return {"salido": True}


@router.get("/alumnos/grupos/{grupo_id}/ejercicios", summary="Listar ejercicios asignados a un grupo con progreso")
def alumno_listar_ejercicios_grupo(
    grupo_id: int,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    grupo = session.get(GrupoClaseDB, grupo_id)
    if not grupo:
        raise HTTPException(status_code=404, detail="Grupo no encontrado")

    inscripcion = session.scalar(
        select(InscripcionGrupoDB).where(
            InscripcionGrupoDB.grupo_id == grupo_id,
            InscripcionGrupoDB.alumno_id == usuario.id,
        )
    )
    if not inscripcion and grupo.profesor_id != usuario.id and usuario.rol != "admin":
        raise HTTPException(status_code=403, detail="No tienes acceso a los ejercicios de este grupo")

    tareas = session.scalars(
        select(TareaGrupoDB)
        .where(TareaGrupoDB.grupo_id == grupo_id)
        .options(selectinload(TareaGrupoDB.ejercicio))
        .order_by(TareaGrupoDB.id.asc())
    ).all()

    resultado = []
    for t in tareas:
        ej = t.ejercicio
        if not ej:
            continue
        superado = session.scalar(
            select(IntentoEjercicioDB).where(
                IntentoEjercicioDB.alumno_id == usuario.id,
                IntentoEjercicioDB.ejercicio_id == ej.id,
                IntentoEjercicioDB.correcto.is_(True),
            )
        ) is not None

        ahora_dt = clock._ahora()
        fuera_plazo = bool(t.fecha_limite and ahora_dt > t.fecha_limite and not superado)

        resultado.append({
            "id": ej.id,
            "tema": ej.tema,
            "nivel": ej.nivel,
            "titulo": t.titulo_personalizado or ej.titulo,
            "enunciado": ej.enunciado,
            "pista": ej.pista,
            "superado": superado,
            "fechaAsignado": _iso(t.creada_en),
            "fechaLimite": _iso(t.fecha_limite) if t.fecha_limite else None,
            "fueraDePlazo": fuera_plazo,
        })

    return resultado
