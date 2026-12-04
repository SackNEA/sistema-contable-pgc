"""Contrato congelado de la API y la PWA antes del refactor (Fase R0).

Estos tests son la red de seguridad de las fases R1-R5: si una ruta, un
parámetro, un código de respuesta o un schema cambia sin querer, fallan aquí
antes de que lo note la PWA.

Cuando un cambio de contrato sea intencionado, regenerar los snapshots con:

    py -3 scripts/actualizar_snapshot.py

y revisar el diff de ``tests/contrato/`` antes de commitear.
"""
from __future__ import annotations

from pathlib import Path

import main
from contrato_utils import (
    cargar_json,
    normalizar_openapi,
    pares_ruta,
    resumen_diferencias,
)

DIR_CONTRATO = Path(__file__).resolve().parent / "contrato"


def _cargar_rutas_esperadas() -> set[tuple[str, str]]:
    return {
        (metodo, ruta)
        for metodo, ruta in cargar_json(DIR_CONTRATO / "rutas_snapshot.json")
    }


def test_contrato_de_rutas_no_cambia():
    """El conjunto de pares (método, ruta) debe ser exactamente el congelado."""
    esperadas = _cargar_rutas_esperadas()
    actuales = {(metodo, ruta) for metodo, ruta in pares_ruta(main.app)}

    eliminadas = sorted(esperadas - actuales)
    nuevas = sorted(actuales - esperadas)

    assert not eliminadas and not nuevas, (
        f"Rutas eliminadas: {eliminadas}\n"
        f"Rutas nuevas: {nuevas}\n"
        "Si el cambio es intencionado, regenera el snapshot y revisa el diff."
    )


def test_contrato_de_openapi_no_cambia():
    """Parámetros, cuerpos y respuestas de cada endpoint siguen igual."""
    esperado = cargar_json(DIR_CONTRATO / "openapi_snapshot.json")
    actual = normalizar_openapi(main.app.openapi())

    diferencias = resumen_diferencias(esperado, actual)
    assert actual == esperado, (
        "El contrato OpenAPI ha cambiado:\n- "
        + "\n- ".join(diferencias)
        + "\nSi el cambio es intencionado, regenera el snapshot y revisa el diff."
    )


def test_pagina_principal_sigue_sirviendose_en_la_raiz(client):
    """La PWA se sirve desde '/' sin caché y con su manifest enlazado."""
    respuesta = client.get("/")

    assert respuesta.status_code == 200
    assert "text/html" in respuesta.headers["content-type"]
    assert 'rel="manifest"' in respuesta.text
    assert respuesta.headers.get("cache-control") == "no-cache, must-revalidate"


def test_manifest_y_service_worker_siguen_en_la_raiz(client):
    """manifest.json y sw.js conservan URL, tipo MIME y datos clave."""
    manifest = client.get("/manifest.json")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    datos = manifest.json()
    assert datos["short_name"] == "Classic Apunte"
    assert datos["start_url"] == "/"
    assert datos["display"] == "standalone"

    service_worker = client.get("/sw.js")
    assert service_worker.status_code == 200
    assert "javascript" in service_worker.headers["content-type"]
    assert "CACHE_NAME" in service_worker.text


def test_rutas_especificas_no_las_captura_la_ruta_con_parametro(client):
    """Congela el orden de registro de rutas que compiten por el mismo prefijo."""
    siguiente = client.get("/terceros/siguiente-subcuenta", params={"tipo": "cliente"})
    assert siguiente.status_code == 200
    assert "siguiente" in siguiente.json()

    empresa_activa = client.get("/empresas/activa")
    assert empresa_activa.status_code == 400

    ejercicios = client.get("/ejercicios")
    assert ejercicios.status_code == 200
    assert isinstance(ejercicios.json(), list)


def test_login_mantiene_su_contrato(client):
    """Registro y login JSON siguen devolviendo el mismo formato de token."""
    credenciales = {
        "email": "contrato.api@example.com",
        "password": "PasswordContrato1!",
        "nombre": "Usuario Contrato",
    }

    registro = client.post("/auth/registro", json=credenciales)
    assert registro.status_code == 201

    login = client.post(
        "/auth/login",
        json={"email": credenciales["email"], "password": credenciales["password"]},
    )
    assert login.status_code == 200

    datos = login.json()
    assert set(datos) == {"access_token", "token_type", "expires_in"}
    assert datos["token_type"] == "bearer"
    assert datos["expires_in"] == 60 * 60
