"""Seguridad transversal: hashing de contraseñas, JWT y rate limiting.

Extraído de ``main.py`` en la Fase R1. La Fase R6 añade el hashing de tokens de
recuperación, limitadores específicos (reset de contraseña y asistente de IA) y
el comportamiento fail-closed de ``SECRET_KEY`` en producción/Render.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import time
from threading import Lock

from argon2 import PasswordHasher
from fastapi.security import HTTPBearer

from app.core.config import es_produccion

_DEV_SECRET_KEY = secrets.token_hex(32)


def _get_active_secret_key() -> str:
    sec = os.environ.get("SECRET_KEY", "")
    if sec and len(sec) >= 32:
        return sec
    if es_produccion():
        raise RuntimeError(
            "Configuración no segura: SECRET_KEY debe estar configurada y tener al menos 32 caracteres en producción/Render."
        )
    return _DEV_SECRET_KEY


def _get_token_minutos() -> int:
    try:
        return int(os.environ.get("TOKEN_MINUTOS", "60"))
    except ValueError:
        return 60


def hash_reset_token(token: str) -> str:
    """Hash SHA-256 del token de recuperación. En BD nunca se guarda el token crudo."""
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


class LoginRateLimiter:
    """Protección contra fuerza bruta en memoria: 5 fallos por (email + IP) en 15 minutos.

    ``max_claves`` acota la memoria del diccionario. Antes de admitir una clave
    nueva se eliminan los contadores caducados y, si aun así se alcanza el
    límite, se descartan las claves más antiguas. Sin esta cota, un atacante
    podía inflar el diccionario con infinitos emails/IP y agotar la RAM.
    """

    def __init__(
        self,
        max_attempts: int = 5,
        window_seconds: int = 900,
        max_claves: int = 10_000,
    ):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_claves = max(1, int(max_claves))
        self._lock = Lock()
        self._attempts: dict[tuple[str, str], list[float]] = {}

    def _purgar_caducadas(self, now: float) -> None:
        for clave in list(self._attempts):
            vigentes = [
                t for t in self._attempts[clave] if now - t < self.window_seconds
            ]
            if vigentes:
                self._attempts[clave] = vigentes
            else:
                self._attempts.pop(clave, None)

    def _hacer_sitio(self, now: float) -> None:
        if len(self._attempts) < self.max_claves:
            return
        self._purgar_caducadas(now)
        while len(self._attempts) >= self.max_claves:
            self._attempts.pop(next(iter(self._attempts)))

    def is_blocked(self, email: str, ip: str) -> tuple[bool, int]:
        now = time.time()
        key = (email.strip().lower(), ip.strip())
        with self._lock:
            attempts = self._attempts.get(key, [])
            valid_attempts = [t for t in attempts if now - t < self.window_seconds]
            self._attempts[key] = valid_attempts
            if len(valid_attempts) >= self.max_attempts:
                oldest = valid_attempts[0]
                retry_after = int(self.window_seconds - (now - oldest)) + 1
                return True, max(1, retry_after)
            return False, 0

    def record_failure(self, email: str, ip: str) -> None:
        now = time.time()
        key = (email.strip().lower(), ip.strip())
        with self._lock:
            if key not in self._attempts:
                self._hacer_sitio(now)
            attempts = self._attempts.get(key, [])
            valid_attempts = [t for t in attempts if now - t < self.window_seconds]
            valid_attempts.append(now)
            self._attempts[key] = valid_attempts

    def record_success(self, email: str, ip: str) -> None:
        key = (email.strip().lower(), ip.strip())
        with self._lock:
            self._attempts.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()


class IARateLimiter:
    """Límites del asistente educativo: peticiones por minuto y cuota diaria por usuario.

    ``max_claves`` limita cuántos usuarios se recuerdan a la vez. Las cuotas
    caducan a las 24 h, por lo que las claves sin actividad reciente se
    descartan para que el diccionario no crezca sin límite.
    """

    def __init__(self, por_minuto: int = 10, por_dia: int = 50, max_claves: int = 10_000):
        self.por_minuto = por_minuto
        self.por_dia = por_dia
        self.max_claves = max(1, int(max_claves))
        self._lock = Lock()
        self._eventos: dict[int, list[float]] = {}

    def _hacer_sitio(self, ahora: float) -> None:
        if len(self._eventos) < self.max_claves:
            return
        for uid in list(self._eventos):
            vigentes = [t for t in self._eventos[uid] if ahora - t < 86400]
            if vigentes:
                self._eventos[uid] = vigentes
            else:
                self._eventos.pop(uid, None)
        while len(self._eventos) >= self.max_claves:
            self._eventos.pop(next(iter(self._eventos)))

    def consumir(self, usuario_id: int) -> tuple[bool, str]:
        ahora = time.time()
        with self._lock:
            if usuario_id not in self._eventos:
                self._hacer_sitio(ahora)
            eventos = [t for t in self._eventos.get(usuario_id, []) if ahora - t < 86400]
            ultimo_minuto = [t for t in eventos if ahora - t < 60]
            if len(ultimo_minuto) >= self.por_minuto:
                return (
                    False,
                    "Has alcanzado el límite de peticiones por minuto. Inténtalo de nuevo en un minuto.",
                )
            if len(eventos) >= self.por_dia:
                return (
                    False,
                    "Has alcanzado la cuota diaria educativa del asistente. Inténtalo mañana.",
                )
            eventos.append(ahora)
            self._eventos[usuario_id] = eventos
            return True, ""

    def clear(self) -> None:
        with self._lock:
            self._eventos.clear()


ph = PasswordHasher()
DUMMY_PASSWORD_HASH = ph.hash("timing_attack_mitigation_secret_value_12345")

login_rate_limiter = LoginRateLimiter(max_attempts=5, window_seconds=900)
# 5 registros por email+IP cada 15 minutos: frena la creación masiva de cuentas.
registro_rate_limiter = LoginRateLimiter(max_attempts=5, window_seconds=900)
# 3 solicitudes de enlace por email+IP cada 15 minutos.
password_reset_rate_limiter = LoginRateLimiter(max_attempts=3, window_seconds=900)
# 10 intentos de canje por IP cada 15 minutos.
password_reset_confirm_rate_limiter = LoginRateLimiter(max_attempts=10, window_seconds=900)
# 10 peticiones/minuto y 50/día por usuario en el asistente de IA.
ia_rate_limiter = IARateLimiter(por_minuto=10, por_dia=50)
auth_bearer_scheme = HTTPBearer(auto_error=False)
