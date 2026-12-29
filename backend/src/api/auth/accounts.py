"""Cuentas, sesiones, bloqueo por intentos fallidos y registro de acciones.

Funciones sobre una conexión de psycopg; no confirman la transacción (lo hace quien llama),
salvo que se diga. Las fechas las pone la base (``now()``), para que todo use el mismo reloj.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from .passwords import burn_time, hash_password, verify_password

SESSION_IDLE = timedelta(hours=12)
SESSION_MAX = timedelta(days=30)
DESKTOP_TOKEN_MAX = timedelta(days=90)  # token del programa del PC del cliente (CLAUDE.md §20)
MAX_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=15)
LOCK_TIME = timedelta(minutes=15)
TOUCH_EVERY = timedelta(minutes=1)  # last_used_at se actualiza como mucho una vez por minuto

_USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")
_AUDIT_NAME_MAX = 100


class AuthError(ValueError):
    """Error de cuentas o tokens, con mensaje en español."""


class LoginFailed(Exception):
    """Usuario o contraseña incorrectos (no se dice cuál)."""


class LoginBlocked(Exception):
    def __init__(self, until: datetime) -> None:
        super().__init__(until)
        self.until = until


@dataclass(frozen=True)
class Principal:
    """Quién hace la petición."""

    user_id: int
    username: str
    display_name: str | None
    session_id: int
    kind: str  # web, processor o desktop
    expires_at: datetime | None = None


@dataclass(frozen=True)
class LoginResult:
    token: str
    principal: Principal
    expires_at: datetime


def normalize_username(username: str) -> str:
    return username.strip().lower()


def _check_username(username: str) -> str:
    name = normalize_username(username)
    if not _USERNAME.match(name):
        raise AuthError(
            "El nombre de usuario debe tener de 3 a 40 caracteres: letras sin tilde, números, "
            "punto, guion o guion bajo, empezando por letra o número."
        )
    return name


def _new_token() -> tuple[str, bytes]:
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


# --- Registro de acciones -----------------------------------------------------------------------


def record(conn: psycopg.Connection, action: str, username: str, *, user_id: int | None = None,
           origin: str = "api", detail: dict | None = None) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO admin.audit_log (user_id, username, action, origin, detail) VALUES (%s, %s, %s, %s, %s)",
        (user_id, username[:_AUDIT_NAME_MAX], action, origin, Jsonb(detail or {})),
    )


def list_audit(conn: psycopg.Connection, limit: int = 50) -> list[tuple]:
    """Últimas acciones: (fecha, usuario, acción, origen, detalle), de la más reciente a la más antigua."""
    return conn.execute(
        "SELECT at, username, action, origin, detail FROM admin.audit_log ORDER BY id DESC LIMIT %s", (limit,)
    ).fetchall()


# --- Cuentas -------------------------------------------------------------------------------------


def create_user(conn: psycopg.Connection, username: str, password: str, display_name: str | None = None,
                *, origin: str = "command") -> int:  # fmt: skip
    name = _check_username(username)
    if conn.execute("SELECT 1 FROM admin.users WHERE username = %s", (name,)).fetchone():
        raise AuthError(f"Ya existe la cuenta «{name}».")
    display = display_name.strip() if display_name and display_name.strip() else None
    (user_id,) = conn.execute(
        "INSERT INTO admin.users (username, display_name, password_hash) VALUES (%s, %s, %s) RETURNING id",
        (name, display, hash_password(password)),
    ).fetchone()
    record(conn, "user_created", name, user_id=user_id, origin=origin)
    return user_id


def _user_id(conn: psycopg.Connection, username: str) -> tuple[int, str]:
    name = normalize_username(username)
    row = conn.execute("SELECT id FROM admin.users WHERE username = %s", (name,)).fetchone()
    if row is None:
        raise AuthError(f"No existe la cuenta «{name}».")
    return row[0], name


def change_password(conn: psycopg.Connection, username: str, password: str, *, origin: str = "command") -> int:
    """Cambia la contraseña y cierra las sesiones web y del programa de la cuenta. Devuelve cuántas cerró."""
    user_id, name = _user_id(conn, username)
    conn.execute(
        "UPDATE admin.users SET password_hash = %s, password_changed_at = now() WHERE id = %s",
        (hash_password(password), user_id),
    )
    closed = conn.execute(
        "UPDATE admin.sessions SET revoked_at = now() "
        "WHERE user_id = %s AND kind IN ('web', 'desktop') AND revoked_at IS NULL",
        (user_id,),
    ).rowcount
    conn.execute("DELETE FROM admin.login_locks WHERE username = %s", (name,))
    record(conn, "password_changed", name, user_id=user_id, origin=origin, detail={"sesiones_cerradas": closed})
    return closed


def list_users(conn: psycopg.Connection) -> list[tuple]:
    return conn.execute(
        "SELECT username, display_name, created_at, password_changed_at, disabled_at FROM admin.users ORDER BY id"
    ).fetchall()


# --- Inicio de sesión ----------------------------------------------------------------------------


def login(conn: psycopg.Connection, username: str, password: str, *, kind: str = "web",
          label: str | None = None) -> LoginResult:  # fmt: skip
    """Comprueba usuario y contraseña y abre una sesión web o, con ``kind="desktop"``, da el token
    del programa del PC del cliente (vence a los 90 días; ``label`` es el nombre del equipo).

    Lanza ``LoginFailed`` o ``LoginBlocked``. En los dos casos el intento ya quedó registrado,
    pero **quien llama debe confirmar la transacción** antes de responder, o se pierde.
    """
    name = normalize_username(username)[:_AUDIT_NAME_MAX]
    conn.execute("INSERT INTO admin.login_locks (username) VALUES (%s) ON CONFLICT DO NOTHING", (name,))
    count_from, locked_until, now = conn.execute(
        "SELECT count_from, locked_until, now() FROM admin.login_locks WHERE username = %s FOR UPDATE", (name,)
    ).fetchone()
    if locked_until is not None and locked_until > now:
        burn_time(password)
        record(conn, "login_blocked", name)
        raise LoginBlocked(locked_until)

    user = conn.execute(
        "SELECT id, password_hash, display_name FROM admin.users WHERE username = %s AND disabled_at IS NULL",
        (name,),
    ).fetchone()
    if user is not None:
        ok, rehash = verify_password(user[1], password)
    else:
        burn_time(password)  # tarda lo mismo que con una cuenta real
        ok, rehash = False, False
    if not ok:
        record(conn, "login_failed", name, user_id=user[0] if user else None)
        since = now - FAILURE_WINDOW if count_from is None else max(count_from, now - FAILURE_WINDOW)
        (failures,) = conn.execute(
            "SELECT count(*) FROM admin.audit_log WHERE action = 'login_failed' AND username = %s AND at > %s",
            (name, since),
        ).fetchone()
        if failures >= MAX_FAILURES:
            conn.execute(
                "UPDATE admin.login_locks SET locked_until = %s, count_from = %s WHERE username = %s",
                (now + LOCK_TIME, now + LOCK_TIME, name),
            )
        raise LoginFailed()

    user_id, _, display_name = user
    if rehash:
        conn.execute("UPDATE admin.users SET password_hash = %s WHERE id = %s", (hash_password(password), user_id))
    conn.execute("UPDATE admin.login_locks SET count_from = %s, locked_until = NULL WHERE username = %s", (now, name))
    if kind not in ("web", "desktop"):
        raise ValueError(f"tipo de sesión no válido: {kind}")
    label = label.strip()[:_AUDIT_NAME_MAX] if kind == "desktop" and label and label.strip() else None
    token, digest = _new_token()
    session_id, expires_at = conn.execute(
        "INSERT INTO admin.sessions (user_id, token_hash, kind, label, expires_at) "
        "VALUES (%s, %s, %s, %s, now() + %s) RETURNING id, expires_at",
        (user_id, digest, kind, label, SESSION_MAX if kind == "web" else DESKTOP_TOKEN_MAX),
    ).fetchone()
    detail = {"sesion": session_id} if kind == "web" else {"sesion": session_id, "tipo": kind, "equipo": label}
    record(conn, "login", name, user_id=user_id, detail=detail)
    principal = Principal(user_id, name, display_name, session_id, kind, expires_at)
    return LoginResult(token, principal, expires_at)


def authenticate(conn: psycopg.Connection, token: str) -> Principal | None:
    """La sesión o el token del procesador de ``token``, si es válido; si no, ``None``.

    Una sesión web vale si no está revocada, no pasó de ``expires_at`` (30 días) y se usó hace
    menos de 12 horas. El token del programa vale hasta ``expires_at`` (90 días), se use o no. Al usarla se renueva ``last_used_at`` (como mucho una vez por minuto).
    """
    if not token or len(token) > 200:
        return None
    row = conn.execute(
        """
        SELECT s.id, s.kind, s.expires_at, u.id, u.username, u.display_name,
               s.last_used_at < now() - %(touch)s AS stale
        FROM admin.sessions s JOIN admin.users u ON u.id = s.user_id
        WHERE s.token_hash = %(hash)s
          AND s.revoked_at IS NULL
          AND u.disabled_at IS NULL
          AND (s.kind = 'processor'
               OR (s.kind = 'desktop' AND now() < s.expires_at)
               OR (now() < s.expires_at AND now() < s.last_used_at + %(idle)s))
        """,
        {"hash": hash_token(token), "touch": TOUCH_EVERY, "idle": SESSION_IDLE},
    ).fetchone()
    if row is None:
        return None
    session_id, kind, expires_at, user_id, username, display_name, stale = row
    if stale:
        conn.execute("UPDATE admin.sessions SET last_used_at = now() WHERE id = %s", (session_id,))
    return Principal(user_id, username, display_name, session_id, kind, expires_at)


def logout(conn: psycopg.Connection, principal: Principal) -> None:
    conn.execute("UPDATE admin.sessions SET revoked_at = now() WHERE id = %s AND revoked_at IS NULL",
                 (principal.session_id,))  # fmt: skip
    detail = {"sesion": principal.session_id}
    if principal.kind != "web":
        detail["tipo"] = principal.kind
    record(conn, "logout", principal.username, user_id=principal.user_id, detail=detail)


# --- Tokens del procesador -----------------------------------------------------------------------


def create_processor_token(conn: psycopg.Connection, username: str, label: str | None = None,
                           *, origin: str = "command") -> tuple[int, str]:  # fmt: skip
    """Crea un token del procesador para la cuenta. Devuelve (id, token); el token solo se ve aquí."""
    user_id, name = _user_id(conn, username)
    token, digest = _new_token()
    label = label.strip() if label and label.strip() else None
    (token_id,) = conn.execute(
        "INSERT INTO admin.sessions (user_id, token_hash, kind, label) VALUES (%s, %s, 'processor', %s) RETURNING id",
        (user_id, digest, label),
    ).fetchone()
    record(conn, "token_created", name, user_id=user_id, origin=origin, detail={"token": token_id, "nombre": label})
    return token_id, token


def list_tokens(conn: psycopg.Connection, username: str | None = None) -> list[tuple]:
    """Tokens del procesador y del programa y sesiones web activas: (id, usuario, tipo, nombre, creado,
    último uso, vence)."""
    return conn.execute(
        """
        SELECT s.id, u.username, s.kind, s.label, s.created_at, s.last_used_at, s.expires_at
        FROM admin.sessions s JOIN admin.users u ON u.id = s.user_id
        WHERE s.revoked_at IS NULL
          AND (s.kind = 'processor'
               OR (s.kind = 'desktop' AND now() < s.expires_at)
               OR (now() < s.expires_at AND now() < s.last_used_at + %(idle)s))
          AND (%(name)s::text IS NULL OR u.username = %(name)s)
        ORDER BY s.id
        """,
        {"idle": SESSION_IDLE, "name": normalize_username(username) if username else None},
    ).fetchall()


def revoke_token(conn: psycopg.Connection, token_id: int, *, origin: str = "command") -> str:
    """Revoca un token o sesión por su número. Devuelve la cuenta a la que pertenecía."""
    row = conn.execute(
        "UPDATE admin.sessions s SET revoked_at = now() FROM admin.users u "
        "WHERE s.id = %s AND u.id = s.user_id AND s.revoked_at IS NULL RETURNING u.id, u.username, s.kind",
        (token_id,),
    ).fetchone()
    if row is None:
        raise AuthError(f"No hay ningún token o sesión activa con el número {token_id}.")
    user_id, name, kind = row
    record(conn, "token_revoked", name, user_id=user_id, origin=origin, detail={"token": token_id, "tipo": kind})
    return name


def revoke_user_tokens(conn: psycopg.Connection, username: str, *, origin: str = "command") -> int:
    """Revoca todas las sesiones y tokens activos de la cuenta. Devuelve cuántos."""
    user_id, name = _user_id(conn, username)
    ids = [r[0] for r in conn.execute(
        "UPDATE admin.sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL RETURNING id",
        (user_id,),
    ).fetchall()]  # fmt: skip
    record(conn, "token_revoked", name, user_id=user_id, origin=origin, detail={"tokens": ids, "todos": True})
    return len(ids)
