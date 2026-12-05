"""Envío opcional de correo de recuperación de contraseña.

El envío es **opcional**: la aplicación funciona igual sin proveedor de correo
configurado. Cuando ``PASSWORD_RESET_MODE=email`` se intenta entregar el
enlace de recuperación por uno de estos dos proveedores:

- **Resend** (API HTTP): ``RESEND_API_KEY`` + ``EMAIL_FROM``.
- **SMTP** (correo saliente): ``SMTP_HOST``, ``SMTP_PORT``, ``SMTP_USER``,
  ``SMTP_PASSWORD`` y ``EMAIL_FROM``.

Si no hay proveedor configurado, el envío falla de forma **segura**: se
devuelve ``False``, se escribe un aviso genérico en el log y la respuesta de la
API sigue siendo la misma para todos los usuarios (anti-enumeración de
correos). **Nunca** se registra el token de recuperación, ni el enlace que lo
contiene, ni la clave del proveedor.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Optional
from urllib.parse import quote

import httpx

logger = logging.getLogger("classic_apunte")

URL_RESEND = "https://api.resend.com/emails"
ASUNTO_RECUPERACION = "Recupera tu contraseña - Sistema Contable PGC"
TIEMPO_MAXIMO_ENVIO = 10  # segundos


def _entorno(nombre: str) -> str:
    """Valor de una variable de entorno sin espacios sobrantes."""
    return (os.environ.get(nombre) or "").strip()


def proveedor_email_configurado() -> Optional[str]:
    """Nombre del proveedor disponible: ``"resend"``, ``"smtp"`` o ``None``.

    Se lee del entorno en cada llamada para poder cambiar la configuración sin
    reiniciar la aplicación (y para que las pruebas puedan simularla).
    """
    if _entorno("RESEND_API_KEY"):
        return "resend"
    if _entorno("SMTP_HOST"):
        return "smtp"
    return None


def base_publica() -> str:
    """URL pública de la aplicación, usada para construir el enlace."""
    return (_entorno("APP_BASE_URL") or "http://localhost:8000").rstrip("/")


def construir_enlace_recuperacion(token: str) -> str:
    """Enlace de un solo uso para restablecer la contraseña.

    El token viaja en la consulta de la URL (``?restablecer=...``), que es el
    formato habitual de este tipo de enlaces. El enlace **no** se registra en
    ningún log.
    """
    return f"{base_publica()}/?restablecer={quote(token, safe='')}"


def _cuerpo_texto(enlace: str) -> str:
    return (
        "Sistema Contable PGC - Recuperación de contraseña\n\n"
        "Hemos recibido una solicitud para restablecer la contraseña de tu "
        "cuenta. Pulsa el enlace siguiente (caduca en 15 minutos):\n\n"
        f"{enlace}\n\n"
        "Si no has solicitado este cambio, puedes ignorar este mensaje: tu "
        "contraseña seguirá siendo la misma."
    )


def _cuerpo_html(enlace: str) -> str:
    return (
        "<div style=\"font-family:system-ui,Arial,sans-serif;color:#1f2937\">"
        "<h2 style=\"margin:0 0 12px\">Sistema Contable PGC</h2>"
        "<p>Hemos recibido una solicitud para restablecer la contraseña de tu "
        "cuenta.</p>"
        f"<p><a href=\"{enlace}\" "
        "style=\"display:inline-block;padding:10px 18px;border-radius:8px;"
        "background:#2563eb;color:#ffffff;text-decoration:none\">"
        "Restablecer mi contraseña</a></p>"
        "<p style=\"font-size:13px;color:#6b7280\">El enlace caduca en 15 "
        "minutos. Si no has solicitado este cambio, ignora este mensaje.</p>"
        "</div>"
    )


def _enviar_resend(destinatario: str, asunto: str, texto: str, html: str) -> bool:
    """Envía el correo con la API de Resend."""
    clave = _entorno("RESEND_API_KEY")
    remitente = _entorno("EMAIL_FROM")
    if not clave or not remitente:
        logger.warning(
            "Resend no está configurado: falta RESEND_API_KEY o EMAIL_FROM."
        )
        return False

    cuerpo = {
        "from": remitente,
        "to": [destinatario],
        "subject": asunto,
        "html": html,
        "text": texto,
    }
    try:
        respuesta = httpx.post(
            URL_RESEND,
            json=cuerpo,
            headers={"Authorization": f"Bearer {clave}"},
            timeout=TIEMPO_MAXIMO_ENVIO,
        )
    except Exception:
        logger.warning("No se pudo enviar el correo de recuperación (Resend).", exc_info=True)
        return False

    if respuesta.status_code >= 300:
        logger.warning(
            "El proveedor de correo (Resend) respondió con un error HTTP %s.",
            respuesta.status_code,
        )
        return False
    return True


def _enviar_smtp(destinatario: str, asunto: str, texto: str, html: str) -> bool:
    """Envía el correo con un servidor SMTP."""
    host = _entorno("SMTP_HOST")
    remitente = _entorno("EMAIL_FROM")
    if not host or not remitente:
        logger.warning("SMTP no está configurado: falta SMTP_HOST o EMAIL_FROM.")
        return False

    try:
        puerto = int(_entorno("SMTP_PORT") or "587")
    except ValueError:
        puerto = 587

    usuario = _entorno("SMTP_USER")
    clave = _entorno("SMTP_PASSWORD")
    contexto = ssl.create_default_context()

    mensaje = EmailMessage()
    mensaje["From"] = remitente
    mensaje["To"] = destinatario
    mensaje["Subject"] = asunto
    mensaje.set_content(texto)
    mensaje.add_alternative(html, subtype="html")

    try:
        with smtplib.SMTP(host, puerto, timeout=TIEMPO_MAXIMO_ENVIO) as servidor:
            servidor.ehlo()
            servidor.starttls(context=contexto)
            servidor.ehlo()
            if usuario:
                servidor.login(usuario, clave)
            servidor.send_message(mensaje)
    except Exception:
        logger.warning("No se pudo enviar el correo de recuperación (SMTP).", exc_info=True)
        return False
    return True


def enviar_email_recuperacion(destinatario: str, enlace: str) -> bool:
    """Envía el correo de recuperación. Devuelve ``True`` si se entregó.

    Es la función que usa el router de autenticación cuando
    ``PASSWORD_RESET_MODE=email``. Si no hay proveedor configurado devuelve
    ``False`` sin lanzar excepciones: la API nunca debe caerse por un problema
    de correo, y el token nunca se expone al cliente en ese modo.
    """
    if not destinatario or not enlace:
        return False

    proveedor = proveedor_email_configurado()
    if proveedor is None:
        logger.warning(
            "No hay proveedor de correo configurado (RESEND_API_KEY o SMTP_HOST). "
            "El correo de recuperación no se ha enviado."
        )
        return False

    html = _cuerpo_html(enlace)
    texto = _cuerpo_texto(enlace)
    if proveedor == "resend":
        return _enviar_resend(destinatario, ASUNTO_RECUPERACION, texto, html)
    return _enviar_smtp(destinatario, ASUNTO_RECUPERACION, texto, html)
