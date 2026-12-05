"""Pruebas de blindaje de la migración automática de bases de datos antiguas.

Se simula una base de datos SQLite creada con el **esquema antiguo**:

- La tabla ``usuario`` NO tiene las columnas ``es_demo``, ``totp_secret`` ni
  ``totp_activo`` (columnas añadidas en versiones posteriores).
- La tabla ``hoja`` conserva sus datos con ``empresa_id = NULL`` (hojas
  heredadas, anteriores al multi-tenancy por empresa).

Al arrancar el lifespan de la aplicación, las migraciones deben añadir las
columnas que falten **sin perder datos**: el usuario antiguo debe poder iniciar
sesión y seguir viendo sus hojas y sus asientos intactos.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import app.main as app_main
import main
from app.core.security import ph
from app.db import aplicar_migraciones, crear_motor

EMAIL_LEGACY = "alumno.antiguo@example.com"
PASSWORD_LEGACY = "PasswordLegacy1!"

# Esquema antigo: sin ``es_demo`` (ni 2FA) y con ``hoja.empresa_id`` en NULL.
ESQUEMA_LEGACY = """
CREATE TABLE usuario (
    id INTEGER PRIMARY KEY,
    email VARCHAR(254) NOT NULL,
    nombre VARCHAR(100),
    password_hash VARCHAR(255) NOT NULL,
    rol VARCHAR(20) NOT NULL,
    activo BOOLEAN NOT NULL,
    creado_en DATETIME NOT NULL,
    ultimo_acceso DATETIME,
    consentimiento_rgpd_en DATETIME,
    reset_token VARCHAR(128),
    reset_token_expira DATETIME
);

CREATE TABLE hoja (
    pk INTEGER PRIMARY KEY,
    usuario_id INTEGER NOT NULL,
    id INTEGER NOT NULL,
    nombre VARCHAR(100) NOT NULL,
    version INTEGER NOT NULL,
    ultimo_num_asiento INTEGER NOT NULL,
    empresa_id INTEGER,
    creada_en DATETIME NOT NULL,
    actualizada_en DATETIME NOT NULL
);

CREATE TABLE asiento (
    pk INTEGER PRIMARY KEY,
    hoja_id INTEGER NOT NULL,
    num INTEGER NOT NULL,
    posicion INTEGER NOT NULL,
    fecha VARCHAR(10) NOT NULL,
    concepto VARCHAR(255) NOT NULL,
    anula_a INTEGER
);

CREATE TABLE linea (
    pk INTEGER PRIMARY KEY,
    asiento_pk INTEGER NOT NULL,
    lado VARCHAR(1) NOT NULL,
    posicion INTEGER NOT NULL,
    cuenta VARCHAR(12) NOT NULL,
    monto NUMERIC(14, 2) NOT NULL
);
"""


def _crear_bd_legacy(ruta: Path) -> Path:
    """Crea una base de datos con el esquema antiguo y datos de ejemplo."""
    conexion = sqlite3.connect(ruta)
    conexion.executescript(ESQUEMA_LEGACY)
    conexion.execute(
        "INSERT INTO usuario "
        "(id, email, nombre, password_hash, rol, activo, creado_en) "
        "VALUES (1, ?, ?, ?, 'alumno', 1, '2025-01-01 00:00:00')",
        (EMAIL_LEGACY, "Alumno Antiguo", ph.hash(PASSWORD_LEGACY)),
    )
    conexion.execute(
        "INSERT INTO hoja "
        "(pk, usuario_id, id, nombre, version, ultimo_num_asiento, empresa_id, "
        " creada_en, actualizada_en) "
        "VALUES (1, 1, 1, 'Hoja antigua', 1, 1, NULL, "
        "'2025-01-01 00:00:00', '2025-02-01 00:00:00')"
    )
    conexion.execute(
        "INSERT INTO asiento "
        "(pk, hoja_id, num, posicion, fecha, concepto, anula_a) "
        "VALUES (1, 1, 1, 0, '2025-02-01', 'Compra de mercaderías', NULL)"
    )
    conexion.execute(
        "INSERT INTO linea (pk, asiento_pk, lado, posicion, cuenta, monto) "
        "VALUES (1, 1, 'D', 0, '600', 1000.00)"
    )
    conexion.execute(
        "INSERT INTO linea (pk, asiento_pk, lado, posicion, cuenta, monto) "
        "VALUES (2, 1, 'H', 0, '570', 1000.00)"
    )
    conexion.commit()
    conexion.close()
    return ruta


def _columnas(motor, tabla: str) -> set[str]:
    with motor.connect() as conexion:
        filas = conexion.execute(text(f'PRAGMA table_info("{tabla}")')).fetchall()
    return {fila[1] for fila in filas}


@pytest.fixture
def motor_legacy(tmp_path):
    """Motor sobre una base de datos con el esquema antiguo."""
    ruta = _crear_bd_legacy(tmp_path / "legacy.db")
    motor = crear_motor(f"sqlite:///{ruta.as_posix()}")
    yield motor
    motor.dispose()


def test_migracion_añade_columnas_nuevas_sin_tocar_datos(motor_legacy):
    """Las columnas nuevas se añaden y los datos antiguos quedan intactos."""
    assert "es_demo" not in _columnas(motor_legacy, "usuario")
    assert "totp_activo" not in _columnas(motor_legacy, "usuario")

    aplicar_migraciones(motor_legacy)

    columnas_usuario = _columnas(motor_legacy, "usuario")
    assert "es_demo" in columnas_usuario
    assert "totp_secret" in columnas_usuario
    assert "totp_activo" in columnas_usuario

    with motor_legacy.connect() as conexion:
        es_demo = conexion.execute(
            text("SELECT es_demo FROM usuario WHERE id = 1")
        ).scalar()
        nombre = conexion.execute(
            text("SELECT nombre FROM usuario WHERE id = 1")
        ).scalar()
        asientos = conexion.execute(
            text("SELECT COUNT(*) FROM asiento WHERE hoja_id = 1")
        ).scalar()
        lineas = conexion.execute(
            text("SELECT COUNT(*) FROM linea WHERE asiento_pk = 1")
        ).scalar()

    # El usuario antiguo es una cuenta normal (no demo) y conserva sus datos.
    assert es_demo in (0, False)
    assert nombre == "Alumno Antiguo"
    assert asientos == 1
    assert lineas == 2


def test_migracion_es_idempotente(motor_legacy):
    """Aplicar las migraciones varias veces no falla ni duplica datos."""
    aplicar_migraciones(motor_legacy)
    aplicar_migraciones(motor_legacy)
    aplicar_migraciones(motor_legacy)

    with motor_legacy.connect() as conexion:
        usuarios = conexion.execute(text("SELECT COUNT(*) FROM usuario")).scalar()
        hojas = conexion.execute(text("SELECT COUNT(*) FROM hoja")).scalar()
        empresa_id = conexion.execute(
            text("SELECT empresa_id FROM hoja WHERE pk = 1")
        ).scalar()

    assert usuarios == 1
    assert hojas == 1
    assert empresa_id is None


def test_lifespan_migra_y_el_usuario_antiguo_conserva_sus_datos(
    motor_legacy, monkeypatch
):
    """Al arrancar, el usuario antiguo inicia sesión y ve sus hojas intactas."""
    SesionLegacy = sessionmaker(bind=motor_legacy)
    monkeypatch.setattr(app_main, "motor", motor_legacy)
    monkeypatch.setattr(app_main, "SessionLocal", SesionLegacy)

    def _get_session_legacy():
        with SesionLegacy() as session:
            yield session

    main.app.dependency_overrides[main.get_session] = _get_session_legacy
    # Login real: se quita el atajo que inyecta el usuario 1 en los tests.
    main.app.dependency_overrides.pop(main.get_usuario_actual, None)

    with TestClient(main.app) as cliente:
        # La migración se aplicó al arrancar.
        assert "es_demo" in _columnas(motor_legacy, "usuario")

        r_login = cliente.post(
            "/auth/login",
            json={"email": EMAIL_LEGACY, "password": PASSWORD_LEGACY},
        )
        assert r_login.status_code == 200, r_login.text
        token = r_login.json()["access_token"]

        r_estado = cliente.get(
            "/estado", headers={"Authorization": f"Bearer {token}"}
        )
        assert r_estado.status_code == 200, r_estado.text
        datos = r_estado.json()

        assert len(datos["hojas"]) == 1
        hoja = datos["hojas"][0]
        assert hoja["nombre"] == "Hoja antigua"
        assert len(hoja["asientos"]) == 1

        asiento = hoja["asientos"][0]
        assert asiento["concepto"] == "Compra de mercaderías"
        assert asiento["lineasDebe"] == [{"cuenta": "600", "monto": 1000.0}]
        assert asiento["lineasHaber"] == [{"cuenta": "570", "monto": 1000.0}]


def test_migracion_añade_empresa_id_a_hojas_antiguas_sin_la_columna(tmp_path):
    """Si ``hoja`` no tiene ``empresa_id``, se añade y las filas quedan en NULL."""
    ruta = _crear_bd_legacy(tmp_path / "legacy_sin_empresa.db")
    conexion = sqlite3.connect(ruta)
    conexion.execute("ALTER TABLE hoja RENAME TO hoja_vieja")
    conexion.execute(
        "CREATE TABLE hoja ("
        " pk INTEGER PRIMARY KEY,"
        " usuario_id INTEGER NOT NULL,"
        " id INTEGER NOT NULL,"
        " nombre VARCHAR(100) NOT NULL,"
        " version INTEGER NOT NULL,"
        " ultimo_num_asiento INTEGER NOT NULL,"
        " creada_en DATETIME NOT NULL,"
        " actualizada_en DATETIME NOT NULL)"
    )
    conexion.execute(
        "INSERT INTO hoja SELECT pk, usuario_id, id, nombre, version, "
        "ultimo_num_asiento, creada_en, actualizada_en FROM hoja_vieja"
    )
    conexion.execute("DROP TABLE hoja_vieja")
    conexion.commit()
    conexion.close()

    motor = crear_motor(f"sqlite:///{ruta.as_posix()}")
    try:
        assert "empresa_id" not in _columnas(motor, "hoja")
        aplicar_migraciones(motor)
        assert "empresa_id" in _columnas(motor, "hoja")

        with motor.connect() as conexion:
            empresa_id = conexion.execute(
                text("SELECT empresa_id FROM hoja WHERE pk = 1")
            ).scalar()
            nombre = conexion.execute(
                text("SELECT nombre FROM hoja WHERE pk = 1")
            ).scalar()
        assert empresa_id is None
        assert nombre == "Hoja antigua"
    finally:
        motor.dispose()
