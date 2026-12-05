"""Servicio del Modo Demo: acceso en 1 clic, aislado y precargado.

Las cuentas del Modo Demo son usuarios reales de la base de datos (para que el
JWT, el aislamiento multi-empresa y el resto de la API funcionen exactamente
igual que con una cuenta normal), pero están marcadas con ``es_demo=True``:

- **No tienen credenciales conocidas**: la contraseña es aleatoria y nunca se
  muestra, así que nadie puede iniciar sesión con esa cuenta.
- **Viven en un dominio ficticio reservado** (``@demo.correo-ficticio.es``) y
  cada sesión recibe una cuenta propia y única.
- **Están aisladas**: cada visitante tiene su empresa, sus terceros y su
  diario; dos sesiones demo nunca ven los datos de la otra.
- **No pueden usar funciones de profesor ni de administración** (ver
  ``app.api.deps.exigir_no_demo``).
- **Tienen una cuota de IA reducida** (``DEMO_IA_LIMITE_DIA``).
- **Se limpian automáticamente** 24 h después de crearse.

Los datos precargados (empresa, terceros y asientos PGC cuadrados) son los
mismos que usa ``scripts/seed_demo.py``: todo es 100 % ficticio.
"""
from __future__ import annotations

import secrets
from datetime import datetime
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.security import ph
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
# --------------------------------------------------------------------------
DOMINIO_DEMO = "demo.correo-ficticio.es"
PREFIJO_EMAIL_DEMO = "demo-"
NOMBRE_DEMO = "Estudiante Demo"
EMPRESA_DEMO = "Empresa Demo S.L. (datos ficticios)"
NOMBRE_HOJA_DEMO = "Diario Demo 2026 (datos ficticios)"

#: Vida máxima de una cuenta demo antes de su limpieza automática.
DEMO_TTL_HORAS = 24

#: Asientos que se precargan en el acceso de 1 clic (2 o 3, como mucho).
ASIENTOS_DEMO_ONECLICK = 3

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


def email_demo_aleatorio() -> str:
    """Correo único y ficticio para una sesión demo (``@demo.correo-ficticio.es``)."""
    sufijo = secrets.token_hex(6)
    return f"{PREFIJO_EMAIL_DEMO}{sufijo}@{DOMINIO_DEMO}"


def crear_terceros_demo(
    session: Session,
    usuario_id: int,
    empresa_id: int,
    ahora: datetime,
) -> int:
    """Crea los terceros ficticios del usuario y devuelve cuántos se han creado."""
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
    session.flush()
    return len(TERCEROS_DEMO)


def crear_hoja_demo(
    session: Session,
    usuario_id: int,
    empresa_id: int,
    ahora: datetime,
    asientos: list | None = None,
    nombre: str = NOMBRE_HOJA_DEMO,
) -> tuple[int, int]:
    """Crea la hoja demo con sus asientos y devuelve ``(hoja_id, nº asientos)``."""
    asientos = ASIENTOS_DEMO if asientos is None else asientos
    hoja_id = (
        session.scalar(
            select(HojaDB.id)
            .where(HojaDB.usuario_id == usuario_id)
            .order_by(HojaDB.id.desc())
        )
        or 0
    ) + 1

    hoja = HojaDB(
        usuario_id=usuario_id,
        empresa_id=empresa_id,
        id=hoja_id,
        nombre=nombre,
        version=1,
        ultimo_num_asiento=len(asientos),
        creada_en=ahora,
        actualizada_en=ahora,
    )
    session.add(hoja)
    session.flush()

    for posicion, (fecha, concepto, debe, haber) in enumerate(asientos, start=1):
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

    return hoja_id, len(asientos)


def crear_sesion_demo(session: Session, ahora: datetime | None = None) -> UsuarioDB:
    """Crea una cuenta demo aislada con empresa, terceros y asientos precargados.

    La cuenta no tiene contraseña conocida: se genera al azar y no se devuelve
    en ningún sitio, de modo que solo se puede usar mediante el token emitido
    por ``POST /auth/demo``.
    """
    ahora = ahora or clock._ahora()
    password_aleatoria = secrets.token_urlsafe(32)  # nobody la conoce

    usuario = UsuarioDB(
        email=email_demo_aleatorio(),
        nombre=NOMBRE_DEMO,
        password_hash=ph.hash(password_aleatoria),
        rol="alumno",
        activo=True,
        es_demo=True,
        creado_en=ahora,
        ultimo_acceso=ahora,
        consentimiento_rgpd_en=ahora,
    )
    session.add(usuario)
    session.flush()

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

    crear_terceros_demo(session, usuario.id, empresa.id, ahora)
    crear_hoja_demo(
        session,
        usuario.id,
        empresa.id,
        ahora,
        ASIENTOS_DEMO[:ASIENTOS_DEMO_ONECLICK],
    )
    session.commit()
    session.refresh(usuario)
    return usuario


def limpiar_demos_antiguos(
    session: Session,
    ahora: datetime | None = None,
    horas: int = DEMO_TTL_HORAS,
) -> int:
    """Borra las cuentas demo creadas hace más de ``horas`` y devuelve cuántas se han borrado.

    Se llama de forma oportunista al abrir una sesión demo: así las cuentas
    caducadas no se acumulan aunque nadie vuelva a la aplicación.
    """
    ahora = ahora or clock._ahora()
    limite = ahora - timedelta(hours=max(0, int(horas)))

    antiguos = session.scalars(
        select(UsuarioDB).where(
            UsuarioDB.es_demo.is_(True),
            UsuarioDB.creado_en < limite,
        )
    ).all()
    if not antiguos:
        return 0

    empresas_a_borrar: set[int] = set()
    for usuario in antiguos:
        for membresia in session.scalars(
            select(EmpresaUsuarioDB).where(EmpresaUsuarioDB.usuario_id == usuario.id)
        ).all():
            empresas_a_borrar.add(membresia.empresa_id)
        # El borrado del usuario arrastra en cascada hojas, asientos, líneas,
        # terceros, facturas e intentos (FK con ON DELETE CASCADE).
        session.delete(usuario)
    session.flush()

    for empresa_id in empresas_a_borrar:
        empresa = session.get(EmpresaDB, empresa_id)
        if empresa is not None:
            session.delete(empresa)
    session.commit()
    return len(antiguos)
