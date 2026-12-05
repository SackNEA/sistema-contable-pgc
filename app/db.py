"""Base de datos: Base declarativa, motor, sesión, lock y migraciones.

Extraído de ``main.py`` en la Fase R1 sin cambios de comportamiento. ``main``
reexporta ``Base``, ``motor``, ``SessionLocal``, ``get_session``,
``crear_motor`` y ``_escritura`` para no romper tests ni scripts.

Este módulo también define el catálogo de migraciones automáticas de columnas
(``MIGRACIONES``) y su aplicación idempotente (``aplicar_migraciones``). Sirve
para que una base de datos antigua (SQLite local o PostgreSQL en Neon) se
actualice al arrancar sin perder datos: cada columna nueva se añade con
``ALTER TABLE ... ADD COLUMN IF NOT EXISTS`` en PostgreSQL y con
``PRAGMA table_info`` + ``ALTER TABLE`` en SQLite.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from threading import Lock
from typing import Iterator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import DATABASE_URL

logger = logging.getLogger("classic_apunte")


class Base(DeclarativeBase):
    pass


def crear_motor(url: str) -> Engine:
    """Crea el motor aplicando PRAGMAs para SQLite o pooling para PostgreSQL."""
    kwargs = {}
    es_sqlite = url.startswith("sqlite")

    if es_sqlite:
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
    else:
        kwargs["pool_pre_ping"] = True
        kwargs["pool_size"] = int(os.environ.get("DB_POOL_SIZE", "5"))
        kwargs["max_overflow"] = int(os.environ.get("DB_MAX_OVERFLOW", "10"))

    motor = create_engine(url, **kwargs)

    if es_sqlite:

        @event.listens_for(motor, "connect")
        def _configurar_sqlite(conexion, _registro):
            cursor = conexion.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return motor


motor = crear_motor(DATABASE_URL)
SessionLocal = sessionmaker(bind=motor)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


_escritura = Lock()


# =====================================================================================
# MIGRACIONES AUTOMÁTICAS DE COLUMNAS
# =====================================================================================
# ``Base.metadata.create_all`` solo crea las tablas que faltan: nunca añade
# columnas a las tablas que ya existen. Sin este catálogo, una base de datos
# creada con una versión anterior se rompería al leer una columna nueva
# (``usuario.es_demo``, ``hoja.empresa_id``...). El catálogo recoge TODAS las
# columnas añadidas después del esquema inicial y las aplica de forma
# idempotente en cada arranque.


@dataclass(frozen=True)
class MigracionColumna:
    """Una columna que debe existir en la tabla ``tabla``.

    ``tipo_pg`` y ``tipo_sqlite`` son los fragmentos de tipo completos (con
    ``NOT NULL`` y ``DEFAULT`` si hacen falta). SQLite no admite ``ADD COLUMN``
    con columnas ``NOT NULL`` sin valor por defecto, y PostgreSQL usa
    ``FALSE`` donde SQLite usa ``0``.
    """

    tabla: str
    columna: str
    tipo_pg: str
    tipo_sqlite: str
    indice: Optional[str] = None


# Referencia a empresa: columnas heredadas que pueden quedar en NULL.
_REF_EMPRESA_PG = "INTEGER REFERENCES empresa(id) DEFAULT NULL"
_REF_EMPRESA_SQLITE = "INTEGER REFERENCES empresa(id) DEFAULT NULL"

MIGRACIONES: tuple[MigracionColumna, ...] = (
    # --- usuario -----------------------------------------------------------------
    MigracionColumna("usuario", "consentimiento_rgpd_en", "TIMESTAMP", "DATETIME"),
    MigracionColumna("usuario", "reset_token", "VARCHAR(128)", "VARCHAR(128)"),
    MigracionColumna("usuario", "reset_token_expira", "TIMESTAMP", "DATETIME"),
    MigracionColumna("usuario", "totp_secret", "VARCHAR(64)", "VARCHAR(64)"),
    MigracionColumna(
        "usuario",
        "totp_activo",
        "BOOLEAN NOT NULL DEFAULT FALSE",
        "BOOLEAN NOT NULL DEFAULT 0",
    ),
    MigracionColumna(
        "usuario",
        "es_demo",
        "BOOLEAN NOT NULL DEFAULT FALSE",
        "BOOLEAN NOT NULL DEFAULT 0",
    ),
    # --- empresa -----------------------------------------------------------------
    MigracionColumna(
        "empresa",
        "es_premium",
        "BOOLEAN NOT NULL DEFAULT FALSE",
        "BOOLEAN NOT NULL DEFAULT 0",
    ),
    # --- hoja --------------------------------------------------------------------
    # Las hojas antiguas (empresa_id NULL) se conservan: siguen perteneciendo a
    # la empresa por defecto del usuario (ver ``_filtro_empresa_id``).
    MigracionColumna(
        "hoja",
        "empresa_id",
        _REF_EMPRESA_PG,
        _REF_EMPRESA_SQLITE,
        indice="ix_hoja_empresa_id",
    ),
    # --- ejercicio ---------------------------------------------------------------
    MigracionColumna(
        "ejercicio",
        "profesor_id",
        "INTEGER REFERENCES usuario(id) DEFAULT NULL",
        "INTEGER REFERENCES usuario(id) DEFAULT NULL",
    ),
    MigracionColumna(
        "ejercicio",
        "es_borrador",
        "BOOLEAN NOT NULL DEFAULT FALSE",
        "BOOLEAN NOT NULL DEFAULT 0",
    ),
    # --- tarea_grupo -------------------------------------------------------------
    MigracionColumna("tarea_grupo", "fecha_limite", "TIMESTAMP", "DATETIME"),
    # --- factura -----------------------------------------------------------------
    MigracionColumna(
        "factura",
        "empresa_id",
        _REF_EMPRESA_PG,
        _REF_EMPRESA_SQLITE,
        indice="ix_factura_empresa_id",
    ),
    MigracionColumna("factura", "hash_registro", "VARCHAR(64)", "VARCHAR(64)"),
    MigracionColumna("factura", "hash_anterior", "VARCHAR(64)", "VARCHAR(64)"),
    # --- tercero -----------------------------------------------------------------
    MigracionColumna(
        "tercero",
        "empresa_id",
        _REF_EMPRESA_PG,
        _REF_EMPRESA_SQLITE,
        indice="ix_tercero_empresa_id",
    ),
    # --- operativa (empresa_id en todas las tablas) -------------------------------
    MigracionColumna(
        "activo_inmovilizado",
        "empresa_id",
        _REF_EMPRESA_PG,
        _REF_EMPRESA_SQLITE,
        indice="ix_activo_inmovilizado_empresa_id",
    ),
    MigracionColumna(
        "subcuenta_personalizada",
        "empresa_id",
        _REF_EMPRESA_PG,
        _REF_EMPRESA_SQLITE,
        indice="ix_subcuenta_personalizada_empresa_id",
    ),
    MigracionColumna(
        "asiento_recurrente",
        "empresa_id",
        _REF_EMPRESA_PG,
        _REF_EMPRESA_SQLITE,
        indice="ix_asiento_recurrente_empresa_id",
    ),
    MigracionColumna(
        "presupuesto_partida",
        "empresa_id",
        _REF_EMPRESA_PG,
        _REF_EMPRESA_SQLITE,
        indice="ix_presupuesto_partida_empresa_id",
    ),
    # --- auditoria ----------------------------------------------------------------
    MigracionColumna(
        "registro_actividad",
        "empresa_id",
        _REF_EMPRESA_PG,
        _REF_EMPRESA_SQLITE,
        indice="ix_registro_actividad_empresa_id",
    ),
)


def _columnas_de_tabla(
    conn, dialecto: str, tabla: str
) -> Optional[set[str]]:
    """Columnas existentes de ``tabla`` o ``None`` si la tabla no existe.

    En SQLite se usa ``PRAGMA table_info`` (y ``sqlite_master`` para saber si
    la tabla existe); en PostgreSQL se consulta ``information_schema``.
    """
    if dialecto == "postgresql":
        filas = conn.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = :tabla"
            ),
            {"tabla": tabla},
        ).fetchall()
        if filas:
            return {fila[0] for fila in filas}
        existe = conn.execute(
            text(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = current_schema() AND table_name = :tabla"
            ),
            {"tabla": tabla},
        ).fetchone()
        return set() if existe is not None else None

    # SQLite: PRAGMA + sqlite_master.
    filas = conn.execute(text(f'PRAGMA table_info("{tabla}")')).fetchall()
    if filas:
        return {fila[1] for fila in filas}
    existe = conn.execute(
        text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = :tabla"),
        {"tabla": tabla},
    ).fetchone()
    return set() if existe is not None else None


def aplicar_migraciones(engine: Engine) -> None:
    """Añade las columnas nuevas que falten, de forma idempotente.

    - PostgreSQL: ``ALTER TABLE ... ADD COLUMN IF NOT EXISTS``.
    - SQLite: ``PRAGMA table_info`` + ``ALTER TABLE ... ADD COLUMN``.

    Nunca se borra ni se reescribe data: solo se añaden columnas (con valor por
    defecto) e índices faltantes. Puede ejecutarse tantas veces como se quiera.
    """
    with engine.begin() as conn:
        dialecto = conn.dialect.name
        for migracion in MIGRACIONES:
            columnas = _columnas_de_tabla(conn, dialecto, migracion.tabla)
            if columnas is None:
                logger.warning(
                    "La tabla '%s' no existe: se omite la migración de la columna '%s'.",
                    migracion.tabla,
                    migracion.columna,
                )
                continue

            if migracion.columna not in columnas:
                if dialecto == "postgresql":
                    ddl = (
                        f'ALTER TABLE "{migracion.tabla}" '
                        f'ADD COLUMN IF NOT EXISTS "{migracion.columna}" {migracion.tipo_pg}'
                    )
                else:
                    ddl = (
                        f'ALTER TABLE "{migracion.tabla}" '
                        f'ADD COLUMN "{migracion.columna}" {migracion.tipo_sqlite}'
                    )
                conn.execute(text(ddl))
                logger.info(
                    "Migración aplicada: %s.%s",
                    migracion.tabla,
                    migracion.columna,
                )

            if migracion.indice:
                conn.execute(
                    text(
                        f'CREATE INDEX IF NOT EXISTS "{migracion.indice}" '
                        f'ON "{migracion.tabla}" ("{migracion.columna}")'
                    )
                )
