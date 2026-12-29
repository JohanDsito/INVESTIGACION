"""Sesión del programa del PC, guardada cifrada con la protección de datos de Windows (DPAPI).

El token del programa (tipo ``desktop``, vence a los 90 días) se guarda en ``sesion.bin`` cifrado
para el usuario de Windows que entró: otro usuario del mismo PC, o el archivo copiado a otro PC, no
lo puede leer. La contraseña nunca se guarda. Un archivo que no se puede descifrar o una sesión
vencida se borran y el programa vuelve a pedir usuario y contraseña.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# Datos extra que DPAPI mezcla con la clave: un archivo cifrado por otro programa no se acepta.
_ENTROPY = b"processor-desktop-sesion-1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class SessionError(Exception):
    """No se pudo cifrar o descifrar la sesión."""


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> tuple[_Blob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    if sys.platform != "win32":
        raise SessionError("La protección de datos de Windows solo existe en Windows.")
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    source, _keep = _blob(data)
    entropy, _keep2 = _blob(_ENTROPY)
    out = _Blob()
    function = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    ok = function(ctypes.byref(source), None, ctypes.byref(entropy), None, None, _CRYPTPROTECT_UI_FORBIDDEN,
                  ctypes.byref(out))  # fmt: skip
    if not ok:
        raise SessionError("No se pudo " + ("cifrar" if encrypt else "descifrar") + " la sesión.")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect(data: bytes) -> bytes:
    return _dpapi(data, encrypt=True)


def unprotect(data: bytes) -> bytes:
    return _dpapi(data, encrypt=False)


@dataclass(frozen=True)
class Session:
    api_url: str
    token: str
    username: str
    expires_at: datetime

    def expired(self, now: datetime | None = None) -> bool:
        return (now or datetime.now(timezone.utc)) >= self.expires_at

    def __repr__(self) -> str:  # nunca muestra el token (registros, errores)
        return f"Session(api_url={self.api_url!r}, username={self.username!r}, expires_at={self.expires_at.isoformat()})"


class SessionStore:
    def __init__(
        self, path: Path, *, protect: Callable[[bytes], bytes] = protect, unprotect: Callable[[bytes], bytes] = unprotect,
    ) -> None:  # fmt: skip
        self.path = Path(path)
        self._protect, self._unprotect = protect, unprotect

    def save(self, session: Session) -> None:
        payload = json.dumps({"api_url": session.api_url, "token": session.token, "username": session.username,
                              "expires_at": session.expires_at.isoformat()}).encode("utf-8")  # fmt: skip
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(self._protect(payload))
        os.replace(tmp, self.path)

    def load(self) -> Session | None:
        if not self.path.is_file():
            return None
        try:
            data = json.loads(self._unprotect(self.path.read_bytes()).decode("utf-8"))
            session = Session(data["api_url"], data["token"], data["username"], datetime.fromisoformat(data["expires_at"]))
        except (SessionError, ValueError, KeyError, TypeError, UnicodeDecodeError):
            self.clear()
            return None
        if session.expires_at.tzinfo is None or session.expired():
            self.clear()
            return None
        return session

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
