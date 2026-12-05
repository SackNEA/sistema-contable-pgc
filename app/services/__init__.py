"""Servicios de dominio de Classic Apunte (Fase R3).

Reexporta todos los nombres que antes vivían en ``main.py`` para que
``main.<servicio>`` siga funcionando y para que el código heredado no cambie.
"""
from app.services.auditoria import _registrar_actividad
from app.services.ejercicios import _evaluar_variante, cargar_ejercicios
from app.services.demo import (
    ASIENTOS_DEMO,
    ASIENTOS_DEMO_ONECLICK,
    DEMO_TTL_HORAS,
    DOMINIO_DEMO,
    EMPRESA_DEMO,
    NOMBRE_DEMO,
    NOMBRE_HOJA_DEMO,
    TERCEROS_DEMO,
    crear_hoja_demo,
    crear_sesion_demo,
    crear_terceros_demo,
    email_demo_aleatorio,
    limpiar_demos_antiguos,
)
from app.services.empresas import (
    _empresa_por_defecto_existente,
    _empresa_por_defecto_id,
    _exigir_rol_empresa,
    _filtro_empresa_id,
)
from app.services.facturas import (
    TIPOS_IVA_PERMITIDOS,
    _asientos_anuladores_hoja,
    _calcular_hash_verifactu,
    _serializar_factura,
    _validar_fecha_factura,
    _validar_y_resolver_factura,
)
from app.services.guias import (
    cargar_guias,
    limpiar_cache_guias,
    obtener_guias,
    ruta_guias_por_defecto,
)
from app.services.hojas import (
    MENSAJES,
    _alta_hoja,
    _asiento_db,
    _cargar_hoja,
    _descuadrados,
    _firma_modelo,
    _firma_orm,
    _nombre_copia,
    _reescribir_hoja,
    _resumen,
    _serializar_hoja,
    _siguiente_id_hoja,
    _totales,
    _validar_anulaciones,
)
from app.services.inmovilizado import _calcular_cuadro_amortizacion, _serializar_activo
from app.services.terceros import _generar_siguiente_subcuenta_tercero, _serializar_tercero
from app.services.util import _iso

__all__ = [
    "_iso",
    "_totales",
    "_descuadrados",
    "_firma_modelo",
    "_firma_orm",
    "_asiento_db",
    "_cargar_hoja",
    "_validar_anulaciones",
    "_alta_hoja",
    "_reescribir_hoja",
    "_siguiente_id_hoja",
    "_nombre_copia",
    "_resumen",
    "_serializar_hoja",
    "MENSAJES",
    "_generar_siguiente_subcuenta_tercero",
    "_serializar_tercero",
    "TIPOS_IVA_PERMITIDOS",
    "_validar_fecha_factura",
    "_validar_y_resolver_factura",
    "_asientos_anuladores_hoja",
    "_calcular_hash_verifactu",
    "_serializar_factura",
    "_calcular_cuadro_amortizacion",
    "_serializar_activo",
    "cargar_ejercicios",
    "cargar_guias",
    "obtener_guias",
    "ruta_guias_por_defecto",
    "limpiar_cache_guias",
    "_evaluar_variante",
    "_registrar_actividad",
    "_exigir_rol_empresa",
    "_empresa_por_defecto_id",
    "_empresa_por_defecto_existente",
    "_filtro_empresa_id",
    "ASIENTOS_DEMO",
    "ASIENTOS_DEMO_ONECLICK",
    "DEMO_TTL_HORAS",
    "DOMINIO_DEMO",
    "EMPRESA_DEMO",
    "NOMBRE_DEMO",
    "NOMBRE_HOJA_DEMO",
    "TERCEROS_DEMO",
    "crear_hoja_demo",
    "crear_sesion_demo",
    "crear_terceros_demo",
    "email_demo_aleatorio",
    "limpiar_demos_antiguos",
]
