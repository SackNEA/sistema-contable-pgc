"""Siembra datos de demostración **100 % ficticios** en la base de datos.

Genera una empresa de ejemplo con sus clientes, proveedores y un diario
contable con asientos cuadrados según el PGC. Todo el contenido es inventado:
ni los NIF, ni los nombres, ni las operaciones corresponden a personas o
empresas reales.

Uso (desde la raíz del proyecto):

    py -3 scripts/seed_demo.py --db sqlite:///./demo.db --password "MiClaveSegura1!"

    # Si se omite --password se pide la contraseña por teclado (no se escribe
    # en el historial del terminal):
    py -3 scripts/seed_demo.py --db sqlite:///./demo.db

    # En entornos no interactivos se puede generar una contraseña aleatoria
    # (se muestra una única vez por pantalla):
    py -3 scripts/seed_demo.py --db sqlite:///./demo.db --password-aleatoria

    # Volver a generar los datos de demostración del usuario demo:
    py -3 scripts/seed_demo.py --db sqlite:///./demo.db --password "MiClaveSegura1!" --reset

Notas de seguridad:

- No hay ninguna credencial escrita en el código: la contraseña se pide, se
  genera o la indica el usuario en la línea de órdenes.
- El script **no** toca `.env` ni imprime secretos.
- Sin ``--db`` se usa la variable de entorno ``DATABASE_URL`` (o la base de
  datos local por defecto), así que conviene указаar siempre un ``--db`` de
  pruebas.
"""
from __future__ import annotations

import argparse
import getpass
import secrets
import string
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.clock import _ahora
from app.core.security import ph
from app.db import Base, crear_motor
from app.models import (
    AsientoDB,
    EmpresaDB,
    EmpresaUsuarioDB,
    HojaDB,
    LineaDB,
    TerceroDB,
    UsuarioDB,
)

# --------------------------------------------------------------------------
# Datos ficticios. Ninguno de estos valores corresponde a una entidad real:
# los NIF no son válidos y el correo usa un dominio inventado ("correo-ficticio")
# que deja claro que la cuenta es de demostración.
# Nota: no se usa el dominio reservado ".invalid" (RFC 2606) porque la
# validación de emails de la API rechaza los dominios de uso especial y la
# cuenta demo no podría iniciar sesión.
# --------------------------------------------------------------------------
EMAIL_DEMO = "docente.demo@correo-ficticio.es"
NOMBRE_DEMO = "Docente Demo (datos ficticios)"
EMPRESA_DEMO = "Empresa Demo S.L. (datos ficticios)"

TERCEROS_DEMO = [
    {
        "tipo": "cliente",
        "subcuenta": "4300001",
        "nombre": "Cliente Ficticio Uno S.L.",
        "cif_nif": "FICTICIO0000001",
        "sector": "Comercio",
    },
    {
        "tipo": "cliente",
        "subcuenta": "4300002",
        "nombre": "Cliente Ficticio Dos S.A.",
        "cif_nif": "FICTICIO0000002",
        "sector": "Servicios",
    },
    {
        "tipo": "proveedor",
        "subcuenta": "4000001",
        "nombre": "Proveedor Ficticio Uno S.L.",
        "cif_nif": "FICTICIO0000003",
        "sector": "Suministros",
    },
    {
        "tipo": "proveedor",
        "subcuenta": "4000002",
        "nombre": "Proveedor Ficticio Dos S.A.",
        "cif_nif": "FICTICIO0000004",
        "sector": "Logística",
    },
]

# (fecha, concepto, [(cuenta, importe) debe], [(cuenta, importe) haber])
ASIENTOS_DEMO = [
    (
        "2026-01-05",
        "Compra de mercaderías a crédito (IVA 21 %)",
        [("600", "1200.00"), ("472", "252.00")],
        [("400", "1452.00")],
    ),
    (
        "2026-01-20",
        "Venta de mercaderías a crédito (IVA 21 %)",
        [("430", "3000.00"), ("477", "630.00")],
        [("700", "3000.00"), ("572", "630.00")],
    ),
    (
        "2026-02-01",
        "Cobro a cliente mediante banco",
        [("572", "1500.00")],
        [("430", "1500.00")],
    ),
    (
        "2026-02-10",
        "Pago a proveedor desde el banco",
        [("400", "800.00")],
        [("572", "800.00")],
    ),
    (
        "2026-02-28",
        "Nómina del mes (salarios y cotizaciones sociales)",
        [("640", "2000.00"), ("649", "300.00")],
        [("4751", "150.00"), ("476", "100.00"), ("572", "2050.00")],
    ),
]

NOMBRE_HOJA_DEMO = "Diario Demo 2026 (datos ficticios)"


def _generar_password_aleatoria() -> str:
    """Genera una contraseña fuerte (no se guarda en ningún archivo)."""
    alfabeto = string.ascii_letters + string.digits + "!@#$%&*?-_"
    return "".join(secrets.choice(alfabeto) for _ in range(20))


def _pedir_password(usar_aleatoria: bool) -> tuple[str, bool]:
    """Devuelve (contraseña, hay_que_mostrarla)."""
    if usar_aleatoria:
        return _generar_password_aleatoria(), True
    while True:
        pw1 = getpass.getpass("Contraseña del usuario demo: ")
        pw2 = getpass.getpass("Repite la contraseña: ")
        if pw1 != pw2:
            print("Las contraseñas no coinciden. Inténtalo de nuevo.")
            continue
        if len(pw1) < 8:
            print("La contraseña debe tener al menos 8 caracteres.")
            continue
        return pw1, False


def _borrar_datos_demo(session, usuario_id: int) -> None:
    """Borra las hojas (con sus asientos) y los terceros del usuario demo.

    OJO: se borra **todo** el contenido contable y de terceros del usuario,
    no sólo lo que creó este script. Está pensado para el usuario de
    demostración, cuyos datos son descartables; no lo uses sobre una cuenta
    con información real.
    """
    from sqlalchemy import delete

    hojas = session.scalars(select(HojaDB).where(HojaDB.usuario_id == usuario_id)).all()
    for hoja in hojas:
        session.delete(hoja)
    session.execute(delete(TerceroDB).where(TerceroDB.usuario_id == usuario_id))
    session.flush()


def _crear_terceros(session, usuario_id: int, empresa_id: int, ahora: datetime) -> int:
    creados = 0
    for datos in TERCEROS_DEMO:
        session.add(
            TerceroDB(
                usuario_id=usuario_id,
                empresa_id=empresa_id,
                tipo=datos["tipo"],
                subcuenta=datos["subcuenta"],
                nombre=datos["nombre"],
                cif_nif=datos["cif_nif"],
                sector=datos["sector"],
                activo=True,
                creado_en=ahora,
            )
        )
        creados += 1
    session.flush()
    return creados


def _crear_hoja(session, usuario_id: int, empresa_id: int, ahora: datetime) -> tuple[int, int]:
    """Crea la hoja demo con sus asientos y devuelve (hoja_id, nº asientos)."""
    hoja_id = (
        session.scalar(select(HojaDB.id).where(HojaDB.usuario_id == usuario_id).order_by(HojaDB.id.desc()))
        or 0
    ) + 1

    hoja = HojaDB(
        usuario_id=usuario_id,
        empresa_id=empresa_id,
        id=hoja_id,
        nombre=NOMBRE_HOJA_DEMO,
        version=1,
        ultimo_num_asiento=len(ASIENTOS_DEMO),
        creada_en=ahora,
        actualizada_en=ahora,
    )
    session.add(hoja)
    session.flush()

    for posicion, (fecha, concepto, debe, haber) in enumerate(ASIENTOS_DEMO, start=1):
        asiento = AsientoDB(
            hoja_id=hoja.pk,
            num=posicion,
            posicion=posicion - 1,
            fecha=fecha,
            concepto=concepto,
            anula_a=None,
        )
        session.add(asiento)
        session.flush()
        for idx, (cuenta, monto) in enumerate(debe):
            session.add(
                LineaDB(
                    asiento_pk=asiento.pk,
                    lado="D",
                    posicion=idx,
                    cuenta=cuenta,
                    monto=Decimal(monto),
                )
            )
        for idx, (cuenta, monto) in enumerate(haber):
            session.add(
                LineaDB(
                    asiento_pk=asiento.pk,
                    lado="H",
                    posicion=idx,
                    cuenta=cuenta,
                    monto=Decimal(monto),
                )
            )

    return hoja_id, len(ASIENTOS_DEMO)


def sembrar_demo(
    db_url: str | None = None,
    email: str = EMAIL_DEMO,
    nombre: str = NOMBRE_DEMO,
    password: str | None = None,
    reset: bool = False,
) -> dict:
    """Crea (o reutiliza) el usuario demo y su contenido ficticio.

    Devuelve un resumen con los identificadores y los datos creados.
    """
    motor = crear_motor(db_url) if db_url else _motor_por_defecto()
    propio = db_url is not None
    try:
        Base.metadata.create_all(motor)
        Sesion = sessionmaker(bind=motor)

        with Sesion() as session:
            email = email.strip().lower()
            ahora = _ahora()

            usuario = session.scalar(select(UsuarioDB).where(UsuarioDB.email == email))
            if usuario is None:
                if not password:
                    raise SystemExit(
                        "Falta la contraseña del usuario demo. Usa --password, "
                        "--password-aleatoria o ejecútalo en una terminal interactiva."
                    )
                usuario = UsuarioDB(
                    email=email,
                    nombre=nombre,
                    password_hash=ph.hash(password),
                    rol="alumno",
                    activo=True,
                    creado_en=ahora,
                )
                session.add(usuario)
                session.flush()
                usuario_nuevo = True
            else:
                usuario_nuevo = False
                if password:
                    usuario.password_hash = ph.hash(password)
                if not usuario.activo:
                    usuario.activo = True

            # Empresa demo (una por usuario demo).
            empresa = session.scalar(
                select(EmpresaDB)
                .join(EmpresaUsuarioDB, EmpresaUsuarioDB.empresa_id == EmpresaDB.id)
                .where(EmpresaUsuarioDB.usuario_id == usuario.id)
                .order_by(EmpresaDB.id.asc())
            )
            if empresa is None:
                empresa = EmpresaDB(nombre=EMPRESA_DEMO, creada_en=ahora)
                session.add(empresa)
                session.flush()
                session.add(
                    EmpresaUsuarioDB(
                        empresa_id=empresa.id,
                        usuario_id=usuario.id,
                        rol="admin",
                        creada_en=ahora,
                    )
                )
                session.flush()

            ya_habia_datos = bool(
                session.scalar(select(HojaDB.id).where(HojaDB.usuario_id == usuario.id))
            )
            if ya_habia_datos and not reset:
                session.commit()
                return {
                    "usuario_id": usuario.id,
                    "email": usuario.email,
                    "empresa_id": empresa.id,
                    "hoja_id": None,
                    "asientos": 0,
                    "terceros": 0,
                    "creado": False,
                    "mensaje": (
                        "El usuario ya tenía datos de demostración. "
                        "Usa --reset para regenerarlos."
                    ),
                }

            if reset and ya_habia_datos:
                _borrar_datos_demo(session, usuario.id)

            n_terceros = _crear_terceros(session, usuario.id, empresa.id, ahora)
            hoja_id, n_asientos = _crear_hoja(session, usuario.id, empresa.id, ahora)
            session.commit()

            return {
                "usuario_id": usuario.id,
                "email": usuario.email,
                "empresa_id": empresa.id,
                "hoja_id": hoja_id,
                "asientos": n_asientos,
                "terceros": n_terceros,
                "creado": True,
                "usuario_nuevo": usuario_nuevo,
                "mensaje": "Datos de demostración creados.",
            }
    finally:
        if propio:
            motor.dispose()


def _motor_por_defecto():
    from app.db import motor

    return motor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Siembra datos de demostración ficticios (empresa, terceros y asientos)."
    )
    parser.add_argument(
        "--db",
        default=None,
        help=(
            "URL de la base de datos (por ejemplo sqlite:///./demo.db). "
            "Por defecto usa DATABASE_URL."
        ),
    )
    parser.add_argument("--email", default=EMAIL_DEMO, help="Correo del usuario demo")
    parser.add_argument("--nombre", default=NOMBRE_DEMO, help="Nombre visible del usuario demo")
    parser.add_argument("--password", default=None, help="Contraseña del usuario demo")
    parser.add_argument(
        "--password-aleatoria",
        action="store_true",
        help="Genera una contraseña aleatoria y la muestra una única vez",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help=(
            "Borra las hojas y los terceros del usuario demo y vuelve a crearlos "
            "(elimina TODO su contenido contable: úsalo sólo con cuentas de prueba)"
        ),
    )
    args = parser.parse_args(argv)

    password = args.password
    mostrar_password = False
    if not password:
        if args.password_aleatoria or not sys.stdin.isatty():
            password, mostrar_password = _pedir_password(usar_aleatoria=True)
        else:
            password, mostrar_password = _pedir_password(usar_aleatoria=False)

    resumen = sembrar_demo(
        db_url=args.db,
        email=args.email,
        nombre=args.nombre,
        password=password,
        reset=args.reset,
    )

    print("")
    print("== Datos de demostración (100 % ficticios) ==")
    print(f"Usuario      : {resumen['email']} (id={resumen['usuario_id']})")
    print(f"Empresa      : {EMPRESA_DEMO} (id={resumen['empresa_id']})")
    if resumen["creado"]:
        print(f"Hoja         : {NOMBRE_HOJA_DEMO} (id={resumen['hoja_id']})")
        print(f"Asientos     : {resumen['asientos']}")
        print(f"Terceros     : {resumen['terceros']}")
    else:
        print(resumen["mensaje"])
    if mostrar_password:
        print("")
        print("Contraseña generada (guárdala ahora, no se vuelve a mostrar):")
        print(f"    {password}")
    print("")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
