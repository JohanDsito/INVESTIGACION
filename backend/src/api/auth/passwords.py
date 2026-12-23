"""Contraseñas con argon2id (``argon2-cffi``, parámetros por defecto de la librería: 64 MiB, 3 pasadas)."""

from __future__ import annotations

from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024  # evita que una petición enorme ocupe la CPU calculando el hash

_hasher = PasswordHasher()


class PasswordError(ValueError):
    """La contraseña no cumple las reglas. Mensaje en español."""


def check_rules(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordError(f"La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordError(f"La contraseña no puede pasar de {MAX_PASSWORD_LENGTH} caracteres.")
    if not password.strip():
        raise PasswordError("La contraseña no puede ser solo espacios.")


def hash_password(password: str) -> str:
    check_rules(password)
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> tuple[bool, bool]:
    """(es correcta, hay que recalcular el hash con los parámetros actuales)."""
    if len(password) > MAX_PASSWORD_LENGTH:
        return False, False
    try:
        _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, False
    return True, _hasher.check_needs_rehash(password_hash)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hasher.hash("contraseña de relleno para igualar tiempos")


def burn_time(password: str) -> None:
    """Verifica contra un hash de relleno: un usuario inexistente tarda lo mismo que uno real."""
    verify_password(_dummy_hash(), password)
