"""Pruebas de aislamiento multi-tenant, seguridad de credenciales y cabeceras CORS."""
import pytest
from sqlalchemy import func, select

import main


@pytest.fixture(autouse=True)
def _autenticacion_real(_usuario_autenticado):
    """Desactiva la sesión simulada por defecto y limpia el limitador de tasa."""
    main.app.dependency_overrides.pop(main.get_usuario_actual, None)
    main.login_rate_limiter.clear()
    yield
    main.login_rate_limiter.clear()


def headers_usuario(client, email, password="Password123!", nombre="Usuario"):
    """Registra, autentica y retorna las cabeceras Bearer para un usuario."""
    client.post("/auth/registro", json={"email": email, "password": password, "nombre": nombre})
    r = client.post("/auth/login", json={"email": email, "password": password})
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_endpoints_diario_exigen_token(client, crear_hoja, crear_asiento):
    """Sin token de autorización, todas las operaciones sobre el diario devuelven 401."""
    assert client.get("/estado").status_code == 401
    assert client.get("/hoja/1").status_code == 401
    assert client.put("/hoja/1", json=crear_hoja(1, "Hoja Sin Auth")).status_code == 401
    assert client.delete("/hoja/1").status_code == 401
    assert client.post("/asiento/1", json=crear_asiento(1)).status_code == 401


def test_token_manipulado_devuelve_401(client):
    """Un token adulterado no permite consultar el estado contable."""
    r = client.get("/estado", headers={"Authorization": "Bearer token.invalido.manipulado123"})
    assert r.status_code == 401
    assert "inválido" in r.json()["detail"].lower() or "manipulado" in r.json()["detail"].lower()


def test_aislamiento_usuario_b_no_ve_hoja_de_a(client, crear_hoja, crear_asiento):
    """El usuario B no puede ver, acceder, borrar ni alterar apuntes de la hoja del usuario A."""
    auth_a = headers_usuario(client, "propietario_a@test.com")
    auth_b = headers_usuario(client, "intruso_b@test.com")

    payload_a = crear_hoja(1, "Hoja A", [crear_asiento(1, concepto="Privado A")])
    r_put = client.put("/hoja/1", json=payload_a, headers=auth_a)
    assert r_put.status_code == 200

    assert client.get("/estado", headers=auth_b).json()["hojas"] == []
    assert client.get("/hoja/1", headers=auth_b).status_code == 404
    assert client.delete("/hoja/1", headers=auth_b).json() == {"eliminada": False}
    assert client.post("/asiento/1", json=crear_asiento(2), headers=auth_b).status_code == 404

    r_verificacion_a = client.get("/hoja/1", headers=auth_a)
    assert r_verificacion_a.status_code == 200
    assert r_verificacion_a.json()["nombre"] == "Hoja A"
    assert r_verificacion_a.json()["asientos"][0]["concepto"] == "Privado A"


def test_mismo_id_en_distintos_usuarios_sin_conflicto(client, crear_hoja, crear_asiento):
    """Usuarios distintos gestionan id=1 de manera independiente sin colisiones ni copias espurias."""
    auth_a = headers_usuario(client, "usuario_a_mismo_id@test.com")
    auth_b = headers_usuario(client, "usuario_b_mismo_id@test.com")

    r_a = client.put("/hoja/1", json=crear_hoja(1, "Diario de A", [crear_asiento(1, concepto="A")]), headers=auth_a)
    assert r_a.status_code == 200
    assert r_a.json()["resultado"] == "creada"

    r_b = client.put("/hoja/1", json=crear_hoja(1, "Diario de B", [crear_asiento(1, concepto="B")]), headers=auth_b)
    assert r_b.status_code == 200
    assert r_b.json()["resultado"] == "creada"

    assert client.get("/hoja/1", headers=auth_a).json()["nombre"] == "Diario de A"
    assert client.get("/hoja/1", headers=auth_b).json()["nombre"] == "Diario de B"

    r_b_edit = client.put(
        "/hoja/1",
        json=crear_hoja(1, "Diario de B Editado", [crear_asiento(1, concepto="B2")], version=1),
        headers=auth_b,
    )
    assert r_b_edit.status_code == 200
    assert r_b_edit.json()["resultado"] == "actualizada"
    assert r_b_edit.json()["copia"] is None
    assert client.get("/hoja/1", headers=auth_a).json()["version"] == 1


def test_put_de_usuario_b_no_modifica_hoja_de_a(client, crear_hoja, crear_asiento):
    """Un PUT emitido por B con id=1 no sobreescribe ni altera la hoja id=1 de A."""
    auth_a = headers_usuario(client, "titular_a@test.com")
    auth_b = headers_usuario(client, "externo_b@test.com")

    client.put("/hoja/1", json=crear_hoja(1, "Original A", [crear_asiento(1, concepto="Intacto")]), headers=auth_a)
    estado_a_previo = client.get("/hoja/1", headers=auth_a).json()

    client.put("/hoja/1", json=crear_hoja(1, "Intento B", [crear_asiento(1, concepto="Modificado")]), headers=auth_b)

    estado_a_posterior = client.get("/hoja/1", headers=auth_a).json()
    assert estado_a_posterior["nombre"] == estado_a_previo["nombre"]
    assert estado_a_posterior["asientos"][0]["concepto"] == "Intacto"
    assert estado_a_posterior["actualizadaEn"] == estado_a_previo["actualizadaEn"]


def test_borrar_cuenta_en_cascada_solo_afecta_a_sus_hojas(client, Sesion, crear_hoja, crear_asiento):
    """El borrado RGPD de A suprime sus hojas, asientos y líneas, manteniendo íntegros los de B."""
    email_a, pwd_a = "borrar_a@test.com", "PasswordA123!"
    email_b, pwd_b = "permanecer_b@test.com", "PasswordB123!"

    auth_a = headers_usuario(client, email_a, password=pwd_a)
    auth_b = headers_usuario(client, email_b, password=pwd_b)

    client.put("/hoja/1", json=crear_hoja(1, "Hoja A", [crear_asiento(1)]), headers=auth_a)
    client.put("/hoja/1", json=crear_hoja(1, "Hoja B", [crear_asiento(1)]), headers=auth_b)

    with Sesion() as s:
        id_a = s.scalar(select(main.UsuarioDB.id).where(main.UsuarioDB.email == email_a))
        id_b = s.scalar(select(main.UsuarioDB.id).where(main.UsuarioDB.email == email_b))

    r_del = client.request("DELETE", "/auth/me", headers=auth_a, json={"password": pwd_a})
    assert r_del.status_code == 200
    assert r_del.json() == {"eliminada": True}

    with Sesion() as s:
        assert s.scalar(select(func.count()).select_from(main.UsuarioDB).where(main.UsuarioDB.id == id_a)) == 0
        assert s.scalar(select(func.count()).select_from(main.HojaDB).where(main.HojaDB.usuario_id == id_a)) == 0

        assert s.scalar(select(func.count()).select_from(main.UsuarioDB).where(main.UsuarioDB.id == id_b)) == 1
        assert s.scalar(select(func.count()).select_from(main.HojaDB).where(main.HojaDB.usuario_id == id_b)) == 1
        assert s.scalar(select(func.count()).select_from(main.HojaDB)) == 1
        assert s.scalar(select(func.count()).select_from(main.AsientoDB)) == 1
        assert s.scalar(select(func.count()).select_from(main.LineaDB)) == 3


def test_ejercicios_sigue_siendo_publico(client):
    """El catálogo de ejercicios pedagógicos no requiere cabecera de autenticación."""
    r = client.get("/ejercicios")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_password_invalida_no_expone_credenciales_en_422(client):
    """El error de validación 422 omite input y ctx, evitando fugas de contraseñas enviadas."""
    pwd_insegura = "abc1234"
    r = client.post("/auth/registro", json={"email": "usuario_val@test.com", "password": pwd_insegura})
    assert r.status_code == 422
    assert pwd_insegura not in r.text

    cuerpo = r.json()
    assert "error" in cuerpo
    assert isinstance(cuerpo["detail"], list)
    for err in cuerpo["detail"]:
        assert "loc" in err
        assert "msg" in err
        assert "input" not in err
        assert "ctx" not in err


def test_cors_options_permite_cabecera_authorization(client):
    """Preflight OPTIONS autoriza la cabecera Authorization necesaria para JWT."""
    r = client.options(
        "/estado",
        headers={
            "Origin": "http://localhost:5500",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert r.status_code == 200
    allow_headers = r.headers.get("access-control-allow-headers", "").lower()
    assert "authorization" in allow_headers or "*" in allow_headers


def test_cors_expone_cabecera_retry_after(client):
    """La respuesta CORS expone la cabecera Retry-After para su consumo desde el cliente web."""
    r = client.get("/ejercicios", headers={"Origin": "http://localhost:5500"})
    assert r.status_code == 200
    expose_headers = r.headers.get("access-control-expose-headers", "")
    assert "Retry-After" in expose_headers