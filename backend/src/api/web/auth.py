"""Inicio de sesión de la API y dependencias que exigen sesión (CLAUDE.md §15).

- ``POST /auth/login``: usuario y contraseña → token de sesión web (``Authorization: Bearer``).
- ``POST /auth/logout``: invalida la sesión actual.
- ``GET /auth/me``: quién eres y cuándo vence la sesión.

Dependencias para las demás rutas:

- :func:`require_web`: sesión web (la usan búsqueda, verificador, documentos…).
- :func:`require_any`: sesión web o token del procesador (solo para las rutas de subida y
  ``/auth/me``). El token del procesador no sirve para leer la biblioteca.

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

router = APIRouter(prefix="/auth")

_CHALLENGE = {"WWW-Authenticate": "Bearer"}


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def require_any(request: Request, conn: psycopg.Connection = Depends(get_conn)) -> Principal:
    token = _bearer_token(request)
    if token is None:
        raise HTTPException(401, "Inicia sesión para continuar.", headers=_CHALLENGE)
    principal = authenticate(conn, token)
    if principal is None:
        raise HTTPException(401, "La sesión venció o no es válida. Inicia sesión de nuevo.", headers=_CHALLENGE)
    return principal


def require_web(principal: Principal = Depends(require_any)) -> Principal:
    if principal.kind != "web":
        raise HTTPException(403, "El token del procesador solo sirve para subir documentos.")
    return principal


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


def _user(principal: Principal) -> dict:
    return {"username": principal.username, "display_name": principal.display_name}


@router.post("/login")
def login_route(body: LoginIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    try:
        result = login(conn, body.username, body.password)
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
    return {
        "token": result.token,
        "token_type": "Bearer",
        "expires_at": result.expires_at.isoformat(),
        "idle_timeout_minutes": int(SESSION_IDLE.total_seconds() // 60),
        "user": _user(result.principal),
    }


@router.post("/logout", status_code=204)
def logout_route(principal: Principal = Depends(require_web), conn: psycopg.Connection = Depends(get_conn)) -> Response:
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
