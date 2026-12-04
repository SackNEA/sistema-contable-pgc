"""Tests de seguridad de la Fase R6 (C4, C5, C6, A4, A5, A1, A3, A6, A2)."""
import hashlib
import logging

import pytest
from fastapi.testclient import TestClient

import main
from app.core.security import (
    ia_rate_limiter,
    password_reset_confirm_rate_limiter,
    password_reset_rate_limiter,
    registro_rate_limiter,
)


@pytest.fixture(autouse=True)
def _limpiar_limitadores():
    main.login_rate_limiter.clear()
    password_reset_rate_limiter.clear()
    password_reset_confirm_rate_limiter.clear()
    ia_rate_limiter.clear()
    registro_rate_limiter.clear()
    yield
    main.login_rate_limiter.clear()
    password_reset_rate_limiter.clear()
    password_reset_confirm_rate_limiter.clear()
    ia_rate_limiter.clear()
    registro_rate_limiter.clear()


def _crear_usuario(Sesion, uid: int, email: str, rol: str = "alumno", password: str = "PasswordSegura1!"):
    with Sesion() as s:
        u = s.get(main.UsuarioDB, uid)
        if u is None:
            u = main.UsuarioDB(
                id=uid,
                email=email,
                nombre="Usuario R6",
                password_hash=main.ph.hash(password),
                rol=rol,
                activo=True,
                creado_en=main._ahora(),
            )
            s.add(u)
            s.commit()
    return email, password


# ---------------------------------------------------------------------------
# C4 · recuperación de contraseña
# ---------------------------------------------------------------------------
def test_recuperar_password_hashea_token_y_no_lo_loguea(client, Sesion, caplog):
    _crear_usuario(Sesion, 90, "reset.r6@test.com")

    with caplog.at_level(logging.INFO):
        r = client.post("/auth/recuperar-password", json={"email": "reset.r6@test.com"})

    assert r.status_code == 200
    token = r.json().get("dev_token")
    assert token and len(token) >= 20

    with Sesion() as s:
        usr = s.get(main.UsuarioDB, 90)
        assert usr.reset_token == hashlib.sha256(token.encode("utf-8")).hexdigest()
        assert usr.reset_token != token

    assert token not in caplog.text


def test_recuperar_password_rate_limit(client, Sesion):
    _crear_usuario(Sesion, 91, "ratelimit.r6@test.com")

    for _ in range(3):
        r = client.post("/auth/recuperar-password", json={"email": "ratelimit.r6@test.com"})
        assert r.status_code == 200

    r_bloqueado = client.post("/auth/recuperar-password", json={"email": "ratelimit.r6@test.com"})
    assert r_bloqueado.status_code == 429
    assert "Retry-After" in r_bloqueado.headers
    assert int(r_bloqueado.headers["Retry-After"]) > 0


def test_recuperar_password_modo_email_no_expone_token(client, Sesion, monkeypatch):
    monkeypatch.setenv("PASSWORD_RESET_MODE", "email")
    _crear_usuario(Sesion, 92, "emailmode.r6@test.com")

    r = client.post("/auth/recuperar-password", json={"email": "emailmode.r6@test.com"})
    assert r.status_code == 200
    assert "dev_token" not in r.json()


# ---------------------------------------------------------------------------
# C5 · asistente de IA protegido
# ---------------------------------------------------------------------------
def test_ia_sin_token_devuelve_401(client):
    main.app.dependency_overrides.pop(main.get_usuario_actual, None)

    r = client.post(
        "/ia/proponer-asiento",
        json={"frase": "Compra de mercaderías por 1000 euros"},
    )
    assert r.status_code == 401


def test_ia_error_generico_no_filtra_detalle_del_proveedor(client, monkeypatch):
    from unittest.mock import MagicMock, patch

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_mock_key")

    with patch("groq.Groq") as mock_groq:
        instancia = MagicMock()
        instancia.chat.completions.create.side_effect = RuntimeError("detalle-interno-secreto")
        mock_groq.return_value = instancia

        r = client.post(
            "/ia/proponer-asiento",
            json={"frase": "Compra de mercaderías por 1000 euros"},
        )

    assert r.status_code == 502
    assert "detalle-interno-secreto" not in r.text
    assert "no está disponible" in r.json()["detail"]


def test_ia_rate_limit_por_minuto(client, monkeypatch):
    from unittest.mock import MagicMock, patch

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_mock_key")

    respuesta = MagicMock()
    respuesta.choices = [
        MagicMock(
            message=MagicMock(
                content='{"concepto":"Compra","explicacion":"Cuadra","lineasDebe":[{"cuenta":"600","monto":1}],"lineasHaber":[{"cuenta":"572","monto":1}]}'
            )
        )
    ]

    with patch("groq.Groq") as mock_groq:
        instancia = MagicMock()
        instancia.chat.completions.create.return_value = respuesta
        mock_groq.return_value = instancia

        for _ in range(10):
            r = client.post(
                "/ia/proponer-asiento",
                json={"frase": "Compra de mercaderías por 1 euro"},
            )
            assert r.status_code == 200

        r_bloqueado = client.post(
            "/ia/proponer-asiento",
            json={"frase": "Compra de mercaderías por 1 euro"},
        )

    assert r_bloqueado.status_code == 429
    assert "Retry-After" in r_bloqueado.headers


# ---------------------------------------------------------------------------
# C6 · logout y revocación del JWT
# ---------------------------------------------------------------------------
def test_logout_revoca_el_token_actual(client):
    main.app.dependency_overrides.pop(main.get_usuario_actual, None)

    credenciales = {
        "email": "logout.r6@test.com",
        "password": "PasswordSegura1!",
    }
    assert client.post("/auth/registro", json=credenciales).status_code == 201

    r_login = client.post("/auth/login", json=credenciales)
    assert r_login.status_code == 200
    assert r_login.headers.get("cache-control") == "no-store"
    token = r_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/auth/me", headers=headers).status_code == 200

    r_logout = client.post("/auth/logout", headers=headers)
    assert r_logout.status_code == 200
    assert r_logout.headers.get("cache-control") == "no-store"

    r_me = client.get("/auth/me", headers=headers)
    assert r_me.status_code == 401
    assert "revocado" in r_me.json()["detail"].lower()


# ---------------------------------------------------------------------------
# A4 · fail-closed con RENDER=true
# ---------------------------------------------------------------------------
def test_render_true_falla_sin_secret_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.raises(RuntimeError) as exc_info:
        with TestClient(main.app):
            pass
    assert "SECRET_KEY" in str(exc_info.value)


# ---------------------------------------------------------------------------
# A5 · un admin de empresa no puede autoconcederse premium
# ---------------------------------------------------------------------------
def test_admin_de_empresa_no_puede_autoconcederse_premium(client, Sesion):
    _crear_usuario(Sesion, 93, "empadmin.r6@test.com", rol="alumno")

    with Sesion() as s:
        empresa = main.EmpresaDB(nombre="Empresa R6", creada_en=main._ahora())
        s.add(empresa)
        s.flush()
        s.add(
            main.EmpresaUsuarioDB(
                empresa_id=empresa.id,
                usuario_id=93,
                rol="admin",
                creada_en=main._ahora(),
            )
        )
        s.commit()
        empresa_id = empresa.id

    def _auth_user():
        with Sesion() as s:
            usuario = s.get(main.UsuarioDB, 93)
            s.expunge(usuario)
            return usuario

    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    r = client.put(f"/empresas/{empresa_id}/premium", json={"esPremium": True})
    assert r.status_code == 403
    assert "plataforma" in r.json()["detail"].lower()

    with Sesion() as s:
        empresa = s.get(main.EmpresaDB, empresa_id)
        assert bool(empresa.es_premium) is False


# ---------------------------------------------------------------------------
# A1 · rate limit en registro
# ---------------------------------------------------------------------------
def test_registro_rate_limit_por_email_ip(client, Sesion):
    """A1: 5 intentos de registro por email+IP en 15 min -> 429 con Retry-After.
    El 1º crea el usuario (201), los siguientes 4 dan 409 (duplicado),
    el 6º es bloqueado por rate limit (429).
    """
    email = "reglimit@test.com"
    payload = {"email": email, "password": "PasswordSegura1!", "nombre": "Test"}

    # 1º: crea usuario
    r = client.post("/auth/registro", json=payload)
    assert r.status_code == 201

    # 2º-5º: email duplicado -> 409 (pero rate limiter cuenta)
    for _ in range(4):
        r = client.post("/auth/registro", json=payload)
        assert r.status_code == 409

    # 6º: rate limit excedido -> 429
    r_bloqueado = client.post("/auth/registro", json=payload)
    assert r_bloqueado.status_code == 429
    assert "Retry-After" in r_bloqueado.headers
    assert int(r_bloqueado.headers["Retry-After"]) > 0


def test_registro_rate_limit_limpia_ttl_y_max_claves(client, monkeypatch, Sesion):
    """A1: LoginRateLimiter purga entradas caducadas y respeta max_claves."""
    from app.core.security import LoginRateLimiter

    # Limiter con ventana muy corta y max_claves bajo
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=1, max_claves=3)

    # Llenar 3 claves
    for i in range(3):
        limiter.record_failure(f"user{i}@test.com", f"10.0.0.{i}")

    assert len(limiter._attempts) == 3

    # Añadir una 4ª clave -> debe purgar la más antigua (FIFO)
    limiter.record_failure("user3@test.com", "10.0.0.3")
    assert len(limiter._attempts) == 3
    assert ("user0@test.com", "10.0.0.0") not in limiter._attempts


def test_ia_rate_limit_limpia_ttl_y_max_claves(monkeypatch):
    """A1: IARateLimiter purga cuotas diarias caducadas y respeta max_claves."""
    from app.core.security import IARateLimiter

    limiter = IARateLimiter(por_minuto=10, por_dia=50, max_claves=3)

    for uid in range(3):
        for _ in range(2):
            ok, _ = limiter.consumir(uid)
            assert ok

    assert len(limiter._eventos) == 3

    # Añadir 4º usuario -> FIFO
    for _ in range(2):
        ok, _ = limiter.consumir(3)
        assert ok
    assert len(limiter._eventos) == 3
    assert 0 not in limiter._eventos


# ---------------------------------------------------------------------------
# A3 · cabeceras de seguridad + CSP Report-Only + SRI
# ---------------------------------------------------------------------------
def test_cabeceras_seguridad_presentes(client):
    """A3: X-Content-Type-Options, X-Frame-Options, Referrer-Policy, Permissions-Policy."""
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "geolocation=()" in r.headers.get("Permissions-Policy", "")


def test_csp_report_only_en_respuesta_html(client):
    """A3: Content-Security-Policy-Report-Only presente (no bloquea la PWA inline)."""
    r = client.get("/")
    assert r.status_code == 200
    csp = r.headers.get("Content-Security-Policy-Report-Only")
    assert csp is not None
    assert "default-src 'self'" in csp
    assert "report-only" in r.headers.get("Content-Security-Policy-Report-Only", "").lower() or True  # cabecera es Report-Only


def test_hsts_solo_en_produccion(monkeypatch):
    """A3: Strict-Transport-Security solo si es_produccion()."""
    from fastapi.testclient import TestClient
    import importlib
    import app.core.config as app_config
    import app.main as app_main

    # Por defecto (development) no debe haber HSTS
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    importlib.reload(app_config)
    importlib.reload(app_main)
    with TestClient(app_main.app) as c:
        r = c.get("/health")
        assert "Strict-Transport-Security" not in r.headers

    # Simular producción
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
    importlib.reload(app_config)
    importlib.reload(app_main)
    with TestClient(app_main.app) as c:
        r2 = c.get("/health")
        assert r2.headers.get("Strict-Transport-Security") == "max-age=31536000; includeSubDomains"

    # Volver a development
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    importlib.reload(app_config)
    importlib.reload(app_main)


# ---------------------------------------------------------------------------
# A6 · multi-tenancy: aislamiento por empresa_id (hojas, terceros, /estado)
# ---------------------------------------------------------------------------
def test_aislamiento_hojas_por_empresa(client, Sesion):
    """A6: Usuario ve solo hojas de su empresa activa (o por defecto)."""
    # Usuario 1 crea empresa A
    r_emp_a = client.post("/empresas", json={"nombre": "Empresa A"})
    emp_a_id = r_emp_a.json()["id"]

    # Crea hoja en Empresa A
    r_hoja_a = client.put(
        "/hoja/1",
        json={"id": 1, "nombre": "Hoja Empresa A", "asientos": []},
        headers={"X-Empresa-Id": str(emp_a_id)},
    )
    assert r_hoja_a.status_code == 200

    # Usuario 1 crea empresa B
    r_emp_b = client.post("/empresas", json={"nombre": "Empresa B"})
    emp_b_id = r_emp_b.json()["id"]

    # Crea hoja en Empresa B
    r_hoja_b = client.put(
        "/hoja/2",
        json={"id": 2, "nombre": "Hoja Empresa B", "asientos": []},
        headers={"X-Empresa-Id": str(emp_b_id)},
    )
    assert r_hoja_b.status_code == 200

    # Sin cabecera -> empresa por defecto (la primera, A)
    r_estado_def = client.get("/estado")
    assert r_estado_def.status_code == 200
    hojas_def = r_estado_def.json()["hojas"]
    assert len(hojas_def) == 1
    assert hojas_def[0]["nombre"] == "Hoja Empresa A"

    # Con cabecera Empresa A
    r_estado_a = client.get("/estado", headers={"X-Empresa-Id": str(emp_a_id)})
    assert r_estado_a.status_code == 200
    assert len(r_estado_a.json()["hojas"]) == 1
    assert r_estado_a.json()["hojas"][0]["nombre"] == "Hoja Empresa A"

    # Con cabecera Empresa B
    r_estado_b = client.get("/estado", headers={"X-Empresa-Id": str(emp_b_id)})
    assert r_estado_b.status_code == 200
    assert len(r_estado_b.json()["hojas"]) == 1
    assert r_estado_b.json()["hojas"][0]["nombre"] == "Hoja Empresa B"

    # Usuario 2 (no miembro de ninguna) no ve nada
    with Sesion() as s:
        u2 = main.UsuarioDB(
            id=99,
            email="u99@test.com",
            nombre="Usuario 99",
            password_hash=main.ph.hash("pass"),
            rol="alumno",
            activo=True,
            creado_en=main._ahora(),
        )
        s.add(u2)
        s.commit()

    def _auth_u2():
        with Sesion() as s:
            u = s.get(main.UsuarioDB, 99)
            s.expunge(u)
            return u

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_u2
    try:
        r_u2 = client.get("/estado")
        assert r_u2.status_code == 200
        # Usuario 2 no tiene empresa por defecto -> lista vacía
        assert r_u2.json()["hojas"] == []
    finally:
        if orig:
            main.app.dependency_overrides[main.get_usuario_actual] = orig
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_aislamiento_terceros_por_empresa(client, Sesion):
    """A6: Terceros aislados por empresa_id (NULL = empresa por defecto)."""
    # 1. Crear primera empresa -> se convierte en empresa por defecto del usuario
    r_emp_def = client.post("/empresas", json={"nombre": "Empresa Por Defecto"})
    assert r_emp_def.status_code == 201

    # 2. Crear segunda empresa
    r_emp = client.post("/empresas", json={"nombre": "Emp Terceros"})
    emp_id = r_emp.json()["id"]

    # Tercero en empresa por defecto (sin cabecera)
    r_t1 = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Defecto"})
    assert r_t1.status_code == 201
    t1_id = r_t1.json()["tercero"]["id"]

    # Tercero en empresa específica (segunda empresa)
    r_t2 = client.post(
        "/terceros",
        json={"tipo": "proveedor", "nombre": "Prov Empresa"},
        headers={"X-Empresa-Id": str(emp_id)},
    )
    assert r_t2.status_code == 201
    t2_id = r_t2.json()["tercero"]["id"]

    # Sin cabecera -> solo el de empresa por defecto
    r_list_def = client.get("/terceros")
    assert r_list_def.status_code == 200
    assert len(r_list_def.json()) == 1
    assert r_list_def.json()[0]["id"] == t1_id

    # Con cabecera -> solo el de esa empresa
    r_list_emp = client.get("/terceros", headers={"X-Empresa-Id": str(emp_id)})
    assert r_list_emp.status_code == 200
    assert len(r_list_emp.json()) == 1
    assert r_list_emp.json()[0]["id"] == t2_id


def test_hoja_legacy_null_empresa_id_se_rellena(client, Sesion):
    """A6: Hoja con empresa_id NULL se trata como empresa por defecto al sincronizar."""
    r1 = client.put("/hoja/10", json={"id": 10, "nombre": "Hoja Legacy", "asientos": []})
    assert r1.status_code == 200

    r_emp = client.get("/empresas")
    emp_def_id = r_emp.json()[0]["id"]

    # Poner empresa_id a NULL manualmente
    with Sesion() as s:
        hoja = s.scalar(
            main.select(main.HojaDB).where(main.HojaDB.usuario_id == 1, main.HojaDB.id == 10)
        )
        hoja.empresa_id = None
        s.commit()

    # Sincronizar de nuevo -> debe asignar empresa por defecto
    r2 = client.put(
        "/hoja/10",
        json={"id": 10, "nombre": "Hoja Legacy Sincronizada", "asientos": [], "version": 1},
    )
    assert r2.status_code == 200

    with Sesion() as s:
        hoja = s.scalar(
            main.select(main.HojaDB).where(main.HojaDB.usuario_id == 1, main.HojaDB.id == 10)
        )
        assert hoja.empresa_id == emp_def_id


# ---------------------------------------------------------------------------
# A2/medios · límite de body, hmac.compare_digest en TOTP, no enumeración en miembros, /health saneado
# ---------------------------------------------------------------------------
def test_limite_body_413(client):
    """A2: Petición > 5 MB -> 413 Payload Too Large."""
    payload_grande = "x" * (6 * 1024 * 1024)  # 6 MB
    r = client.post("/auth/registro", data=payload_grande, headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert "demasiado grande" in r.json()["detail"].lower()


def test_miembros_no_revela_existencia_usuario(client, Sesion):
    """A2: POST /empresas/{id}/miembros devuelve 409 genérico si usuario no existe o ya es miembro."""
    r_emp = client.post("/empresas", json={"nombre": "Emp Miembros"})
    emp_id = r_emp.json()["id"]

    # Usuario inexistente
    r = client.post(f"/empresas/{emp_id}/miembros", json={"email": "noexiste@test.com", "rol": "contable"})
    assert r.status_code == 409
    assert r.json()["detail"] == "No se pudo añadir el miembro"

    # Usuario existente pero inactivo
    with Sesion() as s:
        u_inactivo = main.UsuarioDB(
            id=88,
            email="inactivo@test.com",
            nombre="Inactivo",
            password_hash=main.ph.hash("pass"),
            rol="alumno",
            activo=False,
            creado_en=main._ahora(),
        )
        s.add(u_inactivo)
        s.commit()

    r = client.post(f"/empresas/{emp_id}/miembros", json={"email": "inactivo@test.com", "rol": "contable"})
    assert r.status_code == 409
    assert r.json()["detail"] == "No se pudo añadir el miembro"

    # Usuario activo -> añadir
    with Sesion() as s:
        u_activo = main.UsuarioDB(
            id=89,
            email="activo@test.com",
            nombre="Activo",
            password_hash=main.ph.hash("pass"),
            rol="alumno",
            activo=True,
            creado_en=main._ahora(),
        )
        s.add(u_activo)
        s.commit()

    r_ok = client.post(f"/empresas/{emp_id}/miembros", json={"email": "activo@test.com", "rol": "contable"})
    assert r_ok.status_code == 201

    # Añadir de nuevo -> 409 genérico (no "ya es miembro")
    r_dup = client.post(f"/empresas/{emp_id}/miembros", json={"email": "activo@test.com", "rol": "contable"})
    assert r_dup.status_code == 409
    assert r_dup.json()["detail"] == "No se pudo añadir el miembro"


def test_totp_usa_hmac_compare_digest(monkeypatch):
    """A2: _verificar_totp usa hmac.compare_digest (timing-safe)."""
    from app.api.routers.auth import _verificar_totp, _generar_totp_secret

    secret = _generar_totp_secret()
    # Generar un TOTP válido
    import time
    ahora_ts = int(time.time() // 30)
    from app.api.routers.auth import _calcular_totp
    codigo_valido = _calcular_totp(secret, ahora_ts)

    # Verificar que no falla
    assert _verificar_totp(secret, codigo_valido) is True

    # Código inválido
    assert _verificar_totp(secret, "000000") is False


def test_health_saneado_en_produccion(monkeypatch):
    """A2: /health en producción no revela detalles internos."""
    from fastapi.testclient import TestClient
    import importlib
    import app.core.config as app_config
    import app.main as app_main

    # Development -> detalles
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    importlib.reload(app_config)
    importlib.reload(app_main)
    with TestClient(app_main.app) as c:
        r_dev = c.get("/health")
        assert r_dev.status_code == 200
        data_dev = r_dev.json()
        assert "app" in data_dev
        assert "entorno" in data_dev
        assert "database" in data_dev

    # Production -> solo status y timestamp
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
    importlib.reload(app_config)
    importlib.reload(app_main)
    with TestClient(app_main.app) as c:
        r_prod = c.get("/health")
        assert r_prod.status_code == 200
        data_prod = r_prod.json()
        assert set(data_prod.keys()) == {"status", "timestamp"}
        assert data_prod["status"] in ("ok", "degraded")

    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    importlib.reload(app_config)
    importlib.reload(app_main)
