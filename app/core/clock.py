"""Reloj de la aplicación.

Todos los módulos deben llamar a ``clock._ahora()`` (lookup en el módulo, no
``from ... import _ahora``) para que los tests puedan sustituir el reloj con
``monkeypatch.setattr``.
"""
from __future__ import annotations

from datetime import datetime, timezone


def _ahora() -> datetime:
    """UTC sin zona horaria para persistencia coherente."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
