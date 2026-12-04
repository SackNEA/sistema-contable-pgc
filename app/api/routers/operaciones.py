"""Rutas de operaciones contables: nóminas, conciliación, ajustes, recurrentes, cuentas anuales, Impuesto de Sociedades y presupuestos (Fase R4)."""
from app.models import AsientoRecurrenteDB, PresupuestoPartidaDB, SubcuentaPersonalizadaDB, UsuarioDB
from app.schemas import (
    AjusteDeterioroIn,
    AjusteExistenciasIn,
    AjustePeriodificacionIn,
    AsientoRecurrenteCrearIn,
    AsientoRecurrenteOut,
    CENTIMO,
    ConciliacionPeticionIn,
    ImpuestoSociedadesPeticionIn,
    NominaCalculoIn,
    PresupuestoPartidaCrearIn,
    PresupuestoPartidaOut,
    SubcuentaCrearIn,
    SubcuentaOut,
)
from app.services import (
    _asientos_anuladores_hoja,
    _cargar_hoja,
    _filtro_empresa_id,
    _iso,
    _validar_fecha_factura,
)
from app.api.deps import (
    empresa_id_para_escritura,
    empresa_id_para_lectura,
    get_usuario_actual,
)
from app.db import _escritura, get_session
from app.core import clock
from decimal import Decimal
from decimal import ROUND_HALF_UP
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import List
from typing import Optional
import json

router = APIRouter()


@router.post("/hoja/{hoja_id}/nominas/asiento-borrador", summary="Calcular nómina y generar asiento borrador cuadrado (640, 649 a 4751, 476, 572)")
def generar_asiento_nomina(
    hoja_id: int,
    datos: NominaCalculoIn,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Calcula retenciones, cuotas a la SS y genera el asiento contable de nómina reglamentario del PGC."""
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    fecha = _validar_fecha_factura(datos.fecha)
    concepto = datos.concepto.strip() if datos.concepto else f"Nómina y seguros sociales ({fecha})"

    # Cálculos oficiales con Decimal y redondeo al céntimo
    bruto = datos.sueldoBruto
    irpf_cuota = (bruto * datos.porcentajeIrpf / Decimal("100")).quantize(CENTIMO, rounding=ROUND_HALF_UP)
    ss_trabajador = (bruto * datos.ssTrabajadorPorcentaje / Decimal("100")).quantize(CENTIMO, rounding=ROUND_HALF_UP)
    ss_empresa = (bruto * datos.ssEmpresaPorcentaje / Decimal("100")).quantize(CENTIMO, rounding=ROUND_HALF_UP)

    # Sueldo neto que cobra el trabajador
    sueldo_neto = bruto - irpf_cuota - ss_trabajador

    # Total que se ingresa a la Seguridad Social (empresa + trabajador)
    total_ss_acreedora = ss_empresa + ss_trabajador

    # Coste total para la empresa
    coste_empresa_total = bruto + ss_empresa

    # Asiento contable del PGC
    asiento_borrador = {
        "fecha": fecha,
        "concepto": concepto[:150],
        "lineasDebe": [
            {"cuenta": "640", "monto": float(bruto)},
            {"cuenta": "649", "monto": float(ss_empresa)},
        ],
        "lineasHaber": [
            {"cuenta": "4751", "monto": float(irpf_cuota)},
            {"cuenta": "476", "monto": float(total_ss_acreedora)},
            {"cuenta": datos.cuentaPago, "monto": float(sueldo_neto)},
        ]
    }

    return {
        "resumen": {
            "sueldoBruto": float(bruto),
            "retencionIrpf": float(irpf_cuota),
            "ssTrabajador": float(ss_trabajador),
            "sueldoNeto": float(sueldo_neto),
            "ssEmpresaGasto": float(ss_empresa),
            "totalSeguridadSocial476": float(total_ss_acreedora),
            "costeTotalEmpresa": float(coste_empresa_total),
        },
        "asiento": asiento_borrador,
    }


@router.post("/hoja/{hoja_id}/conciliacion/analizar", summary="Analizar extracto bancario contra los apuntes de la 572")
def analizar_conciliacion_bancaria(
    hoja_id: int,
    datos: ConciliacionPeticionIn,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Cruza movimientos del extracto bancario con los asientos de la 572, detectando descuadres y sugiriendo cuentas."""
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    prefijo_cta = datos.cuentaBancaria.strip()
    anuladores = _asientos_anuladores_hoja(session, hoja.pk)

    # 1. Extraer apuntes contables activos de la cuenta bancaria en la hoja
    apuntes_contables = []
    saldo_contable = Decimal("0.00")

    for a in hoja.asientos:
        if a.num in anuladores:
            continue
        for l in a.lineas:
            if l.cuenta.startswith(prefijo_cta):
                # En bancos: Debe = entrada (+), Haber = salida (-)
                monto_con_signo = l.monto if l.lado == "D" else -l.monto
                saldo_contable += monto_con_signo
                apuntes_contables.append({
                    "asientoNum": a.num,
                    "fecha": a.fecha,
                    "concepto": a.concepto,
                    "lado": l.lado,
                    "cuenta": l.cuenta,
                    "monto": l.monto,
                    "montoConSigno": monto_con_signo,
                    "usado": False,
                })

    # 2. Casar movimientos bancarios
    conciliados = []
    pendientes_en_diario = []
    saldo_banco_total = Decimal("0.00")

    for m in datos.movimientos:
        saldo_banco_total += m.importe
        fecha_banco = _validar_fecha_factura(m.fecha)
        monto_banco = m.importe

        # Buscar coincidencia exacta en apuntes contables no emparejados
        coincidencia = None
        for ap in apuntes_contables:
            if ap["usado"]:
                continue
            if ap["montoConSigno"] == monto_banco:
                coincidencia = ap
                ap["usado"] = True
                break

        if coincidencia:
            conciliados.append({
                "fechaBanco": fecha_banco,
                "conceptoBanco": m.concepto,
                "importe": float(monto_banco),
                "asientoNum": coincidencia["asientoNum"],
                "fechaDiario": coincidencia["fecha"],
                "conceptoDiario": coincidencia["concepto"],
            })
        else:
            # Movimiento pendiente en contabilidad -> Sugerir cuenta contable del PGC
            concepto_low = m.concepto.lower()
            if monto_banco < Decimal("0.00"):
                if any(w in concepto_low for w in ("comision", "comisión", "mantenimiento", "cuota", "gastos")):
                    cuenta_sugerida = "626"  # Servicios bancarios y similares
                    desc_sugerida = "Gasto bancario por comisiones"
                elif "interes" in concepto_low or "interés" in concepto_low:
                    cuenta_sugerida = "669"  # Otros gastos financieros
                    desc_sugerida = "Intereses deudores"
                else:
                    cuenta_sugerida = "410"  # Acreedores varios / suministros
                    desc_sugerida = "Cargo bancario pendiente de clasificar"
            else:
                if any(w in concepto_low for w in ("interes", "interés", "rendimiento")):
                    cuenta_sugerida = "769"  # Otros ingresos financieros
                    desc_sugerida = "Ingreso financiero por intereses"
                else:
                    cuenta_sugerida = "430"  # Cobro de cliente
                    desc_sugerida = "Cobro bancario de cliente"

            # Asiento borrador sugerido para registrarlo en un clic
            monto_abs = float(abs(monto_banco))
            if monto_banco < Decimal("0.00"):
                debe_as = [{"cuenta": cuenta_sugerida, "monto": monto_abs}]
                haber_as = [{"cuenta": prefijo_cta, "monto": monto_abs}]
            else:
                debe_as = [{"cuenta": prefijo_cta, "monto": monto_abs}]
                haber_as = [{"cuenta": cuenta_sugerida, "monto": monto_abs}]

            pendientes_en_diario.append({
                "fecha": fecha_banco,
                "concepto": m.concepto,
                "importe": float(monto_banco),
                "cuentaSugerida": cuenta_sugerida,
                "explicacion": desc_sugerida,
                "asientoSugerido": {
                    "fecha": fecha_banco,
                    "concepto": f"{m.concepto} (Conciliación bancaria)",
                    "lineasDebe": debe_as,
                    "lineasHaber": haber_as,
                }
            })

    # 3. Apuntes del diario que no aparecieron en el extracto del banco
    pendientes_en_banco = [
        {
            "asientoNum": ap["asientoNum"],
            "fecha": ap["fecha"],
            "concepto": ap["concepto"],
            "lado": ap["lado"],
            "cuenta": ap["cuenta"],
            "monto": float(ap["montoConSigno"]),
        }
        for ap in apuntes_contables if not ap["usado"]
    ]

    diferencia = saldo_banco_total - saldo_contable

    return {
        "cuentaBancaria": prefijo_cta,
        "resumen": {
            "saldoContable572": float(saldo_contable),
            "saldoBancoExtracto": float(saldo_banco_total),
            "diferencia": float(diferencia),
            "estaCuadrado": (saldo_contable == saldo_banco_total),
        },
        "conciliados": conciliados,
        "pendientesEnDiario": pendientes_en_diario,
        "pendientesEnBanco": pendientes_en_banco,
    }


@router.post("/hoja/{hoja_id}/ajustes-cierre/existencias", summary="Generar asientos de regularización de existencias (300 y 610)")
def generar_ajuste_existencias(
    hoja_id: int,
    datos: AjusteExistenciasIn,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    fecha = _validar_fecha_factura(datos.fecha)
    asientos = []

    # 1. Asiento de anulación de existencias iniciales (si había)
    if datos.existenciasIniciales > Decimal("0.00"):
        asientos.append({
            "concepto": "Baja de existencias iniciales de mercaderías (Cierre)",
            "fecha": fecha,
            "lineasDebe": [{"cuenta": datos.cuentaVariacion, "monto": float(datos.existenciasIniciales)}],
            "lineasHaber": [{"cuenta": datos.cuentaExistencias, "monto": float(datos.existenciasIniciales)}],
        })

    # 2. Asiento de reconocimiento de existencias finales (si hay)
    if datos.existenciasFinales > Decimal("0.00"):
        asientos.append({
            "concepto": "Alta de existencias finales según inventario físico (Cierre)",
            "fecha": fecha,
            "lineasDebe": [{"cuenta": datos.cuentaExistencias, "monto": float(datos.existenciasFinales)}],
            "lineasHaber": [{"cuenta": datos.cuentaVariacion, "monto": float(datos.existenciasFinales)}],
        })

    impacto_resultado = datos.existenciasFinales - datos.existenciasIniciales
    return {
        "tipo": "variacion_existencias",
        "impactoEnResultado": float(impacto_resultado),
        "explicacion": f"Variación neta de existencias: {impacto_resultado:+.2f}€ en la cuenta {datos.cuentaVariacion}",
        "asientos": asientos,
    }


@router.post("/hoja/{hoja_id}/ajustes-cierre/periodificacion", summary="Generar asiento de gastos anticipados (Cuenta 480)")
def generar_ajuste_periodificacion(
    hoja_id: int,
    datos: AjustePeriodificacionIn,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    fecha = _validar_fecha_factura(datos.fecha)
    # Cálculo de la cuota proporcional no consumida que pasa al año siguiente
    importe_periodificado = (
        datos.importeGastoTotal * Decimal(datos.mesesSiguienteAnio) / Decimal(datos.mesesTotales)
    ).quantize(CENTIMO, rounding=ROUND_HALF_UP)

    monto_fl = float(importe_periodificado)
    asiento = {
        "concepto": f"Periodificación gastos anticipados ({datos.mesesSiguienteAnio} de {datos.mesesTotales} meses)",
        "fecha": fecha,
        "lineasDebe": [{"cuenta": datos.cuentaPeriodificacion, "monto": monto_fl}],
        "lineasHaber": [{"cuenta": datos.cuentaGasto, "monto": monto_fl}],
    }

    return {
        "tipo": "gastos_anticipados",
        "importePeriodificado": monto_fl,
        "explicacion": f"Se difieren {monto_fl}€ de la cuenta {datos.cuentaGasto} a la {datos.cuentaPeriodificacion} para el ejercicio siguiente.",
        "asiento": asiento,
    }


@router.post("/hoja/{hoja_id}/ajustes-cierre/deterioro", summary="Generar asiento de provisión por insolvencia (694 a 490)")
def generar_ajuste_deterioro(
    hoja_id: int,
    datos: AjusteDeterioroIn,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    fecha = _validar_fecha_factura(datos.fecha)
    monto_fl = float(datos.importe)
    concepto_as = datos.concepto or f"Deterioro de créditos comerciales (insolvencias {datos.clienteSubcuenta})"

    asiento = {
        "concepto": concepto_as[:150],
        "fecha": fecha,
        "lineasDebe": [{"cuenta": datos.cuentaGastoDeterioro, "monto": monto_fl}],
        "lineasHaber": [{"cuenta": datos.cuentaCorrectora, "monto": monto_fl}],
    }

    return {
        "tipo": "deterioro_creditos",
        "importeDeterioro": monto_fl,
        "explicacion": f"Dotación por insolvencia de {monto_fl}€ con cargo a {datos.cuentaGastoDeterioro} y abono a {datos.cuentaCorrectora}.",
        "asiento": asiento,
    }


@router.post("/subcuentas", status_code=status.HTTP_201_CREATED, response_model=SubcuentaOut, summary="Crear una subcuenta contable propia")
def crear_subcuenta_personalizada(
    datos: SubcuentaCrearIn,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        existente = session.scalar(
            select(SubcuentaPersonalizadaDB).where(
                SubcuentaPersonalizadaDB.empresa_id == empresa_id,
                SubcuentaPersonalizadaDB.codigo == datos.codigo,
            )
        )
        if existente:
            raise HTTPException(status_code=409, detail=f"La subcuenta {datos.codigo} ya existe en esta empresa")

        padre = datos.codigo[:3]
        sub = SubcuentaPersonalizadaDB(
            usuario_id=usuario.id,
            empresa_id=empresa_id,
            codigo=datos.codigo,
            descripcion=datos.descripcion.strip(),
            cuenta_padre=padre,
            activo=True,
            creada_en=clock._ahora(),
        )
        session.add(sub)
        session.commit()
        session.refresh(sub)

    return {
        "id": sub.id,
        "codigo": sub.codigo,
        "descripcion": sub.descripcion,
        "cuentaPadre": sub.cuenta_padre,
        "activo": sub.activo,
        "creadaEn": _iso(sub.creada_en),
    }


@router.get("/subcuentas", response_model=List[SubcuentaOut], summary="Listar subcuentas propias de la empresa")
def listar_subcuentas_personalizadas(
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    subcuentas = session.scalars(
        select(SubcuentaPersonalizadaDB)
        .where(
            SubcuentaPersonalizadaDB.empresa_id == empresa_id,
            SubcuentaPersonalizadaDB.activo.is_(True),
        )
        .order_by(SubcuentaPersonalizadaDB.codigo.asc())
    ).all()

    return [
        {
            "id": s.id,
            "codigo": s.codigo,
            "descripcion": s.descripcion,
            "cuentaPadre": s.cuenta_padre,
            "activo": s.activo,
            "creadaEn": _iso(s.creada_en),
        }
        for s in subcuentas
    ]


@router.post("/asientos-recurrentes", status_code=status.HTTP_201_CREATED, response_model=AsientoRecurrenteOut, summary="Crear plantilla de asiento recurrente")
def crear_asiento_recurrente(
    datos: AsientoRecurrenteCrearIn,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        lineas_dict = {
            "lineasDebe": [{"cuenta": l.cuenta, "monto": float(l.monto)} for l in datos.lineasDebe],
            "lineasHaber": [{"cuenta": l.cuenta, "monto": float(l.monto)} for l in datos.lineasHaber],
        }
        plantilla = AsientoRecurrenteDB(
            usuario_id=usuario.id,
            empresa_id=empresa_id,
            nombre=datos.nombre.strip(),
            periodicidad=datos.periodicidad.strip().lower(),
            concepto_defecto=datos.conceptoDefecto.strip() if datos.conceptoDefecto else datos.nombre.strip(),
            lineas_json=json.dumps(lineas_dict),
            activo=True,
            creado_en=clock._ahora(),
        )
        session.add(plantilla)
        session.commit()
        session.refresh(plantilla)

    return {
        "id": plantilla.id,
        "nombre": plantilla.nombre,
        "periodicidad": plantilla.periodicidad,
        "conceptoDefecto": plantilla.concepto_defecto,
        "lineasDebe": lineas_dict["lineasDebe"],
        "lineasHaber": lineas_dict["lineasHaber"],
        "activo": plantilla.activo,
        "creadoEn": _iso(plantilla.creado_en),
    }


@router.get("/asientos-recurrentes", response_model=List[AsientoRecurrenteOut], summary="Listar plantillas de asientos recurrentes")
def listar_asientos_recurrentes(
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    plantillas = session.scalars(
        select(AsientoRecurrenteDB)
        .where(
            _filtro_empresa_id(
                session, usuario.id, empresa_id, AsientoRecurrenteDB.empresa_id
            ),
            AsientoRecurrenteDB.activo.is_(True),
        )
        .order_by(AsientoRecurrenteDB.id.desc())
    ).all()

    resultado = []
    for p in plantillas:
        try:
            lineas = json.loads(p.lineas_json)
        except Exception:
            lineas = {"lineasDebe": [], "lineasHaber": []}

        resultado.append({
            "id": p.id,
            "nombre": p.nombre,
            "periodicidad": p.periodicidad,
            "conceptoDefecto": p.concepto_defecto,
            "lineasDebe": lineas.get("lineasDebe", []),
            "lineasHaber": lineas.get("lineasHaber", []),
            "activo": p.activo,
            "creadoEn": _iso(p.creado_en),
        })

    return resultado


@router.post("/hoja/{hoja_id}/asientos-recurrentes/{plantilla_id}/generar", summary="Generar asiento borrador a partir de una plantilla recurrente")
def generar_asiento_desde_recurrente(
    hoja_id: int,
    plantilla_id: int,
    fecha: str = Query(..., description="Fecha para el apunte YYYY-MM-DD"),
    concepto_personalizado: Optional[str] = Query(None, description="Concepto opcional para sobrescribir"),
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    plantilla = session.scalar(
        select(AsientoRecurrenteDB).where(
            AsientoRecurrenteDB.id == plantilla_id,
            AsientoRecurrenteDB.usuario_id == usuario.id,
            _filtro_empresa_id(
                session, usuario.id, empresa_id, AsientoRecurrenteDB.empresa_id
            ),
        )
    )
    if plantilla is None:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")

    fecha_val = _validar_fecha_factura(fecha)
    lineas = json.loads(plantilla.lineas_json)

    concepto = concepto_personalizado or plantilla.concepto_defecto or plantilla.nombre

    asiento_borrador = {
        "fecha": fecha_val,
        "concepto": concepto[:150],
        "lineasDebe": lineas.get("lineasDebe", []),
        "lineasHaber": lineas.get("lineasHaber", []),
    }

    return {
        "plantillaId": plantilla.id,
        "nombrePlantilla": plantilla.nombre,
        "asiento": asiento_borrador,
    }


@router.get("/hoja/{hoja_id}/cuentas-anuales-abreviadas", summary="Resumen oficial de cuentas anuales abreviadas (PyG y masas patrimoniales)")
def obtener_cuentas_anuales_abreviadas(
    hoja_id: int,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Calcula el Resultado de Explotación, Financiero y Antes de Impuestos a partir de los apuntes reales."""
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    anuladores = _asientos_anuladores_hoja(session, hoja.pk)

    ingresos_explotacion = Decimal("0.00")
    gastos_explotacion = Decimal("0.00")
    ingresos_financieros = Decimal("0.00")
    gastos_financieros = Decimal("0.00")

    for a in hoja.asientos:
        if a.num in anuladores:
            continue
        for l in a.lineas:
            cta = l.cuenta
            if not cta:
                continue

            # Grupo 7 (Ingresos: Haber suma, Debe resta)
            if cta.startswith("7"):
                monto = l.monto if l.lado == "H" else -l.monto
                if cta.startswith("76"):
                    ingresos_financieros += monto
                else:
                    ingresos_explotacion += monto

            # Grupo 6 (Gastos: Debe suma, Haber resta) - excluyendo la 630
            elif cta.startswith("6") and not cta.startswith("630"):
                monto = l.monto if l.lado == "D" else -l.monto
                if cta.startswith("66"):
                    gastos_financieros += monto
                else:
                    gastos_explotacion += monto

    resultado_explotacion = ingresos_explotacion - gastos_explotacion
    resultado_financiero = ingresos_financieros - gastos_financieros
    resultado_antes_impuestos = resultado_explotacion + resultado_financiero

    return {
        "hojaId": hoja.id,
        "nombre": hoja.nombre,
        "cuentaPyGAbreviada": {
            "ingresosExplotacion": float(ingresos_explotacion),
            "gastosExplotacion": float(gastos_explotacion),
            "resultadoExplotacionEBITDA": float(resultado_explotacion),
            "ingresosFinancieros": float(ingresos_financieros),
            "gastosFinancieros": float(gastos_financieros),
            "resultadoFinanciero": float(resultado_financiero),
            "resultadoAntesImpuestosRCAI": float(resultado_antes_impuestos),
        }
    }


@router.post("/hoja/{hoja_id}/impuesto-sociedades/estimacion", summary="Calcular Impuesto sobre Sociedades y generar asiento 630 a 4752/473")
def estimar_impuesto_sociedades(
    hoja_id: int,
    datos: ImpuestoSociedadesPeticionIn,
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Estima el IS (Mod. 200) según el beneficio contable y genera el asiento del PGC (630 a 473 y 4752)."""
    cuentas = obtener_cuentas_anuales_abreviadas(hoja_id, empresa_id, usuario, session)
    rcai_fl = cuentas["cuentaPyGAbreviada"]["resultadoAntesImpuestosRCAI"]
    rcai = Decimal(str(rcai_fl)).quantize(CENTIMO)
    fecha = _validar_fecha_factura(datos.fecha)

    if rcai <= Decimal("0.00"):
        return {
            "resultadoAntesImpuestos": float(rcai),
            "tipoImpositivo": float(datos.tipoImpositivo),
            "cuotaImpuesto630": 0.0,
            "pagosFraccionados473": float(datos.pagosFraccionados473),
            "cuotaDiferencial4752": 0.0,
            "resultadoNetoEjercicio": float(rcai),
            "mensaje": "La empresa está en pérdidas o beneficio cero: no procede dotar Impuesto sobre Sociedades.",
            "asiento": None,
        }

    # Cuota bruta íntegra del impuesto (Cuenta 630)
    cuota_630 = (rcai * datos.tipoImpositivo / Decimal("100")).quantize(CENTIMO, rounding=ROUND_HALF_UP)

    # Cuota diferencial descontando lo que ya pagó en los modelos 202 (Cuenta 473)
    cuota_a_pagar_4752 = cuota_630 - datos.pagosFraccionados473
    cuota_a_pagar_4752 = max(cuota_a_pagar_4752, Decimal("0.00"))

    resultado_neto = rcai - cuota_630

    # Construir asiento contable oficial del PGC
    lineas_haber = []
    if datos.pagosFraccionados473 > Decimal("0.00"):
        pago_comp = min(datos.pagosFraccionados473, cuota_630)
        lineas_haber.append({"cuenta": "473", "monto": float(pago_comp)})

    if cuota_a_pagar_4752 > Decimal("0.00"):
        lineas_haber.append({"cuenta": "4752", "monto": float(cuota_a_pagar_4752)})

    asiento_borrador = {
        "fecha": fecha,
        "concepto": f"Liquidación estimada Impuesto sobre Sociedades ({datos.tipoImpositivo}% s/ {rcai}€)",
        "lineasDebe": [{"cuenta": "630", "monto": float(cuota_630)}],
        "lineasHaber": lineas_haber,
    }

    return {
        "resultadoAntesImpuestos": float(rcai),
        "tipoImpositivo": float(datos.tipoImpositivo),
        "cuotaImpuesto630": float(cuota_630),
        "pagosFraccionados473": float(datos.pagosFraccionados473),
        "cuotaDiferencial4752": float(cuota_a_pagar_4752),
        "resultadoNetoEjercicio": float(resultado_neto),
        "asiento": asiento_borrador,
    }


@router.post("/presupuestos", status_code=status.HTTP_201_CREATED, response_model=PresupuestoPartidaOut, summary="Fijar o actualizar partida presupuestaria")
def guardar_partida_presupuestaria(
    datos: PresupuestoPartidaCrearIn,
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        cta = datos.cuenta.strip()
        existente = session.scalar(
            select(PresupuestoPartidaDB).where(
                PresupuestoPartidaDB.empresa_id == empresa_id,
                PresupuestoPartidaDB.anio == datos.anio,
                PresupuestoPartidaDB.cuenta == cta,
            )
        )
        if existente:
            existente.descripcion = datos.descripcion.strip()
            existente.importe_presupuestado = datos.importePresupuestado
            partida = existente
        else:
            partida = PresupuestoPartidaDB(
                usuario_id=usuario.id,
                empresa_id=empresa_id,
                anio=datos.anio,
                cuenta=cta,
                descripcion=datos.descripcion.strip(),
                importe_presupuestado=datos.importePresupuestado,
                creado_en=clock._ahora(),
            )
            session.add(partida)

        session.commit()
        session.refresh(partida)

    return {
        "id": partida.id,
        "anio": partida.anio,
        "cuenta": partida.cuenta,
        "descripcion": partida.descripcion,
        "importePresupuestado": partida.importe_presupuestado,
        "creadoEn": _iso(partida.creado_en),
    }


@router.get("/presupuestos", response_model=List[PresupuestoPartidaOut], summary="Listar partidas presupuestadas de un año")
def listar_partidas_presupuesto(
    anio: int = Query(2026, description="Año a consultar"),
    empresa_id: int = Depends(empresa_id_para_escritura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    partidas = session.scalars(
        select(PresupuestoPartidaDB)
        .where(PresupuestoPartidaDB.empresa_id == empresa_id, PresupuestoPartidaDB.anio == anio)
        .order_by(PresupuestoPartidaDB.cuenta.asc())
    ).all()

    return [
        {
            "id": p.id,
            "anio": p.anio,
            "cuenta": p.cuenta,
            "descripcion": p.descripcion,
            "importePresupuestado": p.importe_presupuestado,
            "creadoEn": _iso(p.creado_en),
        }
        for p in partidas
    ]


@router.get("/hoja/{hoja_id}/presupuestos/comparativa", summary="Comparativa de Presupuesto vs Real y cálculo de desviaciones")
def comparativa_presupuesto_real(
    hoja_id: int,
    anio: int = Query(2026, description="Año del presupuesto a comparar"),
    empresa_id: int = Depends(empresa_id_para_lectura),
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    hoja = _cargar_hoja(session, usuario.id, hoja_id, empresa_id)
    if hoja is None:
        raise HTTPException(status_code=404, detail="Hoja no encontrada")

    # 1. Obtener presupuesto
    partidas = session.scalars(
        select(PresupuestoPartidaDB)
        .where(PresupuestoPartidaDB.empresa_id == empresa_id, PresupuestoPartidaDB.anio == anio)
        .order_by(PresupuestoPartidaDB.cuenta.asc())
    ).all()

    # 2. Calcular saldos reales acumulados en la hoja de diario
    anuladores = _asientos_anuladores_hoja(session, hoja.pk)
    saldos_reales = {}

    for a in hoja.asientos:
        if a.num in anuladores:
            continue
        for l in a.lineas:
            cta = l.cuenta
            if not cta:
                continue

            # Para gastos (grupo 6): el saldo natural es Debe - Haber
            if cta.startswith("6"):
                saldos_reales[cta] = saldos_reales.get(cta, Decimal("0.00")) + (l.monto if l.lado == "D" else -l.monto)
            # Para ingresos (grupo 7): el saldo natural es Haber - Debe
            elif cta.startswith("7"):
                saldos_reales[cta] = saldos_reales.get(cta, Decimal("0.00")) + (l.monto if l.lado == "H" else -l.monto)

    # 3. Cruzar presupuesto contra realidad
    resultado_partidas = []
    tot_pres_ing = Decimal("0.00")
    tot_real_ing = Decimal("0.00")
    tot_pres_gas = Decimal("0.00")
    tot_real_gas = Decimal("0.00")

    for p in partidas:
        cta_p = p.cuenta
        es_ingreso = cta_p.startswith("7")

        # Buscar saldos reales que empiecen por esta cuenta (ej. si presupuestó la 628, sumar 628, 6280001, etc.)
        real_acum = sum(
            (monto for c, monto in saldos_reales.items() if c.startswith(cta_p)),
            Decimal("0.00")
        )

        presup = p.importe_presupuestado
        desviacion_eur = real_acum - presup
        desviacion_pct = round(float(desviacion_eur / presup * Decimal("100")), 1) if presup > 0 else 0.0

        if es_ingreso:
            tot_pres_ing += presup
            tot_real_ing += real_acum
            # En ingresos: vender más de lo presupuestado es favorable
            estado = "favorable" if desviacion_eur >= 0 else "desfavorable"
        else:
            tot_pres_gas += presup
            tot_real_gas += real_acum
            # En gastos: gastar más de lo presupuestado es desfavorable (sobrecoste)
            estado = "desfavorable" if desviacion_eur > 0 else "favorable"

        resultado_partidas.append({
            "cuenta": cta_p,
            "descripcion": p.descripcion,
            "tipo": "ingreso" if es_ingreso else "gasto",
            "presupuestado": float(presup),
            "real": float(real_acum),
            "desviacionEuros": float(desviacion_eur),
            "desviacionPorcentaje": desviacion_pct,
            "estado": estado,
        })

    return {
        "anio": anio,
        "totales": {
            "ingresosPresupuestados": float(tot_pres_ing),
            "ingresosReales": float(tot_real_ing),
            "desviacionIngresos": float(tot_real_ing - tot_pres_ing),
            "gastosPresupuestados": float(tot_pres_gas),
            "gastosReales": float(tot_real_gas),
            "desviacionGastos": float(tot_real_gas - tot_pres_gas),
        },
        "comparativa": resultado_partidas,
    }
