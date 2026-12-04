from datetime import datetime, timedelta, timezone
import jwt
import pytest
from fastapi.testclient import TestClient

import main

@pytest.fixture(autouse=True)
def _autenticacion_real(_usuario_autenticado):
    main.app.dependency_overrides.pop(main.get_usuario_actual, None)
    yield
    

@pytest.fixture(autouse=True)
def limpiar_rate_limiter():
    main.login_rate_limiter.clear()
    yield
    main.login_rate_limiter.clear()


def test_registro_exitoso(client):
    payload = {
        "email": "Alumno.Nuevo@Example.Com",
        "password": "password_segura_123",
        "nombre": "Estudiante Prueba",
    }
    r = client.post("/auth/registro", json=payload)
    assert r.status_code == 201
    data = r.json()
    assert data["id"] >= 1
    assert data["email"] == "alumno.nuevo@example.com"
    assert data["nombre"] == "Estudiante Prueba"
    assert data["rol"] == "alumno"
    assert "password" not in data
    assert "password_hash" not in data


def test_registro_duplicado_case_insensitive(client):
    payload1 = {"email": "duplicado@test.com", "password": "password_123"}
    payload2 = {"email": "DUPLICADO@TEST.COM", "password": "password_456"}

    r1 = client.post("/auth/registro", json=payload1)
    assert r1.status_code == 201

    r2 = client.post("/auth/registro", json=payload2)
    assert r2.status_code == 409
    assert "ya está registrado" in r2.json()["detail"]


def test_registro_email_invalido_y_password_corta(client):
    r_email = client.post("/auth/registro", json={"email": "no-es-un-email", "password": "password_123"})
    assert r_email.status_code == 422

    r_pass = client.post("/auth/registro", json={"email": "valido@test.com", "password": "123"})
    assert r_pass.status_code == 422


def test_login_exitoso_json_y_form(client):
    creds = {"email": "usuario.login@test.com", "password": "password_valida_123"}
    client.post("/auth/registro", json=creds)

    r_json = client.post("/auth/login", json=creds)
    assert r_json.status_code == 200
    data_json = r_json.json()
    assert "access_token" in data_json
    assert data_json["token_type"] == "bearer"
    assert data_json["expires_in"] == 60 * 60

    r_form = client.post(
        "/auth/login",
        data={"username": creds["email"], "password": creds["password"]},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r_form.status_code == 200
    assert "access_token" in r_form.json()


def test_login_incorrecto_mismo_mensaje(client):
    creds = {"email": "existe@test.com", "password": "password_valida_123"}
    client.post("/auth/registro", json=creds)

    r_pass = client.post("/auth/login", json={"email": "existe@test.com", "password": "password_erronea_999"})
    assert r_pass.status_code == 401
    assert r_pass.json()["detail"] == "Credenciales incorrectas"

    r_inexistente = client.post("/auth/login", json={"email": "noexiste@test.com", "password": "password_valida_123"})
    assert r_inexistente.status_code == 401
    assert r_inexistente.json()["detail"] == "Credenciales incorrectas"


def test_token_expirado_y_manipulado(client):
    creds = {"email": "token.test@test.com", "password": "password_valida_123"}
    client.post("/auth/registro", json=creds)
    token = client.post("/auth/login", json=creds).json()["access_token"]

    ahora = datetime.now(timezone.utc)
    token_expirado = jwt.encode(
        {
            "sub": "1",
            "email": creds["email"],
            "rol": "alumno",
            "iat": int((ahora - timedelta(days=2)).timestamp()),
            "exp": int((ahora - timedelta(days=1)).timestamp()),
        },
        main._get_active_secret_key(),
        algorithm="HS256",
    )
    r_exp = client.get("/auth/me", headers={"Authorization": f"Bearer {token_expirado}"})
    assert r_exp.status_code == 401
    assert "expirado" in r_exp.json()["detail"].lower()

    token_manipulado = token + "xyz"
    r_man = client.get("/auth/me", headers={"Authorization": f"Bearer {token_manipulado}"})
    assert r_man.status_code == 401
    assert "manipulado" in r_man.json()["detail"].lower() or "inválido" in r_man.json()["detail"].lower()


def test_auth_me_sin_token(client):
    r = client.get("/auth/me")
    assert r.status_code == 401
    assert "no proporcionado" in r.json()["detail"].lower()


def test_borrado_cuenta_rgpd(client):
    creds = {"email": "rgpd@test.com", "password": "password_secreta_123"}
    client.post("/auth/registro", json=creds)
    token = client.post("/auth/login", json=creds).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    r_me = client.get("/auth/me", headers=headers)
    assert r_me.status_code == 200

    r_del_mal = client.request("DELETE", "/auth/me", headers=headers, json={"password": "password_incorrecta"})
    assert r_del_mal.status_code == 401

    r_del_ok = client.request("DELETE", "/auth/me", headers=headers, json={"password": creds["password"]})
    assert r_del_ok.status_code == 200
    assert r_del_ok.json() == {"eliminada": True}

    r_me_borrado = client.get("/auth/me", headers=headers)
    assert r_me_borrado.status_code == 401


def test_bloqueo_fuerza_bruta_429(client):
    email = "fuerzabruta@test.com"
    for _ in range(5):
        r = client.post("/auth/login", json={"email": email, "password": "erronea"})
        assert r.status_code == 401

    r_bloqueado = client.post("/auth/login", json={"email": email, "password": "erronea"})
    assert r_bloqueado.status_code == 429
    assert "Retry-After" in r_bloqueado.headers
    assert int(r_bloqueado.headers["Retry-After"]) > 0


def test_startup_falla_en_produccion_sin_secret_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.example.com")
    monkeypatch.setenv("SECRET_KEY", "corta")

    with pytest.raises(RuntimeError) as exc_info:
        with TestClient(main.app):
            pass
    assert "SECRET_KEY" in str(exc_info.value)