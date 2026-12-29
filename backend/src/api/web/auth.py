"""Inicio de sesión de la API y dependencias que exigen sesión (CLAUDE.md §15).

- ``POST /auth/login``: usuario y contraseña → token de sesión web (``Authorization: Bearer``).
- ``POST /auth/desktop/login``: lo mismo para el programa del PC del cliente (CLAUDE.md §20): da un
  token que solo sirve para subir y vence a los 90 días. Exige la cabecera ``X-App-Version``.
- ``POST /auth/logout``: invalida la sesión actual (web o del programa).
- ``GET /auth/me``: quién eres y cuándo vence la sesión.

Dependencias para las demás rutas:

- :func:`require_web`: sesión web (la usan búsqueda, verificador, documentos…).
- :func:`require_any`: sesión web, token del procesador o del programa (solo para las rutas de
  subida y ``/auth/me``). Esos dos tokens no sirven para leer la biblioteca.

Con el token del programa, toda petición debe traer ``X-App-Version`` igual o mayor que
``DESKTOP_MIN_VERSION``; si no, 426 «hay una versión nueva» con el enlace a la guía.

Toda ruta salvo ``/health`` y ``/auth/login`` debe usar una de las dos: una prueba recorre todas
las rutas y exige 401 sin sesión.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.auth import LoginBlocked, LoginFailed, Principal, authenticate, login, logout
from api.auth.accounts import SESSION_IDLE

from .database import get_conn
from .settings import parse_version

router = APIRouter(prefix="/auth")

_CHALLENGE = {"WWW-Authenticate": "Bearer"}


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


APP_VERSION_HEADER = "X-App-Version"


def check_app_version(request: Request) -> None:
    """426 si el programa del PC no dice su versión o es más vieja que la mínima."""
    settings = request.app.state.settings
    version = parse_version(request.headers.get(APP_VERSION_HEADER))
    minimum = parse_version(settings.desktop_min_version) or (0, 0, 0, 0)
    if version is not None and version >= minimum:
        return
    guide = settings.desktop_guide_url
    where = f"Descárgala e instálala desde {guide}" if guide else "Pide el instalador nuevo al desarrollador"
    raise HTTPException(426, f"Hay una versión nueva del programa. {where}.")


def require_any(request: Request, conn: psycopg.Connection = Depends(get_conn)) -> Principal:
    token = _bearer_token(request)
    if token is None:
        raise HTTPException(401, "Inicia sesión para continuar.", headers=_CHALLENGE)
    principal = authenticate(conn, token)
    if principal is None:
        raise HTTPException(401, "La sesión venció o no es válida. Inicia sesión de nuevo.", headers=_CHALLENGE)
    if principal.kind == "desktop":
        check_app_version(request)
    return principal


_ONLY_UPLOADS = {
    "processor": "El token del procesador solo sirve para subir documentos.",
    "desktop": "El acceso del programa del PC solo sirve para subir documentos.",
}


def require_web(principal: Principal = Depends(require_any)) -> Principal:
    if principal.kind != "web":
        raise HTTPException(403, _ONLY_UPLOADS.get(principal.kind, "Este acceso no sirve para esta acción."))
    return principal


def require_session(principal: Principal = Depends(require_any)) -> Principal:
    """Sesión web o del programa (las que se cierran con «Cerrar sesión»); no el token del procesador."""
    if principal.kind not in ("web", "desktop"):
        raise HTTPException(403, "El token del procesador se revoca con el comando revocar.")
    return principal


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class DesktopLoginIn(LoginIn):
    device_name: str = Field(min_length=1, max_length=100)


def _user(principal: Principal) -> dict:
    return {"username": principal.username, "display_name": principal.display_name}


def _login(conn: psycopg.Connection, body: LoginIn, **kwargs):
    try:
        return login(conn, body.username, body.password, **kwargs)
    except LoginFailed:
        conn.commit()  # el intento fallido queda registrado aunque la respuesta sea un error
        raise HTTPException(401, "Usuario o contraseña incorrectos.") from None
    except LoginBlocked as blocked:
        conn.commit()
        seconds = max(1, math.ceil((blocked.until - datetime.now(timezone.utc)).total_seconds()))
        minutes = math.ceil(seconds / 60)
        raise HTTPException(
            429,
            f"Demasiados intentos fallidos. Espera {minutes} minuto{'s' if minutes != 1 else ''} "
            "y vuelve a intentarlo.",
            headers={"Retry-After": str(seconds)},
        ) from None


@router.post("/login")
def login_route(body: LoginIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    result = _login(conn, body)
    return {
        "token": result.token,
        "token_type": "Bearer",
        "expires_at": result.expires_at.isoformat(),
        "idle_timeout_minutes": int(SESSION_IDLE.total_seconds() // 60),
        "user": _user(result.principal),
    }


@router.post("/desktop/login")
def desktop_login_route(body: DesktopLoginIn, request: Request, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    check_app_version(request)  # antes de abrir nada
    result = _login(conn, body, kind="desktop", label=body.device_name)
    return {
        "token": result.token,
        "token_type": "Bearer",
        "expires_at": result.expires_at.isoformat(),
        "user": _user(result.principal),
    }


@router.post("/logout", status_code=204)
def logout_route(principal: Principal = Depends(require_session), conn: psycopg.Connection = Depends(get_conn)) -> Response:
    logout(conn, principal)
    return Response(status_code=204)


@router.get("/me")
def me(principal: Principal = Depends(require_any)) -> dict:
    return {
        "user": _user(principal),
        "session": {
            "kind": principal.kind,
            "expires_at": principal.expires_at.isoformat() if principal.expires_at else None,
        },
    }
