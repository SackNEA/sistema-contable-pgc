"""Configuración común de pytest para Classic Apunte."""
import importlib
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

# ---------------------------------------------------------------------------------------
# AISLAMIENTO: las pruebas no dependen de tu .env ni tocan tu base de datos real.
# Debe ejecutarse ANTES de importar main (load_dotenv no pisa variables ya definidas).
# ---------------------------------------------------------------------------------------
os.environ["DATABASE_URL"] = "sqlite:///" + (
    Path(tempfile.mkdtemp(prefix="classic_apunte_")) / "global.db"
).as_posix()
os.environ["ENVIRONMENT"] = "development"
# CORS abierto sólo en los tests.
os.environ["ALLOWED_ORIGINS"] = "*"  # nosec B105
# Duración del token de sesión en minutos.
os.environ["TOKEN_MINUTOS"] = "60"  # nosec B105
# Modo de recuperación de contraseña en pruebas.
os.environ["PASSWORD_RESET_MODE"] = "dev"  # nosec B105
os.environ["SECRET_KEY"] = "clave-solo-para-pruebas-" + "0" * 32  # >= 32 caracteres

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import main  # noqa: E402

USUARIO_PRUEBAS_ID = 1


def sembrar_usuario_de_pruebas(motor):
    """Crea (si no existe) el usuario 1 en la base de datos de PRUEBAS. Nunca se usa en producción."""
    with motor.begin() as conexion:
        conexion.exec_driver_sql(
            "INSERT OR IGNORE INTO usuario "
            "(id, email, nombre, password_hash, rol, activo, creado_en) VALUES "
            "(1, 'pruebas@example.com', 'Usuario de pruebas', '!sin-contrasena!', 'alumno', 1, '2026-01-01 00:00:00')"
        )


@pytest.fixture(autouse=True)
def _usuario_autenticado():
    """Por defecto, los endpoints protegidos ven al usuario 1 ya autenticado.

    Los tests de autenticación real (test_auth.py) desactivan este atajo con su propia fixture.
    """
    usuario = SimpleNamespace(
        id=USUARIO_PRUEBAS_ID,
        email="pruebas@example.com",
        nombre="Usuario de pruebas",
        rol="alumno",
        activo=True,
    )
    main.app.dependency_overrides[main.get_usuario_actual] = lambda: usuario
    yield usuario
    main.app.dependency_overrides.clear()


@pytest.fixture
def db_url(tmp_path):
    return "sqlite:///" + (tmp_path / "test.db").as_posix()


@pytest.fixture
def motor(db_url):
    """Motor SQLite sobre un archivo temporal, con las tablas y el usuario de pruebas creados."""
    motor = main.crear_motor(db_url)
    main.Base.metadata.create_all(motor)
    sembrar_usuario_de_pruebas(motor)
    yield motor
    motor.dispose()


@pytest.fixture
def Sesion(motor):
    return sessionmaker(bind=motor)


@pytest.fixture
def reloj(monkeypatch):
    """Reloj controlado: cada llamada a ``_ahora()`` avanza 1 s -> orden temporal determinista.

    Se parchean ``main._ahora`` (código heredado) y ``app.core.clock._ahora``
    (módulos nuevos) con la misma función para que ambos relojes avancen a la vez.
    """
    estado = {"t": datetime(2026, 1, 1, 12, 0, 0)}

    def _ahora():
        estado["t"] += timedelta(seconds=1)
        return estado["t"]

    monkeypatch.setattr(main, "_ahora", _ahora)

    clock = importlib.import_module("app.core.clock")
    monkeypatch.setattr(clock, "_ahora", _ahora)
    return estado


@pytest.fixture
def client(Sesion, reloj):
    """Cliente HTTP contra la API usando la BD temporal (sin arrancar el lifespan)."""

    def _get_session():
        with Sesion() as session:
            yield session

    main.app.dependency_overrides[main.get_session] = _get_session
    return TestClient(main.app)


# ---- Fábricas de payloads --------------------------------------------------------------
@pytest.fixture
def crear_asiento():
    def _crear(id=1, fecha="2026-01-15", concepto="Compra de mercaderías", debe=None, haber=None):
        debe = debe if debe is not None else [("600", 8000), ("472", 1680)]
        haber = haber if haber is not None else [("400", 9680)]
        return {
            "id": id,
            "fecha": fecha,
            "concepto": concepto,
            "lineasDebe": [{"cuenta": c, "monto": m} for c, m in debe],
            "lineasHaber": [{"cuenta": c, "monto": m} for c, m in haber],
        }

    return _crear


@pytest.fixture
def crear_hoja():
    def _crear(id=1, nombre="Hoja 1", asientos=None, version=None):
        payload = {"id": id, "nombre": nombre, "asientos": asientos if asientos is not None else []}
        if version is not None:
            payload["version"] = version
        return payload

    return _crear


@pytest.fixture
def hoja_con(crear_hoja, crear_asiento):
    """Hoja con un único asiento cuyo concepto identifica el 'contenido' (A, B, C...)."""

    def _crear(concepto, version=None, nombre="Hoja 1", id=1):
        return crear_hoja(id, nombre, [crear_asiento(concepto=concepto)], version)

    return _crear