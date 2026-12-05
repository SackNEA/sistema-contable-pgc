"""Tests del Modo Demo: acceso en 1 clic, sin registro.

Se comprueban las garantías del modo demo:

1. Cada sesión demo es **aislada** y viene **precargada** (empresa, terceros y
   asientos PGC cuadrados) sin que el visitante se registre.
2. ``DEMO_MODE_ENABLED=false`` **bloquea** el acceso.
3. El **límite por IP** evita que se abuse del endpoint.
4. Las cuentas demo tienen una **cuota de IA reducida** y **no pueden** usar
   funciones de profesor ni de administración.
5. Las cuentas demo **caducadas (>24 h) se limpian** automáticamente.
"""
from datetime import datetime
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest
from sqlalchemy import select

import main

# El reloj de pruebas arranca en 2026-01-01 12:00 y avanza un segundo por
# llamada: las cuentas demo caducan 24 h después de crearse.
AHORA_RELOJ = datetime(2026, 1, 1, 12, 0, 0)


@pytest.fixture(autouse=True)
def _autenticacion_real(_usuario_autenticado):
    """Las pruebas del Modo Demo usan tokens reales (no el atajo del usuario 1)."""
    main.app.dependency_overrides.pop(main.get_usuario_actual, None)
    yield


@pytest.fixture(autouse=True)
def limpiar_limiters():
    """Cada prueba parte de los contadores de límite a cero."""
    main.demo_rate_limiter.clear()
    main.ia_rate_limiter.clear()
    yield
    main.demo_rate_limiter.clear()
    main.ia_rate_limiter.clear()


def _abrir_demo(client):
    """Abre una sesión demo y devuelve la respuesta."""
    return client.post("/auth/demo")


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_demo_devuelve_jwt_normal_y_sin_cache(client):
    r = _abrir_demo(client)

    assert r.status_code == 200
    data = r.json()
    assert data["access_token"]
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0
    # Indicador de sesión demo.
    assert data["es_demo"] is True
    # Las respuestas de autenticación nunca se cachean.
    assert r.headers.get("Cache-Control") == "no-store"


def test_demo_precarga_diario_terceros_y_es_aislado(client):
    """Dos sesiones demo distintas no comparten ni usuario ni datos."""
    r1 = _abrir_demo(client)
    r2 = _abrir_demo(client)
    assert r1.status_code == 200
    assert r2.status_code == 200

    token1 = r1.json()["access_token"]
    token2 = r2.json()["access_token"]
    assert token1 != token2

    me1 = client.get("/auth/me", headers=_auth(token1))
    me2 = client.get("/auth/me", headers=_auth(token2))
    assert me1.status_code == 200
    assert me2.status_code == 200

    usuario1 = me1.json()
    usuario2 = me2.json()
    assert usuario1["id"] != usuario2["id"]
    assert usuario1["esDemo"] is True
    assert usuario2["esDemo"] is True
    # Cuentas ficticias del dominio reservado del Modo Demo.
    assert usuario1["email"].endswith("@demo.correo-ficticio.es")
    assert usuario2["email"].endswith("@demo.correo-ficticio.es")
    # El rol de plataforma sigue siendo "alumno".
    assert usuario1["rol"] == "alumno"

    # Diario precargado (2-3 asientos).
    estado1 = client.get("/estado", headers=_auth(token1))
    estado2 = client.get("/estado", headers=_auth(token2))
    assert estado1.status_code == 200
    assert estado2.status_code == 200

    hojas1 = estado1.json()["hojas"]
    hojas2 = estado2.json()["hojas"]
    assert len(hojas1) == 1
    assert len(hojas2) == 1
    assert 2 <= len(hojas1[0]["asientos"]) <= 3
    assert len(hojas2[0]["asientos"]) == len(hojas1[0]["asientos"])

    # Todos los asientos precargados están cuadrados.
    for asiento in hojas1[0]["asientos"]:
        debe = sum(Decimal(str(l["monto"])) for l in asiento["lineasDebe"])
        haber = sum(Decimal(str(l["monto"])) for l in asiento["lineasHaber"])
        assert debe == haber
        assert debe > 0

    # Cada sesión demo tiene su propia empresa (aislamiento real).
    empresas1 = client.get("/empresas", headers=_auth(token1))
    empresas2 = client.get("/empresas", headers=_auth(token2))
    assert empresas1.status_code == 200
    assert empresas2.status_code == 200
    assert len(empresas1.json()) == 1
    assert len(empresas2.json()) == 1
    assert empresas1.json()[0]["id"] != empresas2.json()[0]["id"]

    # Terceros ficticios precargados.
    terceros1 = client.get("/terceros", headers=_auth(token1))
    terceros2 = client.get("/terceros", headers=_auth(token2))
    assert terceros1.status_code == 200
    assert terceros2.status_code == 200
    assert len(terceros1.json()) >= 2
    assert len(terceros2.json()) >= 2
    for tercero in terceros1.json():
        assert str(tercero.get("cifNif", "")).startswith("FICTICIO")


def test_demo_deshabilitado_responde_403(client, monkeypatch):
    monkeypatch.setenv("DEMO_MODE_ENABLED", "false")

    r = _abrir_demo(client)

    assert r.status_code == 403
    detalle = r.json()["detail"].lower()
    assert "demo" in detalle
    assert "no está disponible" in detalle


def test_demo_limita_peticiones_por_ip(client):
    """El límite es por IP: al superarlo se responde 429 con Retry-After."""
    original = main.demo_rate_limiter.max_attempts
    main.demo_rate_limiter.max_attempts = 2
    try:
        assert _abrir_demo(client).status_code == 200
        assert _abrir_demo(client).status_code == 200
        r = _abrir_demo(client)
    finally:
        main.demo_rate_limiter.max_attempts = original

    assert r.status_code == 429
    assert int(r.headers.get("Retry-After", "0")) > 0
    assert "demasiadas" in r.json()["detail"].lower()


def test_demo_no_puede_usar_funciones_de_admin_ni_profesor(client):
    """Las cuentas demo no gestionan empresas, miembros ni grupos de clase."""
    r = _abrir_demo(client)
    token = r.json()["access_token"]
    cabeceras = _auth(token)
    empresa_id = client.get("/empresas", headers=cabeceras).json()[0]["id"]

    # Crear otra empresa.
    r_empresa = client.post("/empresas", json={"nombre": "Empresa Pirata S.L."}, headers=cabeceras)
    assert r_empresa.status_code == 403
    assert "demo" in r_empresa.json()["detail"].lower()

    # Añadir miembros y cambiar su rol.
    r_miembro = client.post(
        f"/empresas/{empresa_id}/miembros",
        json={"email": "alguien@example.com", "rol": "contable"},
        headers=cabeceras,
    )
    assert r_miembro.status_code == 403

    r_rol = client.put(
        f"/empresas/{empresa_id}/miembros/{empresa_id}",
        json={"rol": "contable"},
        headers=cabeceras,
    )
    assert r_rol.status_code == 403

    # Crear un grupo de clase (función de profesor).
    r_grupo = client.post("/profesor/grupos", json={"nombre": "Grupo Pirata"}, headers=cabeceras)
    assert r_grupo.status_code == 403

    # Listar los grupos de clase también se bloquea.
    r_lista = client.get("/profesor/grupos", headers=cabeceras)
    assert r_lista.status_code == 403


def test_demo_tiene_cuota_de_ia_reducida(client, monkeypatch):
    """La cuota diaria del Modo Demo es la de DEMO_IA_LIMITE_DIA."""
    monkeypatch.setenv("DEMO_IA_LIMITE_DIA", "1")

    r = _abrir_demo(client)
    token = r.json()["access_token"]
    cabeceras = _auth(token)

    respuesta_falsa = MagicMock()
    respuesta_falsa.choices = [
        MagicMock(
            message=MagicMock(
                content=(
                    '{"concepto": "Compra de mercaderías", "explicacion": "Prueba", '
                    '"lineasDebe": [{"cuenta": "600", "denominacion": "Compras", "monto": 100.0}], '
                    '"lineasHaber": [{"cuenta": "572", "denominacion": "Bancos", "monto": 100.0}]}'
                )
            )
        )
    ]

    with patch.dict("os.environ", {"GROQ_API_KEY": "gsk_test_mock_key"}), patch("groq.Groq") as mock_groq:
        mock_groq.return_value.chat.completions.create.return_value = respuesta_falsa

        primero = client.post(
            "/ia/proponer-asiento",
            json={"frase": "Compro mercaderías por 100 euros"},
            headers=cabeceras,
        )
        assert primero.status_code == 200

        segundo = client.post(
            "/ia/proponer-asiento",
            json={"frase": "Compro más mercaderías por 50 euros"},
            headers=cabeceras,
        )

    assert segundo.status_code == 429
    assert "demo" in segundo.json()["detail"].lower()


def test_limpieza_de_demos_antiguos(client, Sesion):
    """Las cuentas demo de más de 24 h se borran al abrir una sesión nueva."""
    from app.models import EmpresaDB
    from app.models import HojaDB
    from app.models import TerceroDB
    from app.models import UsuarioDB
    from app.services.demo import crear_sesion_demo

    with Sesion() as s:
        viejo = crear_sesion_demo(s)
        viejo.email = "demo-viejo@demo.correo-ficticio.es"
        viejo.creado_en = AHORA_RELOJ - timedelta(hours=25)
        s.commit()
        viejo_id = viejo.id
        viejo_empresa_id = s.scalar(
            select(EmpresaDB.id).where(EmpresaDB.nombre.like("Empresa Demo%"))
        )
        assert viejo_empresa_id is not None
        # Se guardan las claves primarias concretas: SQLite puede reutilizar el
        # id del usuario borrado al crear la siguiente cuenta demo.
        viejo_hoja_pk = s.scalar(select(HojaDB.pk).where(HojaDB.usuario_id == viejo_id))
        viejo_terceros = list(s.scalars(select(TerceroDB.id).where(TerceroDB.usuario_id == viejo_id)))
        assert viejo_hoja_pk is not None
        assert len(viejo_terceros) >= 2

    # Al abrir una sesión demo se ejecuta la limpieza oportunista.
    r = _abrir_demo(client)
    assert r.status_code == 200
    token_nuevo = r.json()["access_token"]

    with Sesion() as s:
        # La cuenta demo caducada ya no existe (SQLite puede reutilizar el id,
        # así que se comprueba por correo, que es único).
        assert s.scalar(select(UsuarioDB).where(UsuarioDB.email == "demo-viejo@demo.correo-ficticio.es")) is None
        # Sus hojas, terceros y empresa también se han eliminado.
        assert s.get(HojaDB, viejo_hoja_pk) is None
        for tercero_id in viejo_terceros:
            assert s.get(TerceroDB, tercero_id) is None
        assert s.get(EmpresaDB, viejo_empresa_id) is None
        # La cuenta nueva sigue viva y precargada.
        me = client.get("/auth/me", headers=_auth(token_nuevo)).json()
        assert me["email"] != "demo-viejo@demo.correo-ficticio.es"
        assert me["esDemo"] is True


def test_limpieza_no_borra_cuentas_normales_ni_demos_recientes(client, Sesion):
    """La limpieza solo afecta a cuentas demo caducadas."""
    from app.models import UsuarioDB
    from app.services.demo import crear_sesion_demo

    with Sesion() as s:
        normal = UsuarioDB(
            email="alumno.normal@example.com",
            nombre="Alumno normal",
            password_hash=main.ph.hash("password_normal_123"),
            rol="alumno",
            activo=True,
            creado_en=AHORA_RELOJ - timedelta(days=30),
        )
        s.add(normal)
        s.commit()

        reciente = crear_sesion_demo(s)
        reciente.email = "demo-reciente@demo.correo-ficticio.es"
        reciente.creado_en = AHORA_RELOJ - timedelta(hours=23)
        s.commit()

    assert _abrir_demo(client).status_code == 200

    with Sesion() as s:
        assert s.scalar(select(UsuarioDB).where(UsuarioDB.email == "alumno.normal@example.com")) is not None
        assert s.scalar(select(UsuarioDB).where(UsuarioDB.email == "demo-reciente@demo.correo-ficticio.es")) is not None
