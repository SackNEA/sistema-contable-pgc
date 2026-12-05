"""Servicio de las guías prácticas del PGC (cómo hacer cada asiento).

Las guías viven en un fichero JSON estático (``data/guias_asientos.json``) que
se valida con los schemas de ``app.schemas.guias``. La ruta se resuelve a
partir de ``app.core.config.DATA_DIR`` (ruta absoluta calculada desde
``__file__``), así que el servicio funciona igual desde la raíz del repo, desde
``scripts/`` o desde los tests, sin depender del directorio de trabajo.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import List, Optional, Union

from pydantic import ValidationError

from app.core.config import DATA_DIR
from app.schemas.guias import GuiaAsientoOut

NOMBRE_ARCHIVO_GUIAS = "guias_asientos.json"

_cache: Optional[List[GuiaAsientoOut]] = None
_cache_ruta: Optional[Path] = None
_cache_mtime: Optional[int] = None
_lock = threading.Lock()


def ruta_guias_por_defecto() -> Path:
    """Ruta del JSON de guías.

    Prioriza la variable de entorno ``GUIAS_JSON`` (útil en tests y despliegues)
    y, si no está, cae en ``<raíz del proyecto>/data/guias_asientos.json``.
    """
    config = os.environ.get("GUIAS_JSON")
    if config:
        return Path(config)
    return DATA_DIR / NOMBRE_ARCHIVO_GUIAS


def cargar_guias(ruta: Union[str, Path]) -> List[GuiaAsientoOut]:
    """Lee y valida el fichero de guías.

    Lanza ``FileNotFoundError`` si no existe, ``ValueError`` si el JSON está
    mal formado, no es una lista, tiene ids repetidos o algún guide no cumple
    el schema (por ejemplo, un asiento de ejemplo descuadrado).
    """
    p = Path(ruta)
    if not p.is_file():
        raise FileNotFoundError(f"No se encontró el archivo de guías en '{ruta}'")

    try:
        with open(p, "r", encoding="utf-8") as f:
            datos = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"Error de sintaxis en el archivo JSON '{ruta}': {e}") from e

    if not isinstance(datos, list):
        raise ValueError(f"El archivo '{ruta}' debe contener una lista de guías")

    guias_validadas: List[GuiaAsientoOut] = []
    for idx, item in enumerate(datos):
        guia_id = item.get("id") if isinstance(item, dict) else idx + 1
        try:
            guias_validadas.append(GuiaAsientoOut.model_validate(item))
        except ValidationError as err:
            detalles = []
            for error in err.errors():
                loc = " -> ".join(str(x) for x in error["loc"])
                detalles.append(f"campo '{loc}': {error['msg']}")
            raise ValueError(
                f"Error en guía id={guia_id}: {'; '.join(detalles)}"
            ) from err

    if not guias_validadas:
        raise ValueError(f"El archivo '{ruta}' no contiene ninguna guía")

    ids = [g.id for g in guias_validadas]
    ids_repetidos = sorted(list({str(i) for i in ids if ids.count(i) > 1}))
    if ids_repetidos:
        raise ValueError(
            f"Hay guías con id repetido en el archivo: {', '.join(ids_repetidos)}"
        )

    return guias_validadas


def obtener_guias(ruta: Optional[Union[str, Path]] = None) -> List[GuiaAsientoOut]:
    """Devuelve las guías validadas, usando caché mientras el JSON no cambie.

    La caché se invalida sola si cambia el fichero (se compara el ``mtime``),
    de modo que recargar el servidor recoge las guías editadas sin reiniciar
    nada a mano.
    """
    global _cache, _cache_ruta, _cache_mtime

    p = Path(ruta) if ruta is not None else ruta_guias_por_defecto()

    with _lock:
        try:
            mtime = p.stat().st_mtime_ns
        except OSError:
            mtime = None

        if _cache is not None and _cache_ruta == p and _cache_mtime == mtime:
            return list(_cache)

        guias = cargar_guias(p)
        _cache = guias
        _cache_ruta = p
        _cache_mtime = mtime
        return list(guias)


def limpiar_cache_guias() -> None:
    """Vacía la caché de guías (tests)."""
    global _cache, _cache_ruta, _cache_mtime
    with _lock:
        _cache = None
        _cache_ruta = None
        _cache_mtime = None
