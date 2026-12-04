"""Schemas de auditoría (Fase R2)."""
from typing import Optional

from pydantic import BaseModel, Field


# AUDITORIA-SCHEMAS-INICIO
class RegistroActividadOut(BaseModel):
    id: int
    usuarioId: int
    usuarioEmail: str
    usuarioNombre: Optional[str] = None
    accion: str
    detalle: str
    ip: Optional[str] = None
    creadoEn: str


class AuditoriaExportarIn(BaseModel):
    tipo: str = Field(min_length=1, max_length=50, description="Tipo de exportación (ej. diario_excel, iva_csv)")
    detalle: Optional[str] = Field(default="", max_length=255, description="Detalle del informe exportado")
# AUDITORIA-SCHEMAS-FIN
