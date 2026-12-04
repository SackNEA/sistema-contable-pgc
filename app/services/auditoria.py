"""Servicio de auditoría: registro de actividad (Fase R3).

Usa ``clock._ahora()`` mediante lookup de módulo para que el reloj de pruebas
(que parchea ``app.core.clock._ahora``) afecte también a este servicio.
"""
from typing import Optional

from sqlalchemy.orm import Session

from app.core import clock
from app.models import RegistroActividadDB


# AUDITORIA-AUX-INICIO
def _registrar_actividad(
    session: Session,
    usuario_id: int,
    accion: str,
    detalle: str = "",
    empresa_id: Optional[int] = None,
    ip: Optional[str] = None,
) -> RegistroActividadDB:
    reg = RegistroActividadDB(
        usuario_id=usuario_id,
        empresa_id=empresa_id,
        accion=accion,
        detalle=detalle[:255] if detalle else "",
        ip=ip,
        creado_en=clock._ahora(),
    )
    session.add(reg)
    return reg
# AUDITORIA-AUX-FIN
