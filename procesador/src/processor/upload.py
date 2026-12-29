"""Subida de un documento procesado a la API (Paso API, tarea 6; CLAUDE.md §15).

    python -m processor subir salida\\libro.json --pdf libro.pdf [--reemplazar] [--doc-id DOC-NNN]

1. Comprueba, antes de conectar, que el PDF sea el del JSON (mismo ``sha256``).
2. Pide a la API los enlaces de subida (si el PDF ya está cargado, termina sin subir nada).
3. Sube el PDF y el JSON completo comprimido **directo** al almacenamiento, con esos enlaces.
4. Envía a la API las páginas y los fragmentos, sin ``lines`` ni cajas de palabras del OCR
   (el resto del bloque ``ocr`` sí va: la base guarda si el OCR quedó por verificar).

Solo usa la biblioteca estándar (``urllib``): el procesador no tiene dependencias de red ni se
conecta nunca a la base de datos. Repetir el comando no duplica nada.

- Dirección de la API: ``--api`` o ``PROCESSOR_API_URL``. Solo ``https://``, salvo ``localhost``.
- Token: ``PROCESSOR_TOKEN`` (entorno o ``.env`` de la carpeta actual) o se pide sin mostrarlo.
  Nunca como argumento: quedaría en el historial.
- Los mensajes nunca muestran el token ni los enlaces firmados.

El programa del PC del cliente (``processor.send``, CLAUDE.md §20) usa estas mismas funciones con su
token (tipo ``desktop``): envía su versión en ``X-App-Version`` y la ficha en ``metadata``.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_VERSION_HEADER = "X-App-Version"
API_ENV = "PROCESSOR_API_URL"
TOKEN_ENV = "PROCESSOR_TOKEN"
DROPPED_PAGE_FIELDS = ("lines",)  # no van a la base: quedan en el JSON completo
DROPPED_OCR_FIELDS = ("words",)  # las cajas de palabras tampoco; el resto del bloque ocr sí (JSON 1.2)
API_TIMEOUT = 180  # segundos; el servidor gratis tarda ~1 min en despertar
FILE_TIMEOUT = 600
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class UploadError(Exception):
    """La subida no se pudo hacer. El mensaje está en español y no lleva secretos.

    ``retry`` dice si volver a intentarlo puede servir (red, almacenamiento) o no (token rechazado,
    sin permiso, versión vieja del programa).
    """

    def __init__(self, message: str, *, retry: bool = True, status: int | None = None) -> None:
        super().__init__(message)
        self.retry = retry
        self.status = status  # código HTTP de la API, si lo hubo


class UploadCancelled(Exception):
    """Se pidió parar durante la subida de un archivo (``should_stop``)."""


@dataclass(frozen=True)
class UploadResult:
    status: str  # loaded, replaced o already_loaded
    doc_id: str | None
    pages: int | None = None
    chunks: int | None = None
    message: str | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)


# --- Configuración -----------------------------------------------------------------------------


def read_env_file(path: Path) -> dict[str, str]:
    """``CLAVE=valor`` por línea; ignora vacías y comentarios; quita comillas que envuelven."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def settings(environ: Mapping[str, str], env_file: Path | None, api_arg: str | None) -> tuple[str, str | None]:
    """Dirección de la API (comprobada) y token (o ``None`` si hay que pedirlo)."""
    file_values = read_env_file(env_file) if env_file is not None else {}
    url = (api_arg or environ.get(API_ENV) or file_values.get(API_ENV) or "").strip()
    if not url:
        raise UploadError(f"Falta la dirección de la API: usa --api o define {API_ENV}.")
    token = (environ.get(TOKEN_ENV) or file_values.get(TOKEN_ENV) or "").strip() or None
    return check_api_url(url), token


def check_api_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "https" and parts.hostname:
        return url.rstrip("/")
    if parts.scheme == "http" and parts.hostname in _LOCAL_HOSTS:
        return url.rstrip("/")
    raise UploadError(
        "La dirección de la API debe empezar por https:// (el token no puede viajar sin cifrar)."
    )


# --- Archivos ---------------------------------------------------------------------------------


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def trim_document(data: dict[str, Any]) -> dict[str, Any]:
    """Lo que va a la base: el JSON sin ``lines`` ni las cajas de palabras del OCR de cada página.

    El resto del bloque ``ocr`` sí va (pequeño): la base guarda si el OCR quedó por verificar.
    """
    trimmed = dict(data)
    pages = []
    for page in data["pages"]:
        out = {k: v for k, v in page.items() if k not in DROPPED_PAGE_FIELDS}
        if isinstance(out.get("ocr"), dict):
            out["ocr"] = {k: v for k, v in out["ocr"].items() if k not in DROPPED_OCR_FIELDS}
        pages.append(out)
    trimmed["pages"] = pages
    return trimmed


def _gzip_to_temp(path: Path) -> Path:
    handle, name = tempfile.mkstemp(suffix=".json.gz")
    os.close(handle)
    with path.open("rb") as src, gzip.open(name, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    return Path(name)


def _mb(size: int) -> str:
    return f"{size / 1_000_000:.1f}".replace(".", ",") + " MB"


# --- HTTP ----------------------------------------------------------------------------------------


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or "?"


def _error_message(exc: urllib.error.HTTPError) -> str:
    try:
        return json.loads(exc.read().decode("utf-8")).get("error") or ""
    except (ValueError, AttributeError, UnicodeDecodeError):
        return ""


def _api(
    method: str, url: str, token: str, body: dict | None = None, *, timeout: float = API_TIMEOUT,
    app_version: str | None = None,
) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Accept", "application/json")
    if app_version:
        request.add_header(APP_VERSION_HEADER, app_version)
    if data is not None:
        request.add_header("Content-Type", "application/json; charset=utf-8")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        message = _error_message(exc)
        if exc.code == 401:
            if app_version:  # el programa del PC: su sesión vence a los 90 días o se cerró
                raise UploadError(
                    "La sesión de este PC venció o se cerró: vuelve a entrar con tu usuario y contraseña.",
                    retry=False, status=401,
                ) from None
            raise UploadError("El token del procesador no es válido o fue revocado.", retry=False, status=401) from None
        if exc.code == 426:  # versión del programa demasiado vieja: el mensaje del servidor trae el enlace
            raise UploadError(message or "Hay una versión nueva del programa: instálala antes de subir.",
                              retry=False, status=426) from None
        if exc.code == 403:
            raise UploadError(message or "El token no tiene permiso para subir documentos.", retry=False, status=403) from None
        raise UploadError(f"La API respondió {exc.code}: {message or exc.reason}", status=exc.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise UploadError(f"No se pudo conectar con la API ({_host(url)}): {reason}") from None


class _CountingReader:
    """Lee el archivo por partes, avisa cuántos bytes van y permite parar entre partes."""

    def __init__(self, handle, size: int, on_bytes, should_stop) -> None:
        self._handle, self._size, self._sent = handle, size, 0
        self._on_bytes, self._should_stop = on_bytes, should_stop

    def read(self, n: int = -1) -> bytes:
        if self._should_stop is not None and self._should_stop():
            raise UploadCancelled("Se canceló durante la subida.")
        block = self._handle.read(n if n and n > 0 else 1 << 20)
        self._sent += len(block)
        if self._on_bytes is not None and block:
            self._on_bytes(self._sent, self._size)
        return block


def _put_file(
    url: str, path: Path, content_type: str, label: str, *,
    on_bytes: Callable[[int, int], None] | None = None, should_stop: Callable[[], bool] | None = None,
) -> None:
    size = path.stat().st_size
    with path.open("rb") as handle:
        f = _CountingReader(handle, size, on_bytes, should_stop) if (on_bytes or should_stop) else handle
        request = urllib.request.Request(url, data=f, method="PUT")  # se envía por partes, sin cargarlo entero
        request.add_header("Content-Type", content_type)
        request.add_header("Content-Length", str(size))
        try:
            with urllib.request.urlopen(request, timeout=FILE_TIMEOUT) as response:
                response.read()
        except urllib.error.HTTPError as exc:
            raise UploadError(
                f"El almacenamiento rechazó {label} (código {exc.code}). Vuelve a ejecutar la subida."
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if isinstance(getattr(exc, "reason", None), UploadCancelled):
                raise exc.reason from None
            reason = getattr(exc, "reason", exc)
            raise UploadError(f"No se pudo subir {label} ({_host(url)}): {reason}") from None


# --- Subida ------------------------------------------------------------------------------------


def upload_status(api_url: str, token: str, sha256: str, *, app_version: str | None = None) -> dict:
    """``{"status": "new"}`` o ``already_loaded`` con el DOC_ID: se pregunta antes de procesar."""
    return _api("GET", f"{check_api_url(api_url)}/uploads/{sha256}", token, app_version=app_version)


def upload(
    json_path: str | Path,
    pdf_path: str | Path,
    *,
    api_url: str,
    token: str,
    replace: bool = False,
    doc_id: str | None = None,
    on_step: Callable[[str], None] = lambda _: None,
    metadata: Mapping[str, str] | None = None,
    app_version: str | None = None,
    on_bytes: Callable[[str, int, int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> UploadResult:
    """Sube un documento ya procesado.

    ``metadata`` (la ficha) y ``app_version`` los usa el programa del PC; ``on_bytes(archivo, enviados,
    total)`` avisa del avance de cada archivo (``"pdf"`` o ``"json"``) y ``should_stop`` permite parar
    entre partes (``UploadCancelled``). Nada de eso cambia la subida con el token del procesador.
    """
    json_path, pdf_path = Path(json_path), Path(pdf_path)
    api_url = check_api_url(api_url)
    for path in (json_path, pdf_path):
        if not path.is_file():
            raise UploadError(f"No existe el archivo: {path}")
    try:
        data = json.loads(json_path.read_text(encoding="utf-8-sig"))
        document = data["document"]
        sha256 = document["sha256"]
        source_file = document["source_file"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError):
        raise UploadError(f"El archivo no es un JSON del procesador: {json_path}") from None

    on_step("Comprobando que el PDF sea el del JSON…")
    if file_sha256(pdf_path) != sha256:
        raise UploadError(
            f"El PDF no corresponde a este JSON (su sha256 es distinto): {pdf_path.name}. "
            "Comprueba que sea el mismo archivo que se procesó."
        )

    gz_path = _gzip_to_temp(json_path)
    try:
        pdf_size, gz_size = pdf_path.stat().st_size, gz_path.stat().st_size
        on_step(f"Pidiendo permiso de subida a la API ({_host(api_url)})…")
        started = _api("POST", f"{api_url}/uploads", token, {
            "sha256": sha256, "source_file": source_file, "pdf_size": pdf_size,
            "json_size": gz_size, "replace": replace,
        }, app_version=app_version)  # fmt: skip
        if started.get("status") == "already_loaded":
            return UploadResult("already_loaded", started.get("doc_id"), message=started.get("message"))
        files = started["files"]
        on_step(f"Subiendo el PDF ({_mb(pdf_size)})…")
        _put_file(files["pdf"]["url"], pdf_path, files["pdf"]["content_type"], "el PDF",
                  on_bytes=(lambda sent, total: on_bytes("pdf", sent, total)) if on_bytes else None,
                  should_stop=should_stop)  # fmt: skip
        on_step(f"Subiendo el JSON completo comprimido ({_mb(gz_size)})…")
        _put_file(files["json"]["url"], gz_path, files["json"]["content_type"], "el JSON completo",
                  on_bytes=(lambda sent, total: on_bytes("json", sent, total)) if on_bytes else None,
                  should_stop=should_stop)  # fmt: skip
    finally:
        gz_path.unlink(missing_ok=True)

    on_step("Cargando las páginas y los fragmentos en la base de datos…")
    query = {"pdf_size": pdf_size, "json_size": gz_size, "replace": "true" if replace else "false"}
    if doc_id:
        query["doc_id"] = doc_id
    if should_stop is not None and should_stop():
        raise UploadCancelled("Se canceló antes de cargar la base de datos.")
    body = trim_document(data)
    if metadata:
        body["metadata"] = dict(metadata)
    done = _api("POST", f"{api_url}/uploads/{sha256}/complete?{urllib.parse.urlencode(query)}",
                token, body, app_version=app_version)  # fmt: skip
    return UploadResult(
        status=done["status"],
        doc_id=done.get("doc_id"),
        pages=done.get("pages"),
        chunks=done.get("chunks"),
        message=done.get("message"),
        warnings=tuple(done.get("warnings") or ()),
    )
