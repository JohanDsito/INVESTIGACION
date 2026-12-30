"""Entrada y cierre de sesión del programa del PC (``/auth/desktop/login`` y ``/auth/logout``).

Solo la biblioteca estándar (``urllib``). La contraseña viaja una vez, cifrada (solo ``https://``,
salvo en este PC), y nunca aparece en los mensajes. El token que se recibe solo sirve para subir.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime

from processor.desktop.session import Session
from processor.upload import APP_VERSION_HEADER, UploadError, check_api_url

LOGIN_TIMEOUT = 120  # segundos: el servidor gratis tarda ~1 min en despertar


class LoginError(Exception):
    """No se pudo entrar o salir. Mensaje en español, sin la contraseña ni el token."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _request(method: str, url: str, *, body: dict | None, token: str | None, app_version: str,
             timeout: float = LOGIN_TIMEOUT) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/json")
    request.add_header(APP_VERSION_HEADER, app_version)
    if data is not None:
        request.add_header("Content-Type", "application/json; charset=utf-8")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read().decode("utf-8")).get("error") or ""
        except (ValueError, AttributeError, UnicodeDecodeError):
            message = ""
        raise LoginError(_http_message(exc.code, message), status=exc.code) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise LoginError(
            "No se pudo conectar con el servidor. Revisa la conexión a internet y vuelve a intentarlo."
        ) from None


def _http_message(code: int, message: str) -> str:
    if code == 401:
        return message or "Usuario o contraseña incorrectos."
    if code in (426, 429):
        return message or "El servidor no aceptó la entrada. Vuelve a intentarlo más tarde."
    if code == 422:
        return "Escribe el usuario y la contraseña."
    if code in (502, 503, 504):
        return "El servidor no está disponible en este momento. Espera un minuto y vuelve a intentarlo."
    return f"El servidor respondió {code}: {message or 'error'}."


def _api_url(api_url: str) -> str:
    try:
        return check_api_url(api_url)
    except UploadError as exc:
        raise LoginError(str(exc)) from None


def login(api_url: str, username: str, password: str, *, device_name: str, app_version: str) -> Session:
    api_url = _api_url(api_url)
    data = _request("POST", f"{api_url}/auth/desktop/login", token=None, app_version=app_version,
                    body={"username": username, "password": password, "device_name": device_name[:100] or "PC"})  # fmt: skip
    try:
        return Session(api_url=api_url, token=data["token"], username=data["user"]["username"],
                       expires_at=datetime.fromisoformat(data["expires_at"]))  # fmt: skip
    except (KeyError, TypeError, ValueError):
        raise LoginError("El servidor dio una respuesta que el programa no entiende.") from None


def logout(api_url: str, token: str, *, app_version: str, timeout: float = LOGIN_TIMEOUT) -> None:
    """Revoca el token en el servidor. Si ya no servía (401), no hay nada que revocar."""
    try:
        _request("POST", f"{_api_url(api_url)}/auth/logout", body=None, token=token, app_version=app_version,
                 timeout=timeout)
    except LoginError as exc:
        if exc.status == 401:
            return
        raise
