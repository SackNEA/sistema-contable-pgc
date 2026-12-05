"""Rutas de la PWA: página principal, health, manifest y service worker (Fase R4)."""
from app.services import _iso
from app.db import get_session
from app.core import clock
from app.core.config import ENVIRONMENT, FRONTEND_DIR, es_produccion
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
import logging
logger = logging.getLogger("classic_apunte")

router = APIRouter()


HTML_PRINCIPAL = FRONTEND_DIR / "plan_general_contable.html"


@router.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
async def pagina_principal():
    if not HTML_PRINCIPAL.exists():
        raise HTTPException(status_code=404, detail="No se encontró plan_general_contable.html en frontend/")
    return FileResponse(
        HTML_PRINCIPAL,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


@router.get("/ping", summary="Comprobación de vida del servidor (sin tocar la base de datos)")
def ping():
    """Responde ``{"ok": true}`` sin consultar la base de datos.

    Sirve para el ``HEALTHCHECK`` de Docker: si la base de datos tardase en
    responder, el contenedor se reiniciaría en bucle. Este endpoint solo
    comprueba que el proceso de la aplicación está vivo.
    """
    return {"ok": True}


@router.get("/health", summary="Chequeo de salud del servidor y estado de conexión a Neon/PostgreSQL")
def chequeo_salud(session: Session = Depends(get_session)):
    """Responde con el estado del servidor y valida conectividad con la base de datos."""
    db_ok = False
    try:
        session.execute(text("SELECT 1")).scalar()
        db_ok = True
    except Exception as e:
        logger.error("Error de conexión a la base de datos en /health: %s", e)

    # A2: en producción no se revela el entorno, el nombre interno de la app ni
    # el estado exacto de la base de datos más allá de "ok"/"degraded".
    respuesta = {
        "status": "ok" if db_ok else "degraded",
        "timestamp": _iso(clock._ahora()),
    }
    if not es_produccion():
        respuesta.update(
            {
                "app": "Classic Apunte",
                "entorno": ENVIRONMENT,
                "database": "connected" if db_ok else "disconnected",
            }
        )
    return respuesta


MANIFEST_PATH = FRONTEND_DIR / "manifest.json"


SW_PATH = FRONTEND_DIR / "sw.js"


@router.get("/manifest.json", include_in_schema=False)
def pwa_manifest():
    if not MANIFEST_PATH.exists():
        raise HTTPException(status_code=404, detail="manifest.json no encontrado")
    return FileResponse(MANIFEST_PATH, media_type="application/manifest+json")


@router.get("/sw.js", include_in_schema=False)
def pwa_service_worker():
    if not SW_PATH.exists():
        raise HTTPException(status_code=404, detail="sw.js no encontrado")
    return FileResponse(SW_PATH, media_type="application/javascript")
