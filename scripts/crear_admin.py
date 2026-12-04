"""Crea un usuario administrador (o promociona uno existente) en la base de datos.

Uso (desde la raíz del proyecto):

    py scripts/crear_admin.py --email admin@example.com
    py scripts/crear_admin.py --email admin@example.com --nombre "Administrador"
    py scripts/crear_admin.py --email admin@example.com --db sqlite:///./otra.db

Si no se pasa ``--email``, se pide por teclado. La contraseña se solicita con
``getpass`` (no se muestra ni se guarda en ningún archivo) y nunca se imprime.
"""
from __future__ import annotations

import argparse
import getpass
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.clock import _ahora
from app.core.security import ph
from app.db import Base, crear_motor
from app.models import UsuarioDB


def _validar_email(email: str) -> str:
    limpio = email.strip().lower()
    if len(limpio) > 254 or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", limpio):
        sys.exit("Correo no válido.")
    return limpio


def _validar_fortaleza(password: str) -> None:
    if not 12 <= len(password) <= 128:
        sys.exit("La contraseña debe tener entre 12 y 128 caracteres.")
    if not re.search(r"[a-z]", password):
        sys.exit("La contraseña debe incluir al menos una minúscula.")
    if not re.search(r"[A-Z]", password):
        sys.exit("La contraseña debe incluir al menos una mayúscula.")
    if not re.search(r"\d", password):
        sys.exit("La contraseña debe incluir al menos un número.")
    if password.strip() != password:
        sys.exit("La contraseña no puede empezar ni terminar con espacios.")


def _leer_password() -> str:
    pw1 = getpass.getpass("Contraseña para el administrador: ")
    pw2 = getpass.getpass("Repite la contraseña: ")
    if pw1 != pw2:
        sys.exit("Las contraseñas no coinciden.")
    _validar_fortaleza(pw1)
    return pw1


def crear_admin(
    email: str,
    nombre: str = "Administrador",
    db_url: str | None = None,
) -> None:
    email = _validar_email(email)

    propio = db_url is not None
    motor = crear_motor(db_url) if propio else _motor_por_defecto()
    try:
        # Por si el servidor aún no ha llegado a crear las tablas.
        Base.metadata.create_all(motor)
        Sesion = sessionmaker(bind=motor)

        with Sesion() as session:
            usuario = session.scalar(select(UsuarioDB).where(UsuarioDB.email == email))

            if usuario is not None:
                usuario.rol = "admin"
                usuario.activo = True
                session.commit()
                print(f"La cuenta {email} ya existía: ahora tiene rol 'admin'.")
                print("(La contraseña no se ha modificado.)")
                return

            password = _leer_password()
            session.add(
                UsuarioDB(
                    email=email,
                    nombre=nombre,
                    password_hash=ph.hash(password),
                    rol="admin",
                    activo=True,
                    creado_en=_ahora(),
                    ultimo_acceso=None,
                )
            )
            session.commit()
            print(f"Administrador {email} creado correctamente.")
    finally:
        if propio:
            motor.dispose()


def _motor_por_defecto():
    from app.db import motor

    return motor


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Crea o promociona un usuario administrador.")
    parser.add_argument("--email", help="Correo del administrador (si se omite, se pide por teclado)")
    parser.add_argument("--nombre", default="Administrador", help="Nombre visible del administrador")
    parser.add_argument(
        "--db",
        default=None,
        help="URL de base de datos opcional (por ejemplo sqlite:///./otra.db). Por defecto usa DATABASE_URL.",
    )
    args = parser.parse_args(argv)

    email = args.email or input("Correo del administrador: ")
    crear_admin(email=email, nombre=args.nombre, db_url=args.db)


if __name__ == "__main__":
    main()
