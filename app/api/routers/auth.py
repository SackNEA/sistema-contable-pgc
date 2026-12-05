"""Rutas de autenticación, RGPD y 2FA (Fase R4)."""
from app.models import (
    AsientoDB,
    EmpresaUsuarioDB,
    FacturaDB,
    HojaDB,
    IntentoEjercicioDB,
    TerceroDB,
    TokenRevocadoDB,
    UsuarioDB,
)
from app.schemas import (
    LoginIn,
    PasswordRecuperarIn,
    PasswordRestablecerIn,
    TokenDemoOut,
    TokenOut,
    TotpActivarIn,
    TotpConfigurarOut,
    TotpDesactivarIn,
    UsuarioEliminarIn,
    UsuarioOut,
    UsuarioRegistroIn,
)
from app.services import (
    _asientos_anuladores_hoja,
    _iso,
    _serializar_factura,
    _serializar_hoja,
    _serializar_tercero,
    crear_sesion_demo,
    limpiar_demos_antiguos,
)
from app.services.email import construir_enlace_recuperacion, enviar_email_recuperacion
from app.api.deps import get_usuario_actual
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    _get_active_secret_key,
    _get_token_minutos,
    auth_bearer_scheme,
    demo_rate_limiter,
    hash_reset_token,
    login_rate_limiter,
    password_reset_confirm_rate_limiter,
    password_reset_rate_limiter,
    ph,
    registro_rate_limiter,
)
from app.core.config import modo_demo_enabled, modo_recuperacion_password
from app.db import _escritura, get_session
from app.core import clock
from argon2.exceptions import InvalidHashError
from argon2.exceptions import VerifyMismatchError
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from fastapi import APIRouter
from fastapi import Body
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Request
from fastapi import status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from jwt.exceptions import PyJWTError
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload
import base64
import hashlib
import hmac
import jwt
import logging
import re
import secrets
import struct
import time
import urllib.parse
from typing import Optional
logger = logging.getLogger("classic_apunte")

router = APIRouter()


@router.post("/auth/registro", status_code=status.HTTP_201_CREATED, response_model=UsuarioOut, summary="Registrar nuevo usuario")
def registrar_usuario(
    datos: UsuarioRegistroIn,
    request: Request,
    session: Session = Depends(get_session),
):
    # A1: límite de altas por email+IP para frenar el registro masivo de cuentas.
    client_ip = request.client.host if request.client else "127.0.0.1"
    bloqueado, retry_after = registro_rate_limiter.is_blocked(datos.email, client_ip)
    if bloqueado:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados registros desde esta ubicación. Inténtelo más tarde.",
            headers={"Retry-After": str(retry_after)},
        )
    registro_rate_limiter.record_failure(datos.email, client_ip)

    email = datos.email
    existente = session.scalar(select(UsuarioDB).where(UsuarioDB.email == email))
    if existente is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El correo electrónico ya está registrado",
        )

    hash_pw = ph.hash(datos.password)
    ahora = clock._ahora()
    if not datos.aceptaPrivacidad:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Debe aceptar la política de privacidad y el tratamiento de datos para registrarse",
        )

    nuevo_usuario = UsuarioDB(
        email=email,
        nombre=datos.nombre,
        password_hash=hash_pw,
        rol="alumno",
        activo=True,
        creado_en=ahora,
        ultimo_acceso=None,
        consentimiento_rgpd_en=ahora if datos.aceptaPrivacidad else None,
    )
    session.add(nuevo_usuario)
    session.commit()
    session.refresh(nuevo_usuario)
    return nuevo_usuario


@router.post("/auth/login", response_model=TokenOut, summary="Iniciar sesión y obtener JWT")
async def login(
    request: Request,
    session: Session = Depends(get_session),
):
    content_type = request.headers.get("content-type", "")
    email = ""
    # Valor por defecto vacío: no es un secreto.
    password = ""  # nosec B105

    if "application/json" in content_type:
        try:
            data = await request.json()
            login_data = LoginIn.model_validate(data)
            email = login_data.email
            password = login_data.password
        except Exception:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Datos de inicio de sesión inválidos")
    elif "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        raw_email = form.get("username") or form.get("email")
        raw_pwd = form.get("password")
        if not raw_email or not raw_pwd:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Faltan credenciales")
        try:
            login_data = LoginIn(email=str(raw_email), password=str(raw_pwd))
            email = login_data.email
            password = login_data.password
        except Exception:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Formato de credenciales inválido")
    else:
        try:
            data = await request.json()
            login_data = LoginIn.model_validate(data)
            email = login_data.email
            password = login_data.password
        except Exception:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Formato de contenido no soportado")

    codigo_2fa = None
    if "application/json" in content_type:
        try:
            codigo_2fa = login_data.codigo2fa
        except Exception:  # nosec B110
            # El segundo factor es opcional.
            pass
    elif "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        try:
            codigo_2fa = form.get("codigo2fa") or form.get("codigo_2fa")
        except Exception:  # nosec B110
            # El segundo factor es opcional.
            pass

    client_ip = request.client.host if request.client else "127.0.0.1"
    bloqueado, retry_after = login_rate_limiter.is_blocked(email, client_ip)
    if bloqueado:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados intentos fallidos. Inténtelo más tarde.",
            headers={"Retry-After": str(retry_after)},
        )

    user = session.scalar(select(UsuarioDB).where(UsuarioDB.email == email))

    if user is None or not user.activo:
        try:
            # Verificación contra un hash señuelo: iguala el tiempo de respuesta
            # para no revelar por tiempo si el email existe.
            ph.verify(DUMMY_PASSWORD_HASH, password)
        except Exception:  # nosec B110
            # La verificación señuelo siempre falla: es el comportamiento esperado.
            pass
        login_rate_limiter.record_failure(email, client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas",
        )

    try:
        ph.verify(user.password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        login_rate_limiter.record_failure(email, client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas",
        )
    except Exception:
        login_rate_limiter.record_failure(email, client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas",
        )

    if ph.check_needs_rehash(user.password_hash):
        user.password_hash = ph.hash(password)

    # TOTP-CHECK-INICIO
    if user.totp_activo:
        if not codigo_2fa:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="2FA_REQUERIDO",
            )
        if not _verificar_totp(user.totp_secret, str(codigo_2fa)):
            login_rate_limiter.record_failure(email, client_ip)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Código 2FA incorrecto o expirado",
            )
    # TOTP-CHECK-FIN

    login_rate_limiter.record_success(email, client_ip)

    ahora_dt = clock._ahora()
    user.ultimo_acceso = ahora_dt
    session.commit()

    token_minutos = _get_token_minutos()
    # El JWT se valida con el reloj real: no usar clock._ahora() (los tests lo falsean)
    emitido = datetime.now(timezone.utc)
    caduca = emitido + timedelta(minutes=token_minutos)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "rol": user.rol,
        "jti": secrets.token_hex(16),
        "iat": int(emitido.timestamp()),
        "exp": int(caduca.timestamp()),
    }
    token = jwt.encode(payload, _get_active_secret_key(), algorithm="HS256")
    return {
        # JWT generado en tiempo de ejecución: no es un secreto hardcodeado.
        "access_token": token,  # nosec B105
        "token_type": "bearer",
        "expires_in": token_minutos * 60,
    }


@router.post("/auth/demo", response_model=TokenDemoOut, summary="Abrir una sesión de Modo Demo (sin registro)")
def abrir_sesion_demo(
    request: Request,
    session: Session = Depends(get_session),
):
    """Abre una sesión de demostración en 1 clic, sin registro ni contraseña.

    La cuenta creada está aislada (empresa, terceros y diario propios),
    marcada como demo (``es_demo``) y se elimina automáticamente 24 h después.
    """
    if not modo_demo_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El Modo Demo no está disponible en esta instalación.",
        )

    client_ip = request.client.host if request.client else "127.0.0.1"
    bloqueado, retry_after = demo_rate_limiter.is_blocked(client_ip)
    if bloqueado:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiadas sesiones demo desde esta ubicación. Inténtalo más tarde.",
            headers={"Retry-After": str(retry_after)},
        )
    demo_rate_limiter.record(client_ip)

    ahora = clock._ahora()
    with _escritura:
        # Limpieza oportunista: las cuentas demo de más de 24 h se eliminan.
        limpiar_demos_antiguos(session, ahora)
        usuario = crear_sesion_demo(session, ahora)

    token_minutos = _get_token_minutos()
    # El JWT se valida con el reloj real: no usar clock._ahora() (los tests lo falsean)
    emitido = datetime.now(timezone.utc)
    caduca = emitido + timedelta(minutes=token_minutos)
    payload = {
        "sub": str(usuario.id),
        "email": usuario.email,
        "rol": usuario.rol,
        "es_demo": True,
        "jti": secrets.token_hex(16),
        "iat": int(emitido.timestamp()),
        "exp": int(caduca.timestamp()),
    }
    token = jwt.encode(payload, _get_active_secret_key(), algorithm="HS256")
    return {
        # JWT generado en tiempo de ejecución: no es un secreto hardcodeado.
        "access_token": token,  # nosec B105
        "token_type": "bearer",
        "expires_in": token_minutos * 60,
        "es_demo": True,
    }


@router.post("/auth/logout", summary="Cerrar sesión y revocar el token actual")
def cerrar_sesion(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(auth_bearer_scheme),
    session: Session = Depends(get_session),
):
    """Añade el ``jti`` del token a la lista de revocados.

    A partir de este momento ``get_usuario_actual`` rechaza el token aunque su
    ``exp`` siga vigente.
    """
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación no proporcionado o inválido",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            credentials.credentials,
            _get_active_secret_key(),
            algorithms=["HS256"],
        )
    except PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o manipulado",
            headers={"WWW-Authenticate": "Bearer"},
        )

    jti = payload.get("jti")
    if not jti:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El token no contiene identificador de sesión (jti)",
        )

    exp = payload.get("exp")
    if exp:
        expira_en = datetime.fromtimestamp(int(exp), tz=timezone.utc).replace(tzinfo=None)
    else:
        expira_en = clock._ahora() + timedelta(minutes=_get_token_minutos())

    with _escritura:
        # Limpieza oportunista de revocaciones ya caducadas.
        session.query(TokenRevocadoDB).filter(
            TokenRevocadoDB.expira_en < clock._ahora()
        ).delete(synchronize_session=False)
        if session.get(TokenRevocadoDB, str(jti)) is None:
            session.add(
                TokenRevocadoDB(
                    jti=str(jti),
                    expira_en=expira_en,
                    revocado_en=clock._ahora(),
                )
            )
        session.commit()

    return {"mensaje": "Sesión cerrada correctamente."}


@router.get("/auth/me", response_model=UsuarioOut, summary="Obtener perfil del usuario autenticado")
def obtener_perfil(usuario: UsuarioDB = Depends(get_usuario_actual)):
    return usuario


@router.delete("/auth/me", summary="Eliminar cuenta de usuario (RGPD)")
def eliminar_cuenta(
    datos: UsuarioEliminarIn = Body(...),
    usuario_actual: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    try:
        ph.verify(usuario_actual.password_hash, datos.password)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Contraseña incorrecta",
        )

    session.delete(usuario_actual)
    session.commit()
    return {"eliminada": True}


@router.post("/auth/recuperar-password", summary="Solicitar restablecimiento de contraseña")
def solicitar_recuperacion_password(
    datos: PasswordRecuperarIn,
    request: Request,
    session: Session = Depends(get_session),
):
    """Genera token temporal de recuperación si el email existe (anti-enumeración).

    El token nunca se registra en logs ni se guarda en claro en la base de datos:
    solo se persiste su hash SHA-256. En modo ``dev`` se devuelve ``dev_token``
    en la respuesta para poder probar el flujo sin servidor de correo; en
    producción/Render ese campo no se expone nunca.
    """
    mensaje_estandar = {"mensaje": "Si el correo está registrado, recibirás un enlace para restablecer tu contraseña."}

    client_ip = request.client.host if request.client else "127.0.0.1"
    bloqueado, retry_after = password_reset_rate_limiter.is_blocked(datos.email, client_ip)
    if bloqueado:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiadas solicitudes de recuperación. Inténtelo más tarde.",
            headers={"Retry-After": str(retry_after)},
        )
    password_reset_rate_limiter.record_failure(datos.email, client_ip)

    with _escritura:
        usuario = session.scalar(select(UsuarioDB).where(UsuarioDB.email == datos.email))
        if usuario is None or not usuario.activo:
            return mensaje_estandar

        # Token seguro de 32 bytes en formato URL (caduca en 15 minutos).
        token = secrets.token_urlsafe(32)
        usuario.reset_token = hash_reset_token(token)
        usuario.reset_token_expira = clock._ahora() + timedelta(minutes=15)
        session.commit()

    modo = modo_recuperacion_password()
    if modo == "email":
        # El token solo se entrega por correo: nunca se registra en los logs ni
        # se devuelve en la respuesta (anti-enumeración de correos).
        enlace = construir_enlace_recuperacion(token)
        if enviar_email_recuperacion(usuario.email, enlace):
            logger.info("Correo de recuperación de contraseña enviado.")
        else:
            logger.warning(
                "No se pudo enviar el correo de recuperación: revisa la "
                "configuración del proveedor de correo."
            )
        return mensaje_estandar

    respuesta = dict(mensaje_estandar)
    respuesta["dev_token"] = token
    return respuesta


@router.post("/auth/restablecer-password", summary="Establecer nueva contraseña mediante token")
def restablecer_password(
    datos: PasswordRestablecerIn,
    request: Request,
    session: Session = Depends(get_session),
):
    """Valida el token de un solo uso y actualiza la contraseña con Argon2id."""
    client_ip = request.client.host if request.client else "127.0.0.1"
    bloqueado, retry_after = password_reset_confirm_rate_limiter.is_blocked("reset", client_ip)
    if bloqueado:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados intentos de restablecimiento. Inténtelo más tarde.",
            headers={"Retry-After": str(retry_after)},
        )

    with _escritura:
        ahora = clock._ahora()
        usuario = session.scalar(
            select(UsuarioDB).where(
                UsuarioDB.reset_token == hash_reset_token(datos.token),
                UsuarioDB.reset_token_expira >= ahora,
            )
        )
        if usuario is None or not usuario.activo:
            password_reset_confirm_rate_limiter.record_failure("reset", client_ip)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El enlace de recuperación no es válido o ha expirado.",
            )

        # Actualizar contraseña con hash Argon2id y destruir el token.
        usuario.password_hash = ph.hash(datos.nuevaPassword)
        usuario.reset_token = None
        usuario.reset_token_expira = None
        session.commit()

    password_reset_confirm_rate_limiter.record_success("reset", client_ip)
    return {"mensaje": "Contraseña restablecida con éxito. Ya puedes iniciar sesión."}


@router.get("/auth/exportar-datos", summary="Exportar todos mis datos personales y contables (Art. 20 RGPD)")
def exportar_mis_datos_rgpd(
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    """Devuelve un volcado íntegro de todos los datos del usuario en formato JSON estructurado."""
    # 1. Datos personales de perfil
    perfil = {
        "id": usuario.id,
        "email": usuario.email,
        "nombre": usuario.nombre,
        "rol": usuario.rol,
        "creadoEn": _iso(usuario.creado_en),
        "ultimoAcceso": _iso(usuario.ultimo_acceso) if usuario.ultimo_acceso else None,
        "consentimientoRgpdEn": _iso(usuario.consentimiento_rgpd_en) if usuario.consentimiento_rgpd_en else None,
        "dobleFactorActivo": usuario.totp_activo,
    }

    # 2. Empresas asociadas
    membresias = session.scalars(
        select(EmpresaUsuarioDB)
        .where(EmpresaUsuarioDB.usuario_id == usuario.id)
        .options(selectinload(EmpresaUsuarioDB.empresa))
    ).all()
    empresas = [
        {
            "id": m.empresa.id,
            "nombre": m.empresa.nombre,
            "rol": m.rol,
            "esPremium": getattr(m.empresa, "es_premium", False),
            "creadaEn": _iso(m.empresa.creada_en),
        }
        for m in membresias
    ]

    # 3. Hojas contables, asientos y líneas
    hojas_db = session.scalars(
        select(HojaDB)
        .where(HojaDB.usuario_id == usuario.id)
        .options(selectinload(HojaDB.asientos).selectinload(AsientoDB.lineas))
        .order_by(HojaDB.id.asc())
    ).all()
    hojas = [_serializar_hoja(h) for h in hojas_db]

    # 4. Terceros (clientes y proveedores)
    terceros_db = session.scalars(
        select(TerceroDB).where(TerceroDB.usuario_id == usuario.id).order_by(TerceroDB.subcuenta.asc())
    ).all()
    terceros = [_serializar_tercero(t) for t in terceros_db]

    # 5. Facturas
    facturas_db = session.scalars(
        select(FacturaDB).where(FacturaDB.usuario_id == usuario.id).options(selectinload(FacturaDB.tercero))
    ).all()
    anuladores_set = set()
    for h in hojas_db:
        anuladores_set.update(_asientos_anuladores_hoja(session, h.pk))
    facturas = [_serializar_factura(f, anulada=(f.asiento_num in anuladores_set)) for f in facturas_db]

    # 6. Intentos educativos
    intentos_db = session.scalars(
        select(IntentoEjercicioDB).where(IntentoEjercicioDB.alumno_id == usuario.id)
    ).all()
    intentos = [
        {
            "ejercicioId": i.ejercicio_id,
            "correcto": i.correcto,
            "erroresCount": i.errores_count,
            "fecha": _iso(i.creado_en),
        }
        for i in intentos_db
    ]

    payload_exportacion = {
        "entidad": "Classic Apunte",
        "normativa": "Reglamento General de Protección de Datos (RGPD UE 2016/679 - Art. 20)",
        "fechaExportacion": _iso(clock._ahora()),
        "perfil": perfil,
        "empresas": empresas,
        "hojasContables": hojas,
        "terceros": terceros,
        "facturas": facturas,
        "intentosAprender": intentos,
    }

    return JSONResponse(
        content=jsonable_encoder(payload_exportacion),
        headers={
            "Content-Disposition": f'attachment; filename="mis_datos_classic_apunte_{usuario.id}.json"'
        },
    )


def _generar_totp_secret() -> str:
    raw = secrets.token_bytes(20)
    return base64.b32encode(raw).decode("ascii").replace("=", "")


def _calcular_totp(secret_b32: str, intervalo: int) -> str:
    s = secret_b32.strip().upper()
    pad = (8 - (len(s) % 8)) % 8
    key = base64.b32decode(s + "=" * pad)
    msg = struct.pack(">Q", intervalo)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_bin = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{code_bin % 1_000_000:06d}"


def _verificar_totp(secret_b32: str, codigo: str) -> bool:
    if not secret_b32 or not codigo:
        return False
    c_limpio = str(codigo).strip()
    if not re.match(r"^\d{6}$", c_limpio):
        return False
    ahora_ts = int(time.time() // 30)
    for delta in (-1, 0, 1):
        try:
            if hmac.compare_digest(_calcular_totp(secret_b32, ahora_ts + delta), c_limpio):
                return True
        except Exception:
            return False
    return False


@router.get("/auth/2fa/configurar", response_model=TotpConfigurarOut, summary="Generar secreto TOTP para configurar 2FA")
def configurar_2fa(
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        nuevo_secreto = _generar_totp_secret()
        usuario.totp_secret = nuevo_secreto
        usuario.totp_activo = False
        session.commit()

    nombre_app = "Classic Apunte"
    email_enc = urllib.parse.quote(usuario.email)
    issuer_enc = urllib.parse.quote(nombre_app)
    otpauth_url = f"otpauth://totp/{issuer_enc}:{email_enc}?secret={nuevo_secreto}&issuer={issuer_enc}&algorithm=SHA1&digits=6&period=30"

    return {
        "secret": nuevo_secreto,
        "otpauthUrl": otpauth_url,
    }


@router.post("/auth/2fa/activar", summary="Confirmar código y activar 2FA")
def activar_2fa(
    datos: TotpActivarIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    with _escritura:
        if not usuario.totp_secret:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Primero debes solicitar la configuración de 2FA",
            )
        if not _verificar_totp(usuario.totp_secret, datos.codigo):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Código de autenticación incorrecto o expirado",
            )
        usuario.totp_activo = True
        session.commit()

    return {"activo": True, "mensaje": "Autenticación en dos factores activada con éxito"}


@router.post("/auth/2fa/desactivar", summary="Desactivar 2FA")
def desactivar_2fa(
    datos: TotpDesactivarIn,
    usuario: UsuarioDB = Depends(get_usuario_actual),
    session: Session = Depends(get_session),
):
    try:
        ph.verify(usuario.password_hash, datos.password)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Contraseña incorrecta",
        )

    with _escritura:
        if not usuario.totp_activo or not usuario.totp_secret:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El doble factor no está activo en esta cuenta",
            )
        if not _verificar_totp(usuario.totp_secret, datos.codigo):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Código de autenticación incorrecto o expirado",
            )
        usuario.totp_activo = False
        usuario.totp_secret = None
        session.commit()

    return {"activo": False, "mensaje": "Autenticación en dos factores desactivada"}
