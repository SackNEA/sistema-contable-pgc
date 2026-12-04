"""Tests del script de datos de demostración (scripts/seed_demo.py).

El script debe generar datos 100 % ficticios, cuadrar todos sus asientos y
poder repetirse sin duplicar ni romper nada.
"""
import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

import main

RUTA_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_demo.py"


def _cargar_script():
    spec = importlib.util.spec_from_file_location("seed_demo_script", RUTA_SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def seed_demo():
    return _cargar_script()


def _url_sqlite(tmp_path, nombre="demo.db"):
    return "sqlite:///" + (tmp_path / nombre).as_posix()


def test_seed_demo_crea_usuario_empresa_hoja_y_terceros(seed_demo, tmp_path):
    url = _url_sqlite(tmp_path)
    resumen = seed_demo.sembrar_demo(
        db_url=url,
        email="docente.demo@correo-ficticio.es",
        password="ClaveDemoLocal1!",
    )

    assert resumen["creado"] is True
    assert resumen["asientos"] == 5
    assert resumen["terceros"] == 4
    assert resumen["email"] == "docente.demo@correo-ficticio.es"

    motor = seed_demo.crear_motor(url)
    try:
        from app.db import Base
        from sqlalchemy.orm import sessionmaker

        Base.metadata.create_all(motor)
        Sesion = sessionmaker(bind=motor)
        with Sesion() as s:
            usuario = s.scalar(
                select(main.UsuarioDB).where(
                    main.UsuarioDB.email == "docente.demo@correo-ficticio.es"
                )
            )
            assert usuario is not None
            assert usuario.activo is True
            # La contraseña nunca se guarda en claro.
            assert usuario.password_hash.startswith("$argon2")
            assert "ClaveDemoLocal1!" not in usuario.password_hash

            empresa = s.get(main.EmpresaDB, resumen["empresa_id"])
            assert empresa is not None
            assert "ficticios" in empresa.nombre

            hoja = s.scalar(
                select(main.HojaDB).where(
                    main.HojaDB.usuario_id == usuario.id,
                    main.HojaDB.id == resumen["hoja_id"],
                )
            )
            assert hoja is not None
            assert hoja.empresa_id == empresa.id

            terceros = s.scalars(
                select(main.TerceroDB).where(main.TerceroDB.usuario_id == usuario.id)
            ).all()
            assert len(terceros) == 4
            for t in terceros:
                # NIF claramente ficticio y empresa asignada.
                assert t.cif_nif.startswith("FICTICIO")
                assert t.empresa_id == empresa.id
                assert t.subcuenta[:3] in ("430", "400")
    finally:
        motor.dispose()


def test_seed_demo_asientos_cuadran(seed_demo, tmp_path):
    url = _url_sqlite(tmp_path)
    resumen = seed_demo.sembrar_demo(
        db_url=url,
        email="docente.demo@correo-ficticio.es",
        password="ClaveDemoLocal1!",
    )

    motor = seed_demo.crear_motor(url)
    try:
        from sqlalchemy.orm import sessionmaker

        Sesion = sessionmaker(bind=motor)
        with Sesion() as s:
            hoja = s.get(main.HojaDB, resumen["hoja_id"])
            asientos = s.scalars(
                select(main.AsientoDB).where(main.AsientoDB.hoja_id == hoja.pk)
            ).all()
            assert len(asientos) == 5
            for asiento in asientos:
                lineas = s.scalars(
                    select(main.LineaDB).where(main.LineaDB.asiento_pk == asiento.pk)
                ).all()
                debe = sum((l.monto for l in lineas if l.lado == "D"), Decimal("0.00"))
                haber = sum((l.monto for l in lineas if l.lado == "H"), Decimal("0.00"))
                assert debe == haber, f"asiento {asiento.num} descuadrado"
                assert debe > 0
    finally:
        motor.dispose()


def test_seed_demo_es_idempotente_y_reset_regenera(seed_demo, tmp_path):
    url = _url_sqlite(tmp_path)

    primero = seed_demo.sembrar_demo(
        db_url=url,
        email="docente.demo@correo-ficticio.es",
        password="ClaveDemoLocal1!",
    )
    assert primero["creado"] is True

    # Segunda ejecución sin --reset: no duplica nada.
    segundo = seed_demo.sembrar_demo(
        db_url=url,
        email="docente.demo@correo-ficticio.es",
        password="ClaveDemoLocal1!",
    )
    assert segundo["creado"] is False
    assert "reset" in segundo["mensaje"].lower()

    motor = seed_demo.crear_motor(url)
    try:
        from sqlalchemy.orm import sessionmaker

        Sesion = sessionmaker(bind=motor)
        with Sesion() as s:
            assert len(s.scalars(select(main.HojaDB)).all()) == 1
            assert len(s.scalars(select(main.TerceroDB)).all()) == 4
    finally:
        motor.dispose()

    # Con reset=True se regeneran los datos demo.
    tercero = seed_demo.sembrar_demo(
        db_url=url,
        email="docente.demo@correo-ficticio.es",
        password="ClaveDemoLocal1!",
        reset=True,
    )
    assert tercero["creado"] is True
    assert tercero["asientos"] == 5
    assert tercero["terceros"] == 4

    motor = seed_demo.crear_motor(url)
    try:
        from sqlalchemy.orm import sessionmaker

        Sesion = sessionmaker(bind=motor)
        with Sesion() as s:
            # Sigue habiendo una sola hoja (la anterior se reemplazó).
            assert len(s.scalars(select(main.HojaDB)).all()) == 1
            assert len(s.scalars(select(main.TerceroDB)).all()) == 4
    finally:
        motor.dispose()
