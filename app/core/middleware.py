"""Middlewares de seguridad transversales (Fase R6, A2/A3).

``LimiteCuerpoMiddleware`` evita que una petición gigante agote la memoria del
proceso. ``CABECERAS_SEGURIDAD`` y ``CSP_REPORT_ONLY`` se aplican desde
``app.main`` a todas las respuestas.
"""
from __future__ import annotations

import json

from app.core.config import es_produccion

# 5 MB: holgura suficiente para una hoja contable grande sin permitir abusos.
MAX_BODY_BYTES = 5 * 1024 * 1024

CABECERAS_SEGURIDAD = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
}

# La PWA usa scripts y estilos inline, Tailwind Play CDN, Chart.js, Font Awesome
# y Google Fonts. La política se envía en modo Report-Only para observar
# violaciones sin romper la aplicación mientras se migra a ficheros externos.
CSP_REPORT_ONLY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval' "
    "https://cdn.tailwindcss.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com "
    "https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; "
    "font-src 'self' data: https://fonts.gstatic.com https://cdnjs.cloudflare.com; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' https:; "
    "worker-src 'self' blob:; "
    "manifest-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


class _CuerpoDemasiadoGrande(Exception):
    """Se lanza al superar el límite mientras se lee el cuerpo por streaming."""


class LimiteCuerpoMiddleware:
    """Middleware ASGI puro que responde 413 si el cuerpo supera ``max_bytes``."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app = app
        self.max_bytes = max(1, int(max_bytes))

    async def _respuesta_413(self, send) -> None:
        cuerpo = json.dumps(
            {"detail": "La petición es demasiado grande."}
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(cuerpo)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": cuerpo})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        cabeceras = {clave.lower(): valor for clave, valor in scope.get("headers", [])}
        content_length = cabeceras.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    await self._respuesta_413(send)
                    return
            except (TypeError, ValueError):
                pass

        total = 0
        respuesta_iniciada = False

        async def receive_limitado():
            nonlocal total
            mensaje = await receive()
            if mensaje.get("type") == "http.request":
                total += len(mensaje.get("body", b""))
                if total > self.max_bytes:
                    raise _CuerpoDemasiadoGrande()
            return mensaje

        async def send_limitado(mensaje):
            nonlocal respuesta_iniciada
            if mensaje.get("type") == "http.response.start":
                respuesta_iniciada = True
            await send(mensaje)

        try:
            await self.app(scope, receive_limitado, send_limitado)
        except _CuerpoDemasiadoGrande:
            if not respuesta_iniciada:
                await self._respuesta_413(send)


def aplicar_cabeceras_seguridad(response) -> None:
    """Añade cabeceras defensivas sin sobrescribir valores ya definidos."""
    for nombre, valor in CABECERAS_SEGURIDAD.items():
        response.headers.setdefault(nombre, valor)
    response.headers.setdefault("Content-Security-Policy-Report-Only", CSP_REPORT_ONLY)
    if es_produccion():
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
