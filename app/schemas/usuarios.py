"""Schemas de usuarios, autenticación y 2FA (Fase R2)."""
import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UsuarioRegistroIn(BaseModel):
    email: EmailStr = Field(description="Correo electrónico válido")
    password: str = Field(min_length=8, max_length=128, description="Contraseña entre 8 y 128 caracteres")
    nombre: Optional[str] = Field(default=None, max_length=100, description="Nombre completo opcional")
    aceptaPrivacidad: bool = Field(default=True, description="Consentimiento de la política de privacidad RGPD")

    @field_validator("email", mode="before")
    @classmethod
    def _normalizar_email(cls, v: str) -> str:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    nombre: Optional[str] = None
    rol: str
    # TOTP-OUT-INICIO
    totpActivo: bool = Field(default=False, validation_alias="totp_activo")
    # TOTP-OUT-FIN
    # Modo Demo: True si la cuenta es una sesión de demostración de 1 clic.
    esDemo: bool = Field(default=False, validation_alias="es_demo")


class LoginIn(BaseModel):
    email: EmailStr = Field(description="Correo electrónico registrado")
    password: str = Field(min_length=1, max_length=128, description="Contraseña del usuario")
    # TOTP-LOGIN-INICIO
    codigo2fa: Optional[str] = Field(default=None, max_length=8, description="Código TOTP de 6 dígitos si el usuario tiene 2FA activo")
    # TOTP-LOGIN-FIN

    @field_validator("email", mode="before")
    @classmethod
    def _normalizar_email(cls, v: str) -> str:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class TokenDemoOut(TokenOut):
    """Respuesta del acceso en 1 clic: el mismo JWT más el indicador de demo.

    ``/auth/login`` conserva su contrato intacto (``access_token``,
    ``token_type``, ``expires_in``); sólo la ruta del Modo Demo añade este
    campo.
    """

    es_demo: bool = True


class UsuarioEliminarIn(BaseModel):
    password: str = Field(min_length=1, max_length=128, description="Contraseña actual para confirmar el borrado")


class PasswordRecuperarIn(BaseModel):
    email: EmailStr = Field(description="Correo electrónico registrado")

    @field_validator("email", mode="before")
    @classmethod
    def _normalizar_email(cls, v: str) -> str:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class PasswordRestablecerIn(BaseModel):
    token: str = Field(min_length=10, max_length=128, description="Token de recuperación recibido")
    nuevaPassword: str = Field(min_length=8, max_length=128, description="Nueva contraseña (mínimo 8 caracteres)")


# TOTP-ENDPOINTS-INICIO
class TotpConfigurarOut(BaseModel):
    secret: str
    otpauthUrl: str


class TotpActivarIn(BaseModel):
    codigo: str = Field(min_length=6, max_length=6, description="Código de 6 dígitos de la aplicación autenticadora")

    @field_validator("codigo")
    @classmethod
    def _validar_codigo(cls, v: str) -> str:
        s = v.strip()
        if not re.match(r"^\d{6}$", s):
            raise ValueError("El código debe contener exactamente 6 dígitos numéricos")
        return s


class TotpDesactivarIn(BaseModel):
    password: str = Field(min_length=1, max_length=128, description="Contraseña para confirmar desactivación")
    codigo: str = Field(min_length=6, max_length=6, description="Código de 6 dígitos actual")

    @field_validator("codigo")
    @classmethod
    def _validar_codigo(cls, v: str) -> str:
        s = v.strip()
        if not re.match(r"^\d{6}$", s):
            raise ValueError("El código debe contener exactamente 6 dígitos numéricos")
        return s
# TOTP-ENDPOINTS-FIN
