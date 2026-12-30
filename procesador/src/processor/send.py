"""Procesar y subir un PDF desde el PC del cliente (CLAUDE.md §20, tarea 3).

    python -m processor enviar ARCHIVO.pdf [--titulo …] [--autores …] [--anio …] [--institucion …]

Pasos, en este orden:
1. Huella (``sha256``) del PDF.
2. ``GET /uploads/{sha256}``: si el PDF ya está en la biblioteca, se avisa con su DOC_ID y se termina
   **sin procesar**.
3. Procesa el PDF en ``<base>/envios/<sha256[:16]>/`` (JSON y páginas terminadas, para reanudar).
4. Sube el PDF y el JSON (``processor.upload``) con la ficha y la versión del programa.
5. Si sale bien (o ya estaba), borra esa carpeta. Si falla o se cancela, la carpeta queda y el
   siguiente intento sigue donde quedó.

El DOC_ID no se gasta en un intento fallido: lo asigna la base solo cuando la carga termina, y un
reintento después de una carga que sí terminó recibe «ya está en tu biblioteca» con el mismo DOC_ID.

Registro local para soporte (``<base>/registro/envios.log``): una línea por paso, con una lista
cerrada de campos (``LOG_FIELDS``). Nunca guarda texto de los documentos, la ficha, contraseñas,
tokens ni enlaces firmados. Se recorta a ``LOG_MAX_BYTES`` conservando lo más reciente.

``base`` es ``%LOCALAPPDATA%\\processor`` en Windows (donde ya viven los datos del OCR).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from processor import __version__
from processor.ocr import OcrUnavailableError
from processor.page_ranges import PageRangeError
from processor.pipeline import (
    InvalidPdfError,
    ProcessCancelled,
    ProcessConfig,
    ProcessResult,
    ProgressEvent,
    file_sha256,
    process_pdf,
)
from processor.upload import UploadCancelled, UploadError, check_api_url, upload, upload_status

SENDS_DIR = "envios"
LOG_DIR = "registro"
LOG_NAME = "envios.log"
LOG_MAX_BYTES = 1_000_000
# Campos que el registro acepta. Cualquier otro es un error de programación (lista cerrada).
LOG_FIELDS = frozenset({
    "archivo", "huella", "paginas", "ocr", "reutilizadas", "fallidas", "fragmentos", "segundos",
    "estado", "doc_id", "error", "tipo_error", "causa", "etapa", "tesseract",
})  # fmt: skip


def error_cause(exc: BaseException) -> str | None:
    """El error del sistema que hay detrás de ``exc`` (p. ej. «PermissionError_winerror_5»), o ``None``.

    Para el registro local: solo el tipo y el número, nunca el mensaje ni la ruta. Mira también los
    errores encadenados, porque algunas bibliotecas los esconden (pytesseract convierte cualquier
    ``OSError`` al lanzar Tesseract en ``TesseractNotFoundError``).
    """
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        code = getattr(current, "returncode", None)
        if isinstance(code, int):  # un programa que terminó con error (Tesseract)
            unsigned = code & 0xFFFFFFFF
            return f"codigo_salida_{code}" + (f"_0x{unsigned:08X}" if not 0 <= code <= 255 else "")
        if isinstance(current, OSError):
            winerror = getattr(current, "winerror", None)
            if winerror is not None:
                return f"{type(current).__name__}_winerror_{winerror}"
            if current.errno is not None:
                return f"{type(current).__name__}_errno_{current.errno}"
            # sin número (p. ej. TesseractNotFoundError, que también es OSError): seguir buscando
        current = current.__cause__ or current.__context__
    return None


# La ficha, con los mismos límites que la API (``api.library.FORM_FIELDS``).
FORM_FIELDS = {"title": ("título", 1000), "authors": ("autores", 500), "year_period": ("año o período", 100),
               "institution": ("institución", 500)}  # fmt: skip
RETRY_HINT = "Vuelve a intentarlo: lo ya procesado se conserva y se sigue donde quedó."


class SendError(Exception):
    """El envío no se pudo terminar. Mensaje en español, sin secretos ni texto del documento.

    ``status`` es el código HTTP de la API, si lo hubo (401: la sesión de este PC venció o se cerró).
    """

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class SendCancelled(Exception):
    """Se canceló. Lo procesado queda en la carpeta de trabajo para seguir después."""


@dataclass(frozen=True)
class SendEvent:
    """Avance para mostrar: ``stage`` es hash, check, process, upload_pdf, upload_json, load o done.

    En ``process`` van ``done``/``total`` en páginas (``reused`` y ``ocr`` de cada una); en las
    subidas, en bytes enviados.
    """

    stage: str
    message: str
    done: int | None = None
    total: int | None = None
    reused: bool | None = None
    ocr: bool | None = None


@dataclass(frozen=True)
class SendResult:
    status: str  # loaded o already_loaded
    doc_id: str | None
    message: str | None
    pages: int | None = None
    chunks: int | None = None
    warnings: tuple[str, ...] = ()
    process: ProcessResult | None = None  # None si ya estaba en la biblioteca


# --- Carpetas -----------------------------------------------------------------------------------


def default_base_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "processor" if local else Path.home() / ".local" / "share" / "processor"


def work_dir_for(base: Path, sha256: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{16,64}", sha256):
        raise ValueError("huella no válida")
    return Path(base) / SENDS_DIR / sha256[:16]


def _remove_work_dir(base: Path, work: Path) -> bool:
    """Borra la carpeta de trabajo, solo si está dentro de ``<base>/envios``."""
    root = (Path(base) / SENDS_DIR).resolve()
    target = work.resolve()
    if target.parent != root or not target.exists():
        return False
    shutil.rmtree(target)
    return True


# --- Registro local ------------------------------------------------------------------------------


class SendLog:
    def __init__(self, path: Path, *, max_bytes: int = LOG_MAX_BYTES) -> None:
        self.path = Path(path)
        self.max_bytes = max_bytes

    @staticmethod
    def _value(value: object) -> str:
        if isinstance(value, bool):
            return "sí" if value else "no"
        if isinstance(value, int):
            return str(value)
        if isinstance(value, float):
            return f"{value:.1f}"
        text = " ".join(str(value).split())  # una sola línea
        if re.fullmatch(r"[A-Za-z0-9_.\-]+", text):  # valores simples (huella, DOC_ID, estado) sin comillas
            return text
        return json.dumps(text, ensure_ascii=False)

    def write(self, event: str, **fields: object) -> None:
        unknown = sorted(set(fields) - LOG_FIELDS)
        if unknown:
            raise ValueError(f"Campos no permitidos en el registro: {', '.join(unknown)}")
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        parts = " ".join(f"{k}={self._value(v)}" for k, v in fields.items() if v is not None)
        line = f"{stamp} | {__version__} | {event} | {parts}".rstrip(" |") + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line)
        self._trim()

    def _trim(self) -> None:
        size = self.path.stat().st_size
        if size <= self.max_bytes:
            return
        data = self.path.read_bytes()[-(self.max_bytes // 2):]
        cut = data.find(b"\n")
        data = data[cut + 1:] if cut >= 0 else b""
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, self.path)


# --- Envío --------------------------------------------------------------------------------------


def clean_metadata(metadata: Mapping[str, object] | None) -> dict[str, str]:
    """La ficha comprobada como en la API: campos conocidos, texto y largo máximo; vacío → sin dato."""
    out: dict[str, str] = {}
    for key, value in (metadata or {}).items():
        if key not in FORM_FIELDS:
            raise SendError(f"La ficha no tiene el campo «{key}».")
        name, limit = FORM_FIELDS[key]
        if value is None:
            continue
        if not isinstance(value, str):
            raise SendError(f"El campo {name} debe ser texto.")
        text = value.strip()
        if len(text) > limit:
            raise SendError(f"El campo {name} admite hasta {limit} caracteres (tiene {len(text)}).")
        if text:
            out[key] = text
    return out


def send(
    pdf_path: str | Path,
    *,
    api_url: str,
    token: str,
    metadata: Mapping[str, object] | None = None,
    doc_id: str | None = None,
    config: ProcessConfig | None = None,
    base_dir: str | Path | None = None,
    app_version: str = __version__,
    should_stop: Callable[[], bool] | None = None,
    on_event: Callable[[SendEvent], None] | None = None,
    log: SendLog | None = None,
) -> SendResult:
    pdf_path = Path(pdf_path)
    base = Path(base_dir) if base_dir is not None else default_base_dir()
    log = log or SendLog(base / LOG_DIR / LOG_NAME)
    emit = on_event or (lambda _event: None)
    if not pdf_path.is_file():
        raise SendError(f"No existe el archivo: {pdf_path}")
    try:
        api_url = check_api_url(api_url)
    except UploadError as exc:
        raise SendError(str(exc)) from None
    form = clean_metadata(metadata)

    started = time.monotonic()
    elapsed = lambda: time.monotonic() - started  # noqa: E731
    stage = "hash"
    sha: str | None = None
    try:
        emit(SendEvent("hash", "Calculando la huella del archivo…"))
        sha = file_sha256(pdf_path)
        log.write("inicio", archivo=pdf_path.name, huella=sha[:12])
        work = work_dir_for(base, sha)

        stage = "check"
        emit(SendEvent("check", "Comprobando si el PDF ya está en tu biblioteca…"))
        status = upload_status(api_url, token, sha, app_version=app_version)
        if status.get("status") == "already_loaded":
            return _already(status, base, work, log, elapsed, emit)

        stage = "process"
        process = process_pdf(
            pdf_path, work, config=config, should_stop=should_stop,
            on_progress=lambda e: emit(_page_event(e)),
        )  # fmt: skip
        log.write("procesado", paginas=process.page_count, ocr=process.pages_ocr,
                  reutilizadas=process.pages_reused, fallidas=len(process.failed_pages),
                  fragmentos=process.chunk_count, segundos=elapsed())  # fmt: skip

        stage = "upload"
        sizes: dict[str, int] = {}

        def on_bytes(kind: str, sent: int, total: int) -> None:
            sizes[kind] = total
            label = "el PDF" if kind == "pdf" else "los datos del documento"
            emit(SendEvent(f"upload_{kind}", f"Subiendo {label}: {_mb(sent)} de {_mb(total)}", sent, total))

        def on_step(text: str) -> None:
            if text.startswith("Cargando"):
                emit(SendEvent("load", "Guardando las páginas y los fragmentos en la biblioteca…"))

        emit(SendEvent("upload_pdf", "Subiendo el PDF…"))
        result = upload(
            process.output_path, pdf_path, api_url=api_url, token=token, doc_id=doc_id, metadata=form,
            app_version=app_version, on_step=on_step, on_bytes=on_bytes, should_stop=should_stop,
        )  # fmt: skip
        if result.status == "already_loaded":  # cargado entre la comprobación y la subida
            return _already({"doc_id": result.doc_id, "message": result.message}, base, work, log, elapsed, emit,
                            process=process)  # fmt: skip
        log.write("subido", doc_id=result.doc_id, estado=result.status, paginas=result.pages,
                  fragmentos=result.chunks, segundos=elapsed())  # fmt: skip
        if _remove_work_dir(base, work):
            log.write("carpeta_borrada", huella=sha[:12])
        message = (f"Subido: {result.doc_id} · {spanish_count(result.pages, 'página', 'páginas')} · "
                   f"{spanish_count(result.chunks, 'fragmento', 'fragmentos')}.")
        emit(SendEvent("done", message))
        return SendResult(result.status, result.doc_id, message, result.pages, result.chunks,
                          result.warnings, process)  # fmt: skip
    except (ProcessCancelled, UploadCancelled, KeyboardInterrupt):
        log.write("cancelado", etapa=stage, segundos=elapsed())
        raise SendCancelled("Se canceló. Lo ya procesado se conserva: al volver a enviarlo, sigue donde quedó.") from None
    except UploadError as exc:
        text = str(exc)
        if exc.retry and stage in ("process", "upload"):
            text = f"{text} {RETRY_HINT}"
        log.write("error", etapa=stage, error=str(exc), segundos=elapsed())
        raise SendError(text, status=exc.status) from None
    except InvalidPdfError:
        log.write("error", etapa=stage, error="El archivo no se puede abrir como PDF.", segundos=elapsed())
        raise SendError(f"No se pudo abrir el archivo como PDF: {pdf_path.name}.") from None
    except (OcrUnavailableError, PageRangeError) as exc:
        log.write("error", etapa=stage, error=str(exc), segundos=elapsed())
        raise SendError(str(exc)) from None
    except OSError as exc:  # disco lleno, permisos…: sin rutas ni detalles del documento en el registro
        log.write("error", etapa=stage, tipo_error=type(exc).__name__, segundos=elapsed())
        raise SendError(f"No se pudo leer o escribir en el disco ({type(exc).__name__}). {RETRY_HINT}") from None
    except Exception as exc:
        log.write("error", etapa=stage, tipo_error=type(exc).__name__, segundos=elapsed())
        raise


def _already(status: Mapping, base: Path, work: Path, log: SendLog, elapsed, emit, process=None) -> SendResult:
    doc = status.get("doc_id")
    message = status.get("message") or f"Este PDF ya está en tu biblioteca como {doc}."
    log.write("ya_subido", doc_id=doc, segundos=elapsed())
    if _remove_work_dir(base, work):
        log.write("carpeta_borrada", huella=work.name)
    emit(SendEvent("done", message))
    return SendResult("already_loaded", doc, message, process=process)


def _page_event(event: ProgressEvent) -> SendEvent:
    note = " (ya procesada)" if event.reused else (" (con OCR)" if event.ocr else "")
    return SendEvent("process", f"Procesando la página {spanish_number(event.done)} de {spanish_number(event.total)}{note}", event.done,
                     event.total, event.reused, event.ocr)  # fmt: skip


def spanish_number(value: int) -> str:
    """Un número entero con el punto de los miles, como en español (1.968)."""
    return f"{value:,}".replace(",", ".")


def spanish_count(value: int, singular: str, plural: str) -> str:
    """«1 fragmento», «2 páginas», «1.968 fragmentos»."""
    return f"{spanish_number(value)} {singular if value == 1 else plural}"


def _mb(size: int) -> str:
    return f"{size / 1_000_000:.1f}".replace(".", ",") + " MB"
