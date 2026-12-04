"""
Tests para Fase 9 Parte 2: Recuperación y restablecimiento seguro de contraseñas.

Fase R6: el token se guarda hasheado (SHA-256) y nunca se registra en logs. En
modo ``dev`` la respuesta incluye ``dev_token`` para poder probar el flujo sin
servidor de correo; en producción/Render ese campo no se expone.
"""
from datetime import timedelta

import pytest

import main
from app.core.security import (
    hash_reset_token,
    password_reset_confirm_rate_limiter,
    password_reset_rate_limiter,
)
from main import UsuarioDB


@pytest.fixture(autouse=True)
def _limpiar_limitadores():
    password_reset_rate_limiter.clear()
    password_reset_confirm_rate_limiter.clear()
    yield
    password_reset_rate_limiter.clear()
    password_reset_confirm_rate_limiter.clear()


def test_flujo_completo_recuperar_y_cambiar_password(client, Sesion):
    """Solicita token, lo canjea por una nueva contraseña y verifica el login."""
    with Sesion() as s:
        u = UsuarioDB(
            id=70,
            email="olvidadizo@test.com",
            nombre="Usuario Despistado",
            password_hash=main.ph.hash("PasswordVieja1!"),
            rol="alumno",
            activo=True,
            creado_en=main._ahora(),
        )
        s.add(u)
        s.commit()

    # 1. Solicitar recuperación (respuesta estándar anti-enumeración + token dev)
    r_sol = client.post("/auth/recuperar-password", json={"email": "olvidadizo@test.com"})
    assert r_sol.status_code == 200
    assert "recibirás un enlace" in r_sol.json()["mensaje"]
    token = r_sol.json().get("dev_token")
    assert token is not None
    assert len(token) >= 20

    # 2. En BD solo queda el hash SHA-256, nunca el token en claro
    with Sesion() as s:
        usr = s.get(UsuarioDB, 70)
        assert usr.reset_token is not None
        assert usr.reset_token == hash_reset_token(token)
        assert usr.reset_token != token

    # 3. Canjear token por nueva contraseña
    r_res = client.post("/auth/restablecer-password", json={
        "token": token,
        "nuevaPassword": "PasswordNueva2@",
    })
    assert r_res.status_code == 200

    # 4. Verificar que el token ha quedado destruido (un solo uso)
    with Sesion() as s:
        usr = s.get(UsuarioDB, 70)
        assert usr.reset_token is None

    # 5. Iniciar sesión con la nueva contraseña
    r_login = client.post("/auth/login", json={
        "email": "olvidadizo@test.com",
        "password": "PasswordNueva2@",
    })
    assert r_login.status_code == 200
    assert "access_token" in r_login.json()


def test_token_expirado_es_rechazado(client, Sesion):
    """Un token que ha superado el tiempo límite de 15 minutos debe ser denegado."""
    token_crudo = "token_demasiado_viejo_12345"
    with Sesion() as s:
        u = UsuarioDB(
            id=71,
            email="expirado@test.com",
            nombre="Usuario Tarde",
            password_hash=main.ph.hash("Password123!"),
            rol="alumno",
            activo=True,
            creado_en=main._ahora(),
            reset_token=hash_reset_token(token_crudo),
            reset_token_expira=main._ahora() - timedelta(minutes=5),  # Expiró hace 5 min
        )
        s.add(u)
        s.commit()

    r = client.post("/auth/restablecer-password", json={
        "token": token_crudo,
        "nuevaPassword": "IntentoPassword9!",
    })
    assert r.status_code == 400
    assert "no es válido o ha expirado" in r.json()["detail"]
