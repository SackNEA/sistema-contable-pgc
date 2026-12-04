"""Modelos ORM de Classic Apunte (Fase R2).

Reexporta todos los modelos en el mismo orden en que se definían en ``main.py``
para que ``main.<Modelo>`` siga funcionando y para que SQLAlchemy configure los
mappers una sola vez al importar el paquete.
"""
from app.models.contabilidad import AsientoDB, HojaDB, LineaDB
from app.models.ejercicios import EjercicioDB, SolucionLineaDB, SolucionVarianteDB
from app.models.empresas import EmpresaDB, EmpresaUsuarioDB, RegistroActividadDB
from app.models.facturas import FacturaDB
from app.models.operativa import (
    ActivoInmovilizadoDB,
    AsientoRecurrenteDB,
    PresupuestoPartidaDB,
    SubcuentaPersonalizadaDB,
)
from app.models.profesor import (
    GrupoClaseDB,
    InscripcionGrupoDB,
    IntentoEjercicioDB,
    TareaGrupoDB,
)
from app.models.seguridad import TokenRevocadoDB
from app.models.terceros import TerceroDB
from app.models.usuarios import UsuarioDB

__all__ = [
    "UsuarioDB",
    "HojaDB",
    "AsientoDB",
    "LineaDB",
    "EjercicioDB",
    "SolucionVarianteDB",
    "SolucionLineaDB",
    "TerceroDB",
    "FacturaDB",
    "ActivoInmovilizadoDB",
    "SubcuentaPersonalizadaDB",
    "AsientoRecurrenteDB",
    "PresupuestoPartidaDB",
    "EmpresaDB",
    "EmpresaUsuarioDB",
    "RegistroActividadDB",
    "GrupoClaseDB",
    "InscripcionGrupoDB",
    "IntentoEjercicioDB",
    "TareaGrupoDB",
    "TokenRevocadoDB",
]
