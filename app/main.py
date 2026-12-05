"""Aplicación FastAPI de Classic Apunte (Fase R5).

Concentra el ciclo de vida, CORS, los manejadores globales de excepciones y el
registro de routers. La raíz conserva ``main.py`` como fachada mínima para que
``uvicorn main:app`` y los tests sigan funcionando sin cambios.
"""
from __future__ import annotations

import logging
import os
import warnings
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SAWarning

from app.api.routers import (
    aprender as _aprender_router,
    auth as _auth_router,
    diario as _diario_router,
    empresas as _empresas_router,
    facturas as _facturas_router,
    fiscal as _fiscal_router,
    glosario as _glosario_router,
    ia as _ia_router,
    inmovilizado as _inmovilizado_router,
    operaciones as _operaciones_router,
    profesor as _profesor_router,
    pwa as _pwa_router,
    terceros as _terceros_router,
)
from app.core.config import ALLOWED_ORIGINS, DATA_DIR, es_produccion
from app.core.middleware import (
    MAX_BODY_BYTES,
    LimiteCuerpoMiddleware,
    aplicar_cabeceras_seguridad,
)
from app.db import Base, SessionLocal, motor
from app.services import cargar_ejercicios, limpiar_demos_antiguos

warnings.filterwarnings(
    "ignore",
    message=r".*does \*not\* support Decimal objects natively.*",
    category=SAWarning,
)

logger = logging.getLogger("classic_apunte")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    sec = os.environ.get("SECRET_KEY", "")

    # A4: fail-closed también cuando RENDER=true, aunque ENVIRONMENT no sea
    # "production". Sin SECRET_KEY fuerte no se arranca.
    if es_produccion():
        if not sec or len(sec) < 32:
            raise RuntimeError(
                "Configuración no segura: SECRET_KEY debe estar configurada y tener al menos 32 caracteres en entorno de producción/Render."
            )
        origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
        if "*" in origins:
            raise RuntimeError(
                "Configuración no segura: ALLOWED_ORIGINS no puede contener '*' en entorno de producción/Render."
            )
    else:
        if not sec or len(sec) < 32:
            logger.warning(
                "SECRET_KEY no configurada o menor a 32 caracteres. Usando clave temporal aleatoria para desarrollo."
            )

    Base.metadata.create_all(motor)

    # Migración automática de columnas para producción (PostgreSQL en Neon y SQLite local)
    with motor.begin() as conn:
        dialecto = conn.dialect.name
        if dialecto == "postgresql":
            conn.execute(text("ALTER TABLE ejercicio ADD COLUMN IF NOT EXISTS profesor_id INTEGER REFERENCES usuario(id);"))
            conn.execute(text("ALTER TABLE ejercicio ADD COLUMN IF NOT EXISTS es_borrador BOOLEAN NOT NULL DEFAULT FALSE;"))
            conn.execute(text("ALTER TABLE empresa ADD COLUMN IF NOT EXISTS es_premium BOOLEAN NOT NULL DEFAULT FALSE;"))
            conn.execute(text("ALTER TABLE usuario ADD COLUMN IF NOT EXISTS consentimiento_rgpd_en TIMESTAMP;"))
            conn.execute(text("ALTER TABLE usuario ADD COLUMN IF NOT EXISTS reset_token VARCHAR(128);"))
            conn.execute(text("ALTER TABLE usuario ADD COLUMN IF NOT EXISTS reset_token_expira TIMESTAMP;"))
            conn.execute(text("ALTER TABLE usuario ADD COLUMN IF NOT EXISTS es_demo BOOLEAN NOT NULL DEFAULT FALSE;"))
            conn.execute(text("ALTER TABLE tarea_grupo ADD COLUMN IF NOT EXISTS fecha_limite TIMESTAMP;"))
            conn.execute(text("ALTER TABLE factura ADD COLUMN IF NOT EXISTS hash_registro VARCHAR(64);"))
            conn.execute(text("ALTER TABLE factura ADD COLUMN IF NOT EXISTS hash_anterior VARCHAR(64);"))
        elif dialecto == "sqlite":
            cols = [r[1] for r in conn.execute(text("PRAGMA table_info(ejercicio);")).fetchall()]
            if "profesor_id" not in cols:
                conn.execute(text("ALTER TABLE ejercicio ADD COLUMN profesor_id INTEGER REFERENCES usuario(id);"))
            if "es_borrador" not in cols:
                conn.execute(text("ALTER TABLE ejercicio ADD COLUMN es_borrador BOOLEAN NOT NULL DEFAULT 0;"))
            cols_emp = [r[1] for r in conn.execute(text("PRAGMA table_info(empresa);")).fetchall()]
            if "es_premium" not in cols_emp:
                conn.execute(text("ALTER TABLE empresa ADD COLUMN es_premium BOOLEAN NOT NULL DEFAULT 0;"))
            cols_usr = [r[1] for r in conn.execute(text("PRAGMA table_info(usuario);")).fetchall()]
            if "consentimiento_rgpd_en" not in cols_usr:
                conn.execute(text("ALTER TABLE usuario ADD COLUMN consentimiento_rgpd_en DATETIME;"))
            if "reset_token" not in cols_usr:
                conn.execute(text("ALTER TABLE usuario ADD COLUMN reset_token VARCHAR(128);"))
            if "reset_token_expira" not in cols_usr:
                conn.execute(text("ALTER TABLE usuario ADD COLUMN reset_token_expira DATETIME;"))
            if "es_demo" not in cols_usr:
                conn.execute(text("ALTER TABLE usuario ADD COLUMN es_demo BOOLEAN NOT NULL DEFAULT 0;"))
            cols_tg = [r[1] for r in conn.execute(text("PRAGMA table_info(tarea_grupo);")).fetchall()]
            if "fecha_limite" not in cols_tg:
                conn.execute(text("ALTER TABLE tarea_grupo ADD COLUMN fecha_limite DATETIME;"))
            cols_fac = [r[1] for r in conn.execute(text("PRAGMA table_info(factura);")).fetchall()]
            if "hash_registro" not in cols_fac:
                conn.execute(text("ALTER TABLE factura ADD COLUMN hash_registro VARCHAR(64);"))
            if "hash_anterior" not in cols_fac:
                conn.execute(text("ALTER TABLE factura ADD COLUMN hash_anterior VARCHAR(64);"))

    ruta_ejercicios = os.environ.get(
        "EJERCICIOS_JSON", str(DATA_DIR / "ejercicios.json")
    )
    if os.path.exists(ruta_ejercicios):
        with SessionLocal() as session:
            cargar_ejercicios(session, ruta_ejercicios)
    else:
        logger.warning("No se encontró el archivo de ejercicios en '%s'", ruta_ejercicios)

    # Limpieza de las cuentas del Modo Demo caducadas (más de 24 h). Se hace al
    # arrancar para que no se acumulen aunque nadie vuelva a usar el modo demo.
    try:
        with SessionLocal() as session:
            demos_borradas = limpiar_demos_antiguos(session)
            if demos_borradas:
                logger.info("Cuentas del Modo Demo eliminadas: %s", demos_borradas)
    except Exception:
        logger.warning("No se pudieron limpiar las cuentas antiguas del Modo Demo", exc_info=True)

    yield


def create_app() -> FastAPI:
    """Construye la app con CORS, manejadores globales y todos los routers."""
    produccion = es_produccion()
    docs_url = None if produccion else "/docs"
    redoc_url = None if produccion else "/redoc"

    app = FastAPI(
        title="API Sistema Contable PGC",
        lifespan=lifespan,
        docs_url=docs_url,
        redoc_url=redoc_url,
    )

    if produccion and "*" in ALLOWED_ORIGINS:
        raise RuntimeError(
            "Configuración no segura: ALLOWED_ORIGINS no puede contener '*' en entorno de producción/Render."
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=False if "*" in ALLOWED_ORIGINS else True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After"],
    )

    # A2: corta cuerpos gigantes antes de que lleguen a los endpoints.
    app.add_middleware(LimiteCuerpoMiddleware, max_bytes=MAX_BODY_BYTES)

    @app.middleware("http")
    async def _cabeceras_seguridad(request: Request, call_next):
        """A3: cabeceras defensivas + CSP en modo Report-Only."""
        response = await call_next(request)
        aplicar_cabeceras_seguridad(response)
        return response

    @app.middleware("http")
    async def _no_store_auth(request: Request, call_next):
        """C6: las respuestas de autenticación no deben quedar en caché."""
        response = await call_next(request)
        if request.url.path.startswith("/auth/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        errores_limpios = []
        for err in exc.errors():
            err_dict = dict(err)
            err_dict.pop("input", None)
            err_dict.pop("ctx", None)
            errores_limpios.append(err_dict)

        return JSONResponse(
            status_code=422,
            content={
                "error": "Error de validación en la petición",
                "detail": jsonable_encoder(errores_limpios),
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.error("Error 500 no controlado en %s: %s", request.url.path, exc, exc_info=True)
        contenido = {
            "error": "Error interno del servidor",
            "detail": "Ha ocurrido un error inesperado al procesar la solicitud.",
        }
        if not produccion:
            contenido["tipo"] = type(exc).__name__

        return JSONResponse(
            status_code=500,
            content=contenido,
        )

    # Mismo orden que tenían las rutas cuando vivían en main.py.
    app.include_router(_pwa_router.router)
    app.include_router(_auth_router.router)
    app.include_router(_empresas_router.router)
    app.include_router(_diario_router.router)
    app.include_router(_terceros_router.router)
    app.include_router(_facturas_router.router)
    app.include_router(_inmovilizado_router.router)
    app.include_router(_operaciones_router.router)
    app.include_router(_fiscal_router.router)
    app.include_router(_ia_router.router)
    app.include_router(_glosario_router.router)
    app.include_router(_aprender_router.router)
    app.include_router(_profesor_router.router)
    return app


app = create_app()
