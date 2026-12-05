"""Tests del envío opcional de correo de recuperación de contraseña.

Se comprueban las dos rutas de envío (Resend y SMTP), el comportamiento seguro
cuando no hay proveedor configurado, que el token **nunca** aparece en los
logs y que la API no lo expone cuando ``PASSWORD_RESET_MODE=email``.
"""
from __future__ import annotations

import logging

import pytest

import app.services.email as modulo_email
from app.api.routers import auth as router_auth
from app.core.security import (
    hash_reset_token,
    password_reset_confirm_rate_limiter,
    password_reset_rate_limiter,
)
import main
from main import UsuarioDB

TOKEN_FICTICIO = "token-de-prueba-no-registrar-1234567890"
ENLACE_FICTICIO = f"https://contabilidad.ejemplo.es/?restablecer={TOKEN_FICTICIO}"


@pytest.fixture(autouse=True)
def _limpiar_limitadores():
    password_reset_rate_limiter.clear()
    password_reset_confirm_rate_limiter.clear()
    yield
    password_reset_rate_limiter.clear()
    password_reset_confirm_rate_limiter.clear()


@pytest.fixture(autouse=True)
def _sin_proveedor_por_defecto(monkeypatch):
    """Por defecto no hay ningún proveedor de correo configurado."""
    for variable in (
        "RESEND_API_KEY",
        "EMAIL_FROM",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASSWORD",
    ):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("APP_BASE_URL", "https://contabilidad.ejemplo.es")


class _RespuestaFalsa:
    status_code = 200


def test_envio_por_resend_incluye_el_enlace(monkeypatch):
    """Con RESEND_API_KEY el correo se envía a la API de Resend."""
    monkeypatch.setenv("RESEND_API_KEY", "re_clave_de_prueba")
    monkeypatch.setenv("EMAIL_FROM", "Sistema Contable <contabilidad@ejemplo.es>")

    llamadas = {}

    def _post_falso(url, json=None, headers=None, timeout=None):
        llamadas["url"] = url
        llamadas["json"] = json
        llamadas["headers"] = headers
        return _RespuestaFalsa()

    monkeypatch.setattr(modulo_email.httpx, "post", _post_falso)

    assert modulo_email.enviar_email_recuperacion("alumno@ejemplo.es", ENLACE_FICTICIO) is True
    assert llamadas["url"] == modulo_email.URL_RESEND
    assert llamadas["json"]["to"] == ["alumno@ejemplo.es"]
    assert llamadas["json"]["from"] == "Sistema Contable <contabilidad@ejemplo.es>"
    assert TOKEN_FICTICIO in llamadas["json"]["html"]
    assert TOKEN_FICTICIO in llamadas["json"]["text"]
    assert llamadas["headers"]["Authorization"] == "Bearer re_clave_de_prueba"


def test_envio_por_smtp_usa_el_servidor_configurado(monkeypatch):
    """Con SMTP_HOST el correo se entrega a través del servidor SMTP."""
    monkeypatch.setenv("SMTP_HOST", "smtp.ejemplo.es")
    monkeypatch.setenv("SMTP_PORT", "2525")
    monkeypatch.setenv("SMTP_USER", "usuario_smtp")
    monkeypatch.setenv("SMTP_PASSWORD", "clave_smtp")
    monkeypatch.setenv("EMAIL_FROM", "contabilidad@ejemplo.es")

    enviados = []

    class _SMTPFalso:
        def __init__(self, host, port, timeout=None):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def ehlo(self):
            return None

        def starttls(self, context=None):
            return None

        def login(self, usuario, clave):
            self.usuario = usuario

        def send_message(self, mensaje):
            enviados.append(mensaje)

    monkeypatch.setattr(modulo_email.smtplib, "SMTP", _SMTPFalso)

    assert modulo_email.enviar_email_recuperacion("alumno@ejemplo.es", ENLACE_FICTICIO) is True
    assert len(enviados) == 1
    mensaje = enviados[0]
    assert mensaje["To"] == "alumno@ejemplo.es"
    assert TOKEN_FICTICIO in mensaje.get_body(("html",)).get_content()


def test_sin_proveedor_no_falla_y_devuelve_falso():
    """Sin proveedor configurado el envío falla de forma segura (sin excepción)."""
    assert modulo_email.proveedor_email_configurado() is None
    assert modulo_email.enviar_email_recuperacion("alumno@ejemplo.es", ENLACE_FICTICIO) is False


def test_el_token_nunca_aparece_en_los_logs(monkeypatch, caplog):
    """Ni el token ni el enlace se escriben en el log."""
    monkeypatch.setenv("RESEND_API_KEY", "re_clave_de_prueba")
    monkeypatch.setenv("EMAIL_FROM", "contabilidad@ejemplo.es")
    monkeypatch.setattr(
        modulo_email.httpx, "post", lambda *args, **kwargs: _RespuestaFalsa()
    )

    with caplog.at_level(logging.DEBUG, logger="classic_apunte"):
        assert modulo_email.enviar_email_recuperacion(
            "alumno@ejemplo.es", ENLACE_FICTICIO
        ) is True

    for registro in caplog.records:
        assert TOKEN_FICTICIO not in registro.getMessage()


def test_endpoint_en_modo_email_envia_el_correo_y_no_expone_el_token(
    client, Sesion, monkeypatch
):
    """En modo email se envía el correo y la respuesta no contiene el token."""
    monkeypatch.setenv("PASSWORD_RESET_MODE", "email")

    enviados = {}

    def _enviar_falso(correo, enlace):
        enviados["correo"] = correo
        enviados["enlace"] = enlace
        return True

    monkeypatch.setattr(router_auth, "enviar_email_recuperacion", _enviar_falso)

    with Sesion() as s:
        s.add(
            UsuarioDB(
                id=91,
                email="recuperable@ejemplo.es",
                nombre="Alumno Recuperable",
                password_hash=main.ph.hash("PasswordRecup1!"),
                rol="alumno",
                activo=True,
                creado_en=main._ahora(),
            )
        )
        s.commit()

    r = client.post("/auth/recuperar-password", json={"email": "recuperable@ejemplo.es"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert "recibirás un enlace" in cuerpo["mensaje"]
    assert "dev_token" not in cuerpo
    assert TOKEN_FICTICIO not in str(cuerpo)

    assert enviados["correo"] == "recuperable@ejemplo.es"
    assert enviados["enlace"].startswith(
        "https://contabilidad.ejemplo.es/?restablecer="
    )

    # En la base de datos solo queda el hash del token.
    with Sesion() as s:
        usuario = s.get(UsuarioDB, 91)
        token = usuario.reset_token
    assert token is not None
    assert token == hash_reset_token(enviados["enlace"].split("restablecer=")[1])


def test_endpoint_en_modo_email_sin_proveedor_no_expone_el_token(
    client, Sesion, monkeypatch
):
    """Si no hay proveedor, la respuesta sigue siendo la misma y sin token."""
    monkeypatch.setenv("PASSWORD_RESET_MODE", "email")

    with Sesion() as s:
        s.add(
            UsuarioDB(
                id=92,
                email="sin_proveedor@ejemplo.es",
                nombre="Alumno Sin Proveedor",
                password_hash=main.ph.hash("PasswordRecup2!"),
                rol="alumno",
                activo=True,
                creado_en=main._ahora(),
            )
        )
        s.commit()

    r = client.post("/auth/recuperar-password", json={"email": "sin_proveedor@ejemplo.es"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert "recibirás un enlace" in cuerpo["mensaje"]
    assert "dev_token" not in cuerpo
