"""Ruta del asistente de IA contable (Fase R4, endurecida en R6)."""
from app.api.deps import get_usuario_actual
from app.core.config import GROQ_MODEL, GROQ_TIMEOUT_SEGUNDOS, demo_ia_limite_dia
from app.core.security import ia_rate_limiter
from app.models import UsuarioDB
from app.schemas import PropuestaAsientoIAIn
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
import logging
logger = logging.getLogger("classic_apunte")

router = APIRouter()


PROMPT_SISTEMA_ASISTENTE_IA = """Eres un Auditor Contable Senior experto en el Plan General Contable (PGC) español.
Tu misión es convertir descripciones de operaciones económicas en asientos contables oficiales, rigurosos y ESTRICTAMENTE CUADRADOS (Debe == Haber).

REGLAS MATEMÁTICAS Y CONTABLES:
1. DESGLOSE OBLIGATORIO: Nunca fusiones cuentas. Si hay IVA (472/477) o IRPF (4751), ponlos SIEMPRE en líneas separadas.
2. MÚLTIPLES LÍNEAS: Los arrays de Debe y Haber pueden y deben tener tantas líneas como sean necesarias (2, 3, 4 o más). NUNCA cortes el asiento.
3. CUADRE MATEMÁTICO: La suma total de los importes en 'lineasDebe' debe ser idéntica al céntimo a la suma de 'lineasHaber'.

Responde ÚNICAMENTE con un JSON válido, sin formato Markdown ni texto fuera de él:
{
  "concepto": "Breve descripción",
  "explicacion": "Explicación de los cálculos",
  "lineasDebe": [
    {"cuenta": "213", "denominacion": "Maquinaria", "monto": 52000.0},
    {"cuenta": "472", "denominacion": "H.P. IVA soportado", "monto": 10920.0}
  ],
  "lineasHaber": [
    {"cuenta": "523", "denominacion": "Proveedores de inmovilizado", "monto": 60500.0},
    {"cuenta": "410", "denominacion": "Acreedores por prestaciones", "monto": 2120.0},
    {"cuenta": "4751", "denominacion": "H.P. retenciones practicadas", "monto": 300.0}
  ]
}
"""


@router.post("/ia/proponer-asiento", summary="Proponer asiento contable cuadrado")
def proponer_asiento_con_ia(
    datos: PropuestaAsientoIAIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
):
    import os
    import json
    from decimal import Decimal, ROUND_HALF_UP
    from datetime import datetime
    from groq import Groq

    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="Servicio de IA no configurado.")

    # El Modo Demo tiene una cuota diaria reducida (DEMO_IA_LIMITE_DIA) para no
    # gastar la cuota de las cuentas reales de la aplicación.
    es_demo = bool(getattr(usuario, "es_demo", False))
    limite_dia = demo_ia_limite_dia() if es_demo else None
    mensaje_dia = (
        f"Has alcanzado la cuota diaria del Modo Demo ({limite_dia} propuestas). "
        "Crea una cuenta para usar el asistente."
        if es_demo
        else None
    )

    permitido, motivo = ia_rate_limiter.consumir(
        usuario.id, por_dia=limite_dia, mensaje_dia=mensaje_dia
    )
    if not permitido:
        raise HTTPException(
            status_code=429,
            detail=motivo,
            headers={"Retry-After": "60"},
        )

    cliente = Groq(api_key=key)
    fecha_asiento = datos.fecha or datetime.now().strftime("%Y-%m-%d")

    prompt = f"Operación: {datos.frase.strip()}\nFecha: {fecha_asiento}\nImportante: Haz una explicación MUY BREVE de máximo 2 líneas. Genera asiento PGC en JSON."

    try:
        completion = cliente.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": PROMPT_SISTEMA_ASISTENTE_IA},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=1024,
            response_format={"type": "json_object"},
            timeout=GROQ_TIMEOUT_SEGUNDOS,
        )
        data = json.loads(completion.choices[0].message.content)
    except Exception:
        # No se filtra el mensaje del proveedor (puede contener claves, rutas o
        # detalles internos). El detalle queda solo en el log del servidor.
        logger.exception("Error al generar propuesta de asiento con IA")
        raise HTTPException(
            status_code=502,
            detail="El servicio de IA no está disponible en este momento.",
        )

    lineas_debe = []
    lineas_haber = []
    suma_debe = Decimal("0.00")
    suma_haber = Decimal("0.00")

    for l in data.get("lineasDebe", []):
        m = Decimal(str(l.get("monto", 0))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        suma_debe += m
        lineas_debe.append({"cuenta": str(l.get("cuenta", "600")), "denominacion": l.get("denominacion", ""), "monto": float(m)})

    for l in data.get("lineasHaber", []):
        m = Decimal(str(l.get("monto", 0))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        suma_haber += m
        lineas_haber.append({"cuenta": str(l.get("cuenta", "572")), "denominacion": l.get("denominacion", ""), "monto": float(m)})

    return {
        "concepto": data.get("concepto", datos.frase[:150]),
        "explicacion": data.get("explicacion", ""),
        "lineasDebe": lineas_debe,
        "lineasHaber": lineas_haber,
        "totalDebe": float(suma_debe),
        "totalHaber": float(suma_haber)
    }
