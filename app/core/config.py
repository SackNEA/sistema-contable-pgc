"""Configuración de entorno y rutas base de Classic Apunte.

La Fase R1 extrajo aquí la lectura de variables que antes vivía en ``main.py``.
La Fase R5 añade ``BASE_DIR`` y las rutas de los recursos que se movieron a
``frontend/`` y ``data/``. La Fase R6 añade los interruptores de seguridad:
detección de producción/Render, modo de recuperación de contraseña y ajustes
del asistente de IA.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Raíz del proyecto: app/core/config.py -> core -> app -> raíz.
BASE_DIR: Path = Path(__file__).resolve().parents[2]
FRONTEND_DIR: Path = BASE_DIR / "frontend"
DATA_DIR: Path = BASE_DIR / "data"

# Se carga una sola vez, antes de leer cualquier variable. No pisa variables
# ya definidas en el entorno (comportamiento estándar de python-dotenv).
load_dotenv()

ENVIRONMENT: str = os.environ.get("ENVIRONMENT", "development").lower()


def es_produccion() -> bool:
    """True si la app corre en producción o en Render.

    Se evalúa dinámicamente para que los tests y los cambios de entorno en
    caliente (``monkeypatch.setenv``) se comporten de forma fail-closed.
    """
    entorno = os.environ.get("ENVIRONMENT", "development").strip().lower()
    render = os.environ.get("RENDER", "").strip().lower() in ("1", "true", "yes", "on")
    return entorno == "production" or render


ES_PRODUCCION: bool = es_produccion()

# Por defecto la base SQLite vive en la raíz del proyecto, no en el CWD actual:
# así ``py scripts/crear_admin.py`` y ``uvicorn main:app`` usan el mismo archivo.
DATABASE_URL: str = os.environ.get(
    "DATABASE_URL",
    f"sqlite:///{(BASE_DIR / 'classic_apunte.db').as_posix()}",
)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

ALLOWED_ORIGINS_RAW: str = os.environ.get("ALLOWED_ORIGINS", "*")
if ALLOWED_ORIGINS_RAW.strip() == "*":
    ALLOWED_ORIGINS: list[str] = ["*"]
else:
    ALLOWED_ORIGINS = [
        origen.strip() for origen in ALLOWED_ORIGINS_RAW.split(",") if origen.strip()
    ]


def modo_recuperacion_password() -> str:
    """Modo explícito de recuperación de contraseña: ``dev`` o ``email``.

    - ``dev``: devuelve ``dev_token`` en la respuesta para poder probar el flujo
      sin servidor de correo. Nunca se activa en producción/Render.
    - ``email``: no expone el token; queda pendiente de conectar el proveedor de
      correo. Es el modo forzado en producción.
    """
    por_defecto = "email" if es_produccion() else "dev"
    modo = os.environ.get("PASSWORD_RESET_MODE", por_defecto).strip().lower()
    if modo not in ("dev", "email"):
        modo = por_defecto
    if es_produccion() and modo == "dev":
        return "email"
    return modo


# Modo Demo (acceso en 1 clic sin registro).
def modo_demo_enabled() -> bool:
    """True si el Modo Demo de acceso en 1 clic está habilitado.

    Se evalúa dinámicamente (como ``es_produccion``) para que los tests y los
    cambios de entorno en caliente (``monkeypatch.setenv``) surtan efecto de
    inmediato. Con ``DEMO_MODE_ENABLED=false`` el endpoint ``POST /auth/demo``
    responde 403 y la aplicación no ofrece el acceso de 1 clic.
    """
    valor = os.environ.get("DEMO_MODE_ENABLED", "true").strip().lower()
    return valor not in ("0", "false", "no", "off")


def demo_ia_limite_dia() -> int:
    """Propuestas de IA por día permitidas a las cuentas del Modo Demo.

    ``0`` desactiva el asistente de IA para el Modo Demo. El valor se lee del
    entorno en cada llamada para poder ajustarlo sin reiniciar la aplicación.
    """
    try:
        limite = int(os.environ.get("DEMO_IA_LIMITE_DIA", "3"))
    except ValueError:
        return 3
    return max(0, limite)


# Asistente de IA (Groq): modelo y timeout configurables por entorno.
GROQ_MODEL: str = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
try:
    GROQ_TIMEOUT_SEGUNDOS: float = float(os.environ.get("GROQ_TIMEOUT", "30"))
except ValueError:
    GROQ_TIMEOUT_SEGUNDOS = 30.0
