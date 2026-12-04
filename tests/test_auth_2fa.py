"""Pruebas de autenticación en dos factores (2FA TOTP) - Fase 7 Parte 5."""
import time
import pytest
import main


@pytest.fixture(autouse=True)
def _desactivar_mock_auth():
    """Desactiva el mock automático de conftest para usar los tokens JWT y contraseñas reales."""
    orig = main.app.dependency_overrides.pop(main.get_usuario_actual, None)
    yield
    if orig:
        main.app.dependency_overrides[main.get_usuario_actual] = orig


def _obtener_token_usuario(client, email="user_2fa@example.com", password="Password123!"):
    client.post("/auth/registro", json={"email": email, "password": password, "nombre": "Usuario 2FA"})
    r_login = client.post("/auth/login", json={"email": email, "password": password})
    return r_login.json()["access_token"]


def test_configurar_2fa_genera_secreto_y_url(client, Sesion):
    token = _obtener_token_usuario(client, email="u_cfg@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    r = client.get("/auth/2fa/configurar", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert len(data["secret"]) >= 16
    assert "otpauth://totp/" in data["otpauthUrl"]
    assert "u_cfg%40example.com" in data["otpauthUrl"]

    with Sesion() as s:
        u = s.scalar(main.select(main.UsuarioDB).where(main.UsuarioDB.email == "u_cfg@example.com"))
        assert u.totp_secret == data["secret"]
        assert u.totp_activo is False


def test_activar_2fa_con_codigo_valido(client, Sesion):
    token = _obtener_token_usuario(client, email="u_act@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    r_cfg = client.get("/auth/2fa/configurar", headers=headers)
    secret = r_cfg.json()["secret"]

    # Calcular el código válido actual con la función del backend
    intervalo = int(time.time() // 30)
    codigo_valido = main._calcular_totp(secret, intervalo)

    # Activar con código correcto
    r_act = client.post("/auth/2fa/activar", json={"codigo": codigo_valido}, headers=headers)
    assert r_act.status_code == 200
    assert r_act.json()["activo"] is True

    with Sesion() as s:
        u = s.scalar(main.select(main.UsuarioDB).where(main.UsuarioDB.email == "u_act@example.com"))
        assert u.totp_activo is True


def test_activar_2fa_con_codigo_invalido_falla(client):
    token = _obtener_token_usuario(client, email="u_err@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    client.get("/auth/2fa/configurar", headers=headers)

    # Código incorrecto
    r_bad = client.post("/auth/2fa/activar", json={"codigo": "000000"}, headers=headers)
    assert r_bad.status_code == 400
    assert "incorrecto o expirado" in r_bad.json()["detail"]


def test_login_con_2fa_activo_exige_codigo_y_valida(client):
    email = "u_login_2fa@example.com"
    pwd = "Password123!"
    token = _obtener_token_usuario(client, email=email, password=pwd)
    headers = {"Authorization": f"Bearer {token}"}

    r_cfg = client.get("/auth/2fa/configurar", headers=headers)
    secret = r_cfg.json()["secret"]
    intervalo = int(time.time() // 30)
    codigo = main._calcular_totp(secret, intervalo)
    client.post("/auth/2fa/activar", json={"codigo": codigo}, headers=headers)

    # 1. Login sin código 2FA responde 403 (2FA requerido)
    r_sin_2fa = client.post("/auth/login", json={"email": email, "password": pwd})
    assert r_sin_2fa.status_code == 403
    assert "2FA_REQUERIDO" in r_sin_2fa.json()["detail"]

    # 2. Login con código 2FA erróneo responde 401
    r_bad_2fa = client.post("/auth/login", json={"email": email, "password": pwd, "codigo2fa": "999999"})
    assert r_bad_2fa.status_code == 401
    assert "Código 2FA incorrecto" in r_bad_2fa.json()["detail"]

    # 3. Login con código 2FA correcto responde 200 con JWT
    codigo_actual = main._calcular_totp(secret, int(time.time() // 30))
    r_ok = client.post("/auth/login", json={"email": email, "password": pwd, "codigo2fa": codigo_actual})
    assert r_ok.status_code == 200
    assert "access_token" in r_ok.json()


def test_desactivar_2fa(client, Sesion):
    email = "u_des@example.com"
    pwd = "Password123!"
    token = _obtener_token_usuario(client, email=email, password=pwd)
    headers = {"Authorization": f"Bearer {token}"}

    r_cfg = client.get("/auth/2fa/configurar", headers=headers)
    secret = r_cfg.json()["secret"]
    codigo = main._calcular_totp(secret, int(time.time() // 30))
    client.post("/auth/2fa/activar", json={"codigo": codigo}, headers=headers)

    # Desactivar con contraseña y código actual
    codigo_des = main._calcular_totp(secret, int(time.time() // 30))
    r_des = client.post("/auth/2fa/desactivar", json={"password": pwd, "codigo": codigo_des}, headers=headers)
    assert r_des.status_code == 200
    assert r_des.json()["activo"] is False

    with Sesion() as s:
        u = s.scalar(main.select(main.UsuarioDB).where(main.UsuarioDB.email == email))
        assert u.totp_activo is False
        assert u.totp_secret is None

    # El siguiente login ya no exige código 2FA
    r_login = client.post("/auth/login", json={"email": email, "password": pwd})
    assert r_login.status_code == 200


def test_perfil_refleja_totp_activo(client):
    email = "u_me@example.com"
    pwd = "Password123!"
    token = _obtener_token_usuario(client, email=email, password=pwd)
    headers = {"Authorization": f"Bearer {token}"}

    # Inicialmente falso
    r_me1 = client.get("/auth/me", headers=headers)
    assert r_me1.json()["totpActivo"] is False

    # Activar 2FA
    r_cfg = client.get("/auth/2fa/configurar", headers=headers)
    secret = r_cfg.json()["secret"]
    codigo = main._calcular_totp(secret, int(time.time() // 30))
    client.post("/auth/2fa/activar", json={"codigo": codigo}, headers=headers)

    # Ahora verdadero
    r_me2 = client.get("/auth/me", headers=headers)
    assert r_me2.json()["totpActivo"] is True