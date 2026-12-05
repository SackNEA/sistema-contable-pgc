"""Fachada de compatibilidad de Classic Apunte (Fase R5).

La aplicación real vive en ``app/main.py``. Este módulo mantiene el entrypoint
``uvicorn main:app`` y reexporta los símbolos que usan los tests y scripts
heredados como ``main.<nombre>``.
"""
from __future__ import annotations

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    _empresa_id_de_cabecera,
    empresa_id_para_escritura,
    get_usuario_actual,
    get_usuario_opcional,
    validar_token_usuario,
)
from app.api.routers.auth import _calcular_totp, _generar_totp_secret, _verificar_totp
from app.core.clock import _ahora
from app.core.config import ALLOWED_ORIGINS, BASE_DIR, DATA_DIR, ENVIRONMENT, FRONTEND_DIR
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    _get_active_secret_key,
    _get_token_minutos,
    auth_bearer_scheme,
    demo_rate_limiter,
    hash_reset_token,
    ia_rate_limiter,
    login_rate_limiter,
    password_reset_confirm_rate_limiter,
    password_reset_rate_limiter,
    ph,
    registro_rate_limiter,
)
from app.db import Base, SessionLocal, _escritura, crear_motor, get_session, motor
from app.main import app, create_app, lifespan
from app.models import *  # noqa: F401,F403
from app.schemas import *  # noqa: F401,F403
from app.services import *  # noqa: F401,F403
