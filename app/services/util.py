"""Utilidades de serialización compartidas por los servicios (Fase R3)."""
from datetime import datetime


def _iso(dt: datetime) -> str:
    return dt.isoformat() + "Z"
