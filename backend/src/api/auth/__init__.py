"""Cuentas, sesiones y registro de acciones (Paso API, tarea 2; CLAUDE.md §15).

Valores aprobados el 23 dic. 2026:

- Sesión web: vence a las 12 h sin uso y a los 30 días como máximo; cerrar sesión la invalida.
- Bloqueo: 5 intentos fallidos en 15 minutos para un mismo nombre de usuario lo bloquean 15
  minutos. La respuesta no dice si la cuenta existe.
- Token del procesador: no vence; vale hasta que se revoca y queda asociado a su cuenta.
- Token del programa del PC del cliente (CLAUDE.md §20, 29 dic. 2026): se recibe entrando con
  usuario y contraseña, solo sirve para subir, vence a los 90 días y se revoca al cerrar sesión.
- Contraseñas: mínimo 12 caracteres, guardadas con argon2id.
"""

from .accounts import (
    AuthError,
    LoginBlocked,
    LoginFailed,
    Principal,
    authenticate,
    change_password,
    create_processor_token,
    create_user,
    list_audit,
    list_tokens,
    list_users,
    login,
    logout,
    normalize_username,
    record,
    revoke_token,
    revoke_user_tokens,
)
from .passwords import MIN_PASSWORD_LENGTH, PasswordError

__all__ = [
    "MIN_PASSWORD_LENGTH",
    "AuthError",
    "LoginBlocked",
    "LoginFailed",
    "PasswordError",
    "Principal",
    "authenticate",
    "change_password",
    "create_processor_token",
    "create_user",
    "list_audit",
    "list_tokens",
    "list_users",
    "login",
    "logout",
    "normalize_username",
    "record",
    "revoke_token",
    "revoke_user_tokens",
]
