"""Dependencias de autenticación y multi-tenancy (Fase R4)."""
from app.models import TokenRevocadoDB, UsuarioDB
from app.services import _empresa_por_defecto_id, _exigir_rol_empresa
from app.core.security import _get_active_secret_key, auth_bearer_scheme
from app.db import get_session
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Header
from fastapi import Request
from fastapi import status
from fastapi.security import HTTPAuthorizationCredentials
from jwt.exceptions import ExpiredSignatureError
from jwt.exceptions import PyJWTError
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import Optional
import jwt

def validar_token_usuario(
    credentials: Optional[HTTPAuthorizationCredentials],
    session: Session,
) -> UsuarioDB:
    """Valida token Bearer y devuelve el usuario activo."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación no proporcionado o inválido",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    secret_key = _get_active_secret_key()

    try:
        payload = jwt.decode(token, secret_key, algorithms=["HS256"])
    except ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="El token ha expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o manipulado",
            headers={"WWW-Authenticate": "Bearer"},
        )

    jti = payload.get("jti")
    if jti and session.get(TokenRevocadoDB, str(jti)) is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="El token ha sido revocado. Inicia sesión de nuevo.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token sin identificador de usuario válido",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        uid = int(user_id)
    except (ValueError, TypeError):
        uid = None

    user = None
    if "email" in payload:
        user = session.scalar(select(UsuarioDB).where(UsuarioDB.email == payload["email"]))
    if user is None and uid is not None:
        user = session.get(UsuarioDB, uid)

    if user is None or not user.activo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario no encontrado o inactivo",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


def get_usuario_actual(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(auth_bearer_scheme),
    session: Session = Depends(get_session),
) -> UsuarioDB:
    return validar_token_usuario(credentials, session)


def exigir_no_demo(usuario: UsuarioDB = Depends(get_usuario_actual)) -> UsuarioDB:
    """Bloquea las cuentas del Modo Demo en funciones de profesor o administración.

    El Modo Demo es para explorar la aplicación (Diario, Aprende, IA): no da
    acceso a grupos de clase, miembros de empresa ni gestión del rol.
    """
    if getattr(usuario, "es_demo", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "El Modo Demo no permite usar funciones de profesor ni de "
                "administración. Crea una cuenta para usarlas."
            ),
        )
    return usuario


def _empresa_id_de_cabecera(
    x_empresa_id: Optional[str] = Header(None, alias="X-Empresa-Id"),
) -> int:
    if not x_empresa_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cabecera X-Empresa-Id requerida",
        )
    try:
        val = int(str(x_empresa_id).strip())
        if val <= 0:
            raise ValueError()
        return val
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cabecera X-Empresa-Id debe ser un número entero positivo",
        )


def empresa_id_para_escritura(
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    x_empresa_id: Optional[str] = Header(None, alias="X-Empresa-Id"),
) -> int:
    # Sin cabecera = empresa por defecto, para que la pantalla actual siga funcionando;
    # se quitará cuando la pantalla mande siempre la cabecera.
    if x_empresa_id is not None and str(x_empresa_id).strip() != "":
        eid = _empresa_id_de_cabecera(x_empresa_id)
        _exigir_rol_empresa(session, usuario.id, eid, {"admin", "contable"})
        return eid
    return _empresa_por_defecto_id(session, usuario.id)


def empresa_id_para_lectura(
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
    x_empresa_id: Optional[str] = Header(None, alias="X-Empresa-Id"),
) -> int:
    """Empresa activa para endpoints de solo lectura (admin, contable o lector)."""
    if x_empresa_id is not None and str(x_empresa_id).strip() != "":
        eid = _empresa_id_de_cabecera(x_empresa_id)
        _exigir_rol_empresa(session, usuario.id, eid, {"admin", "contable", "lector"})
        return eid
    return _empresa_por_defecto_id(session, usuario.id)


def get_usuario_opcional(
    request: Request,
    session: Session = Depends(get_session),
) -> Optional[UsuarioDB]:
    """Retorna el usuario si hay token válido o mock en tests; si no, None."""
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        try:
            creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
            return validar_token_usuario(creds, session)
        except Exception:
            return None
    if get_usuario_actual in request.app.dependency_overrides:
        override = request.app.dependency_overrides[get_usuario_actual]
        return override()
    return None
