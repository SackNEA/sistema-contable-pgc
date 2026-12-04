"""Utilidades compartidas del contrato de API (Fase R0).

Las usan tanto ``tests/test_contrato_api.py`` como
``scripts/actualizar_snapshot.py`` para que la generación del snapshot y su
comprobación apliquen exactamente la misma normalización.

La normalización ignora deliberadamente ``operationId``, ``summary``,
``description`` y ``tags``: al mover endpoints a routers esos campos cambian
sin alterar el contrato que consume la PWA.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute

RUTAS_IGNORADAS = {
    "/openapi.json",
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
}

METODOS_HTTP = {"get", "post", "put", "delete", "patch", "head", "options", "trace"}


def _rutas_efectivas(app: FastAPI):
    """Expande los routers incluidos de forma perezosa (FastAPI >= 0.142).

    ``app.include_router()`` ya no aplana las rutas en ``app.routes``: deja un
    ``_IncludedRouter`` que las resuelve al enrutar. Para inspeccionar el contrato
    usamos ``effective_route_contexts()`` cuando está disponible y, si no, la
    propia ruta (FastAPI antiguo).
    """
    for ruta in app.routes:
        expandir = getattr(ruta, "effective_route_contexts", None)
        if callable(expandir):
            yield from expandir()
        else:
            yield ruta


def pares_ruta(app: FastAPI) -> list[list[str]]:
    """Devuelve los pares ``(MÉTODO, ruta)`` únicos y ordenados de la app."""
    pares: set[tuple[str, str]] = set()
    for ruta in _rutas_efectivas(app):
        ruta_real = getattr(ruta, "original_route", ruta)
        if not isinstance(ruta_real, APIRoute):
            continue
        path = getattr(ruta, "path", None) or ruta_real.path
        if path in RUTAS_IGNORADAS:
            continue
        for metodo in getattr(ruta, "methods", None) or ruta_real.methods or ():
            pares.add((metodo.upper(), path))
    return [list(par) for par in sorted(pares)]


def _schema_de_contenido(contenido: Any) -> Any:
    if not isinstance(contenido, dict):
        return None
    return contenido.get("application/json", {}).get("schema")


def _normalizar_operacion(operacion: dict) -> dict:
    respuestas = {}
    for codigo, respuesta in sorted(operacion.get("responses", {}).items()):
        respuestas[str(codigo)] = {
            "schema": _schema_de_contenido(respuesta.get("content")),
        }

    parametros = [
        {
            "name": parametro.get("name"),
            "in": parametro.get("in"),
            "required": bool(parametro.get("required")),
        }
        for parametro in operacion.get("parameters", [])
    ]

    cuerpo = operacion.get("requestBody")
    schema_cuerpo = None
    if isinstance(cuerpo, dict):
        schema_cuerpo = _schema_de_contenido(cuerpo.get("content"))

    return {
        "parameters": parametros,
        "requestBody": schema_cuerpo,
        "responses": respuestas,
    }


def normalizar_openapi(openapi: dict) -> dict:
    """Reduce el OpenAPI a lo que forma parte del contrato observable."""
    paths = {}
    for ruta, operaciones in sorted(openapi.get("paths", {}).items()):
        if ruta in RUTAS_IGNORADAS:
            continue
        paths[ruta] = {
            metodo: _normalizar_operacion(operacion)
            for metodo, operacion in sorted(operaciones.items())
            if metodo in METODOS_HTTP
        }

    return {
        "paths": paths,
        "schemas": openapi.get("components", {}).get("schemas", {}),
    }


def construir_contrato(app: FastAPI) -> dict:
    """Construye la representación completa que se guarda en los snapshots."""
    return {
        "rutas": pares_ruta(app),
        "openapi": normalizar_openapi(app.openapi()),
    }


def volcar_json(datos: Any) -> str:
    return json.dumps(datos, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def cargar_json(ruta: Path) -> Any:
    return json.loads(ruta.read_text(encoding="utf-8"))


def resumen_diferencias(esperado: dict, actual: dict) -> list[str]:
    """Mensajes legibles para localizar una rotura de contrato."""
    mensajes: list[str] = []

    paths_esperados = set(esperado.get("paths", {}))
    paths_actuales = set(actual.get("paths", {}))
    if paths_esperados - paths_actuales:
        mensajes.append(f"paths eliminados: {sorted(paths_esperados - paths_actuales)}")
    if paths_actuales - paths_esperados:
        mensajes.append(f"paths nuevos: {sorted(paths_actuales - paths_esperados)}")

    for ruta in sorted(paths_esperados & paths_actuales):
        metodos_esperados = set(esperado["paths"][ruta])
        metodos_actuales = set(actual["paths"][ruta])
        if metodos_esperados - metodos_actuales:
            mensajes.append(f"{ruta}: métodos eliminados {sorted(metodos_esperados - metodos_actuales)}")
        if metodos_actuales - metodos_esperados:
            mensajes.append(f"{ruta}: métodos nuevos {sorted(metodos_actuales - metodos_esperados)}")
        for metodo in sorted(metodos_esperados & metodos_actuales):
            if esperado["paths"][ruta][metodo] != actual["paths"][ruta][metodo]:
                mensajes.append(f"{ruta} [{metodo.upper()}]: parámetros, body o respuestas distintos")

    schemas_esperados = set(esperado.get("schemas", {}))
    schemas_actuales = set(actual.get("schemas", {}))
    if schemas_esperados - schemas_actuales:
        mensajes.append(f"schemas eliminados: {sorted(schemas_esperados - schemas_actuales)}")
    if schemas_actuales - schemas_esperados:
        mensajes.append(f"schemas nuevos: {sorted(schemas_actuales - schemas_esperados)}")
    for nombre in sorted(schemas_esperados & schemas_actuales):
        if esperado["schemas"][nombre] != actual["schemas"][nombre]:
            mensajes.append(f"schema '{nombre}' distinto")

    return mensajes or ["el contrato difiere en contenido no clasificado"]
