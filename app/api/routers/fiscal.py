"""Rutas fiscales: modelos 111/115, libro IVA y resumen de IVA (Fase R4)."""
from app.models import FacturaDB, UsuarioDB
from app.schemas import CENTIMO, LibroIvaRespuestaOut, ModelosFiscalesTrimestralesOut, ResumenIvaRespuestaOut
from app.services import _asientos_anuladores_hoja, _cargar_hoja, _validar_fecha_factura
from app.api.deps import empresa_id_para_lectura, get_usuario_actual
from app.db import get_session
from decimal import Decimal
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload
from typing import Optional
import re

router = APIRouter()


@router.get("/hoja/{hoja_id}/fiscal/modelos-trimestrales", response_model=ModelosFiscalesTrimestralesOut, summary="Generar borrador de casillas para los Modelos 111 y 115 de Hacienda")
def obtener_modelos_fiscales_trimestrales(
    hoja_id: int,
    trimestre: int = Query(..., ge=1, le=4, description="Trimestre fiscal (1, 2, 3 o 4)"),
    anio: int = Query(2026, ge=2000, le=2100, description="Año fiscal YYYY"),
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Calcula las casillas oficiales de la AEAT para el Modelo 111 (nóminas y profesionales) y Modelo 115 (alquileres)."""
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    rangos = {
        1: (f"{anio}-01-01", f"{anio}-03-31"),
        2: (f"{anio}-04-01", f"{anio}-06-30"),
        3: (f"{anio}-07-01", f"{anio}-09-30"),
        4: (f"{anio}-10-01", f"{anio}-12-31"),
    }
    f_desde, f_hasta = rangos[trimestre]
    anuladores = _asientos_anuladores_hoja(session, hoja.pk)

    # Variables Modelo 111 - Trabajo (Nóminas)
    trabajo_perceptores = set()
    trabajo_percepciones = Decimal("0.00")
    trabajo_retenciones = Decimal("0.00")

    # Variables Modelo 111 - Profesionales (623)
    prof_perceptores = set()
    prof_percepciones = Decimal("0.00")
    prof_retenciones = Decimal("0.00")

    # Variables Modelo 115 - Alquileres (621)
    alq_perceptores = set()
    alq_bases = Decimal("0.00")
    alq_retenciones = Decimal("0.00")

    for a in hoja.asientos:
        if a.num in anuladores or not (f_desde <= a.fecha <= f_hasta):
            continue

        # Detectar líneas de retención de IRPF (Haber cuenta 4751)
        lineas_4751 = [l for l in a.lineas if l.cuenta.startswith("4751") and l.lado == "H"]
        if not lineas_4751:
            continue

        retencion_asiento = sum((l.monto for l in lineas_4751), Decimal("0.00"))

        # Caso A: Nómina (cuenta 640 en Debe) -> Modelo 111 Rendimientos del Trabajo
        lineas_640 = [l for l in a.lineas if l.cuenta.startswith("640") and l.lado == "D"]
        if lineas_640:
            bruto_nomina = sum((l.monto for l in lineas_640), Decimal("0.00"))
            trabajo_percepciones += bruto_nomina
            trabajo_retenciones += retencion_asiento
            trabajo_perceptores.add(a.num)
            continue

        # Caso B: Alquileres de local (cuenta 621 en Debe) -> Modelo 115 Arrendamientos
        lineas_621 = [l for l in a.lineas if l.cuenta.startswith("621") and l.lado == "D"]
        if lineas_621:
            base_alquiler = sum((l.monto for l in lineas_621), Decimal("0.00"))
            alq_bases += base_alquiler
            alq_retenciones += retencion_asiento
            alq_perceptores.add(a.num)
            continue

        # Caso C: Profesionales independientes (cuenta 623 en Debe) -> Modelo 111 Actividades Económicas
        lineas_623 = [l for l in a.lineas if l.cuenta.startswith("623") and l.lado == "D"]
        if lineas_623:
            base_prof = sum((l.monto for l in lineas_623), Decimal("0.00"))
            prof_percepciones += base_prof
            prof_retenciones += retencion_asiento
            prof_perceptores.add(a.num)
            continue

        # Caso D: Si no es 640 ni 621, computarlo en profesionales por prudencia fiscal
        gasto_general = sum((l.monto for l in a.lineas if l.cuenta.startswith("6") and l.lado == "D"), Decimal("0.00"))
        if gasto_general > Decimal("0.00"):
            prof_percepciones += gasto_general
            prof_retenciones += retencion_asiento
            prof_perceptores.add(a.num)

    total_111 = float(trabajo_retenciones + prof_retenciones)
    total_115 = float(alq_retenciones)

    return {
        "modelo111": {
            "trimestre": trimestre,
            "anio": anio,
            "desde": f_desde,
            "hasta": f_hasta,
            "rendimientosTrabajo": {
                "numPerceptores": len(trabajo_perceptores),
                "importePercepciones": float(trabajo_percepciones),
                "importeRetenciones": float(trabajo_retenciones),
            },
            "rendimientosProfesionales": {
                "numPerceptores": len(prof_perceptores),
                "importePercepciones": float(prof_percepciones),
                "importeRetenciones": float(prof_retenciones),
            },
            "totalAIngresarCasilla30": total_111,
        },
        "modelo115": {
            "trimestre": trimestre,
            "anio": anio,
            "desde": f_desde,
            "hasta": f_hasta,
            "numPerceptoresCasilla01": len(alq_perceptores),
            "baseRetencionesCasilla02": float(alq_bases),
            "retencionesPracticadasCasilla03": total_115,
            "totalAIngresarCasilla05": total_115,
        }
    }


@router.get(
    "/hoja/{hoja_id}/iva/libro",
    response_model=LibroIvaRespuestaOut,
    summary="Obtener Libro Registro de IVA Repercutido o Soportado",
)
def obtener_libro_iva(
    hoja_id: int,
    libro: str,
    desde: Optional[str] = None,
    hasta: Optional[str] = None,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    libro_norm = libro.strip().lower()
    if libro_norm not in ("repercutido", "soportado"):
        raise HTTPException(
            status_code=422,
            detail="El parámetro 'libro' debe ser 'repercutido' o 'soportado'",
        )

    f_desde = _validar_fecha_factura(desde) if desde is not None else None
    f_hasta = _validar_fecha_factura(hasta) if hasta is not None else None

    if f_desde is not None and f_hasta is not None and f_desde > f_hasta:
        raise HTTPException(
            status_code=422,
            detail="La fecha 'desde' no puede ser posterior a la fecha 'hasta'",
        )

    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    tipo_factura = "emitida" if libro_norm == "repercutido" else "recibida"

    stmt = (
        select(FacturaDB)
        .where(FacturaDB.hoja_id == hoja.pk, FacturaDB.tipo == tipo_factura)
        .options(selectinload(FacturaDB.tercero))
    )
    if f_desde is not None:
        stmt = stmt.where(FacturaDB.fecha >= f_desde)
    if f_hasta is not None:
        stmt = stmt.where(FacturaDB.fecha <= f_hasta)

    stmt = stmt.order_by(FacturaDB.fecha.asc(), FacturaDB.asiento_num.asc())
    facturas = session.scalars(stmt).all()

    anuladores = _asientos_anuladores_hoja(session, hoja.pk)

    tipos_ordenados = [Decimal("0.00"), Decimal("4.00"), Decimal("10.00"), Decimal("21.00")]
    totales_por_tipo = {
        t: {
            "base": Decimal("0.00"),
            "cuota": Decimal("0.00"),
            "total": Decimal("0.00"),
            "numFacturas": 0,
        }
        for t in tipos_ordenados
    }

    totales_general = {
        "base": Decimal("0.00"),
        "cuota": Decimal("0.00"),
        "total": Decimal("0.00"),
        "numFacturas": 0,
    }

    facturas_salida = []
    num_anuladas = 0

    for f in facturas:
        es_anulada = f.asiento_num in anuladores
        if es_anulada:
            num_anuladas += 1
        else:
            t_iva = f.tipo_iva.quantize(CENTIMO)
            if t_iva in totales_por_tipo:
                totales_por_tipo[t_iva]["base"] += f.base_imponible
                totales_por_tipo[t_iva]["cuota"] += f.cuota_iva
                totales_por_tipo[t_iva]["total"] += f.total
                totales_por_tipo[t_iva]["numFacturas"] += 1
            totales_general["base"] += f.base_imponible
            totales_general["cuota"] += f.cuota_iva
            totales_general["total"] += f.total
            totales_general["numFacturas"] += 1

        facturas_salida.append({
            "id": f.id,
            "tipo": f.tipo,
            "terceroId": f.tercero_id,
            "terceroNombre": f.tercero.nombre,
            "terceroNif": f.tercero.cif_nif or "",
            "terceroSubcuenta": f.tercero.subcuenta,
            "numeroFactura": f.numero_factura,
            "fecha": f.fecha,
            "concepto": f.concepto,
            "baseImponible": f.base_imponible,
            "tipoIva": f.tipo_iva,
            "cuotaIva": f.cuota_iva,
            "total": f.total,
            "asientoNum": f.asiento_num,
            "anulada": es_anulada,
        })

    return {
        "libro": libro_norm,
        "desde": f_desde,
        "hasta": f_hasta,
        "facturas": facturas_salida,
        "totalesPorTipo": [
            {"tipoIva": t, **totales_por_tipo[t]} for t in tipos_ordenados
        ],
        "totales": totales_general,
        "numAnuladas": num_anuladas,
    }


@router.get(
    "/hoja/{hoja_id}/iva/resumen",
    response_model=ResumenIvaRespuestaOut,
    summary="Obtener Resumen Trimestral y Anual de IVA",
)
def obtener_resumen_iva(
    hoja_id: int,
    anio: str,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    anio_str = anio.strip()
    if not re.match(r"^\d{4}$", anio_str):
        raise HTTPException(status_code=422, detail="El año debe tener formato YYYY de 4 dígitos")

    anio_num = int(anio_str)
    if anio_num < 2000 or anio_num > 2100:
        raise HTTPException(status_code=422, detail="El año debe estar entre 2000 y 2100")

    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    fecha_ini = f"{anio_str}-01-01"
    fecha_fin = f"{anio_str}-12-31"

    stmt = select(FacturaDB).where(
        FacturaDB.hoja_id == hoja.pk,
        FacturaDB.fecha >= fecha_ini,
        FacturaDB.fecha <= fecha_fin,
    )
    facturas_anio = session.scalars(stmt).all()

    anuladores = _asientos_anuladores_hoja(session, hoja.pk)

    rangos_trimestres = [
        (1, f"{anio_str}-01-01", f"{anio_str}-03-31"),
        (2, f"{anio_str}-04-01", f"{anio_str}-06-30"),
        (3, f"{anio_str}-07-01", f"{anio_str}-09-30"),
        (4, f"{anio_str}-10-01", f"{anio_str}-12-31"),
    ]

    tipos_ordenados = [Decimal("0.00"), Decimal("4.00"), Decimal("10.00"), Decimal("21.00")]

    def _calcular_bloque(facturas_filtradas: list[FacturaDB]):
        por_tipo = {t: {"base": Decimal("0.00"), "cuota": Decimal("0.00")} for t in tipos_ordenados}
        total_base = Decimal("0.00")
        total_cuota = Decimal("0.00")

        for f in facturas_filtradas:
            t_iva = f.tipo_iva.quantize(CENTIMO)
            if t_iva in por_tipo:
                por_tipo[t_iva]["base"] += f.base_imponible
                por_tipo[t_iva]["cuota"] += f.cuota_iva
            total_base += f.base_imponible
            total_cuota += f.cuota_iva

        return {
            "porTipo": [{"tipoIva": t, **por_tipo[t]} for t in tipos_ordenados],
            "base": total_base,
            "cuota": total_cuota,
        }

    def _resolver_estado(resultado: Decimal) -> str:
        if resultado > Decimal("0.00"):
            return "a_ingresar"
        if resultado < Decimal("0.00"):
            return "a_compensar"
        return "cero"

    trimestres_out = []
    anual_rep_facturas = []
    anual_sop_facturas = []
    anual_anuladas = 0

    for num_t, d_ini, d_fin in rangos_trimestres:
        facs_t = [f for f in facturas_anio if d_ini <= f.fecha <= d_fin]
        anuladas_t = [f for f in facs_t if f.asiento_num in anuladores]
        activas_t = [f for f in facs_t if f.asiento_num not in anuladores]

        rep_t = [f for f in activas_t if f.tipo == "emitida"]
        sop_t = [f for f in activas_t if f.tipo == "recibida"]

        bloque_rep = _calcular_bloque(rep_t)
        bloque_sop = _calcular_bloque(sop_t)

        res_t = bloque_rep["cuota"] - bloque_sop["cuota"]

        trimestres_out.append({
            "trimestre": num_t,
            "desde": d_ini,
            "hasta": d_fin,
            "repercutido": bloque_rep,
            "soportado": bloque_sop,
            "resultado": res_t,
            "estado": _resolver_estado(res_t),
            "numAnuladasExcluidas": len(anuladas_t),
        })

        anual_rep_facturas.extend(rep_t)
        anual_sop_facturas.extend(sop_t)
        anual_anuladas += len(anuladas_t)

    bloque_anual_rep = _calcular_bloque(anual_rep_facturas)
    bloque_anual_sop = _calcular_bloque(anual_sop_facturas)
    res_anual = bloque_anual_rep["cuota"] - bloque_anual_sop["cuota"]

    return {
        "anio": anio_num,
        "trimestres": trimestres_out,
        "anual": {
            "repercutido": bloque_anual_rep,
            "soportado": bloque_anual_sop,
            "resultado": res_anual,
            "estado": _resolver_estado(res_anual),
            "numAnuladasExcluidas": anual_anuladas,
        },
    }
