"""Base de datos: Base declarativa, motor, sesión y lock de escritura.

Extraído de ``main.py`` en la Fase R1 sin cambios de comportamiento. ``main``
reexporta ``Base``, ``motor``, ``SessionLocal``, ``get_session``,
``crear_motor`` y ``_escritura`` para no romper tests ni scripts.
"""
from __future__ import annotations

import os
from threading import Lock
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import DATABASE_URL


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
