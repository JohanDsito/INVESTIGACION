"""Almacenamiento de archivos (PDF y JSON completo), compatible con S3 (Paso API, tareas 5 y 6).

Decisión del 24 dic. 2026 (opción c, CLAUDE.md §15): el código sirve para cualquier servicio
compatible con S3 (Cloudflare R2, Backblaze B2…); el proveedor se elige con el cliente.

- Los archivos se nombran por ``sha256``, no por DOC_ID: ``docs/<sha256>/original.pdf`` y
  ``docs/<sha256>/procesado.json.gz``.
- El bucket es privado. Se entra solo con **enlaces firmados** que vencen: para leer el PDF
  (5 minutos) y para que el procesador suba los archivos directo, sin pasar por la API.
- Dos versiones con la misma interfaz: :class:`S3Store` (boto3, firma v4) y :class:`MemoryStore`
  (en memoria, con firma y vencimiento simulados; para las pruebas).

Este módulo no tiene que ver con :mod:`api.db.storage`, que mide el espacio de la base de datos.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import parse_qs, quote, urlencode, urlsplit

PDF_NAME = "original.pdf"
JSON_NAME = "procesado.json.gz"
PDF_TYPE = "application/pdf"
JSON_TYPE = "application/gzip"

ENV_VARS = (
    "STORAGE_ENDPOINT",
    "STORAGE_BUCKET",
    "STORAGE_ACCESS_KEY_ID",
    "STORAGE_SECRET_ACCESS_KEY",
)
DEFAULT_REGION = "auto"  # la que pide R2; B2 usa la de su dirección (p. ej. us-east-005)


class StorageConfigError(ValueError):
    """Configuración del almacenamiento incompleta o inválida. El mensaje está en español."""


class LinkError(Exception):
    """Enlace firmado inválido o vencido (solo :class:`MemoryStore`)."""


def pdf_key(sha256: str) -> str:
    return f"docs/{sha256}/{PDF_NAME}"


def json_key(sha256: str) -> str:
    return f"docs/{sha256}/{JSON_NAME}"


@dataclass(frozen=True)
class StorageSettings:
    endpoint: str
    bucket: str
    access_key_id: str
    secret_access_key: str = field(repr=False)
    region: str = DEFAULT_REGION


def storage_settings(values: Mapping[str, str]) -> StorageSettings | None:
    """Lee la configuración de ``values`` (entorno o ``.env``).

    ``None`` si no hay ninguna variable: la API arranca y la descarga de PDF responde 503.
    Con solo algunas, :class:`StorageConfigError` (nombra las que faltan, nunca los valores).
    """
    present = {name: values.get(name, "").strip() for name in ENV_VARS}
    if not any(present.values()):
        return None
    missing = [name for name, value in present.items() if not value]
    if missing:
        raise StorageConfigError(
            "Falta configurar el almacenamiento de archivos: " + ", ".join(missing)
            + ". Pon todas las variables STORAGE_* o ninguna."
        )
    endpoint = present["STORAGE_ENDPOINT"]
    if not endpoint.startswith("https://"):
        raise StorageConfigError("STORAGE_ENDPOINT debe empezar por https://.")
    return StorageSettings(
        endpoint=endpoint.rstrip("/"),
        bucket=present["STORAGE_BUCKET"],
        access_key_id=present["STORAGE_ACCESS_KEY_ID"],
        secret_access_key=present["STORAGE_SECRET_ACCESS_KEY"],
        region=values.get("STORAGE_REGION", "").strip() or DEFAULT_REGION,
    )


def content_disposition(filename: str) -> str:
    """``inline`` con el nombre del archivo: el navegador abre el PDF y, si se guarda, con su nombre.
    Versión ASCII para navegadores antiguos y la exacta en UTF-8 (RFC 6266)."""
    plain = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode()
    plain = "".join(c if c.isprintable() and c not in '"\\;' else "_" for c in plain) or "documento.pdf"
    return f"inline; filename=\"{plain}\"; filename*=UTF-8''{quote(filename, safe='')}"


class ObjectStore(Protocol):
    def presigned_get(self, key: str, *, expires_in: int, filename: str | None = None) -> str:
        """Enlace para leer ``key`` durante ``expires_in`` segundos."""

    def presigned_put(self, key: str, *, expires_in: int, content_type: str) -> str:
        """Enlace para escribir ``key``; quien sube debe enviar ``Content-Type: content_type``."""

    def size(self, key: str) -> int | None:
        """Tamaño en bytes de ``key``, o ``None`` si no existe."""


class S3Store:
    """Servicio compatible con S3 (R2, B2…), con boto3. Firmar no usa la red; ``size`` sí."""

    def __init__(self, settings: StorageSettings) -> None:
        import boto3  # solo si hay almacenamiento configurado: ~22 MB y 0,7 s (medido)
        from botocore.config import Config

        self.bucket = settings.bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.endpoint,
            region_name=settings.region,
            aws_access_key_id=settings.access_key_id,
            aws_secret_access_key=settings.secret_access_key,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=10,
                read_timeout=30,
            ),
        )

    def presigned_get(self, key: str, *, expires_in: int, filename: str | None = None) -> str:
        params = {"Bucket": self.bucket, "Key": key, "ResponseContentType": PDF_TYPE}
        if filename:
            params["ResponseContentDisposition"] = content_disposition(filename)
        return self._client.generate_presigned_url("get_object", Params=params, ExpiresIn=expires_in)

    def presigned_put(self, key: str, *, expires_in: int, content_type: str) -> str:
        return self._client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=expires_in,
        )

    def size(self, key: str) -> int | None:
        from botocore.exceptions import ClientError

        try:
            return int(self._client.head_object(Bucket=self.bucket, Key=key)["ContentLength"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise


@dataclass
class _Stored:
    data: bytes
    content_type: str


class MemoryStore:
    """Almacén en memoria para las pruebas y el desarrollo local.

    Imita lo que importa de un enlace firmado: lleva el método, la clave, el vencimiento y una
    firma HMAC con un secreto que no sale de aquí; :meth:`accept_put` y :meth:`read` lo
    comprueban como lo haría el servicio. ``base_url`` permite servirlo por HTTP en una prueba.
    """

    def __init__(self, base_url: str = "memory://almacen", *, bucket: str = "pruebas",
                 clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self.base_url = base_url.rstrip("/")
        self.bucket = bucket
        self.objects: dict[str, _Stored] = {}
        self._secret = secrets.token_bytes(32)
        self._clock = clock

    # --- interfaz ---------------------------------------------------------------------------

    def presigned_get(self, key: str, *, expires_in: int, filename: str | None = None) -> str:
        extra = {"disposition": content_disposition(filename)} if filename else {}
        return self._sign("GET", key, expires_in, extra)

    def presigned_put(self, key: str, *, expires_in: int, content_type: str) -> str:
        return self._sign("PUT", key, expires_in, {"type": content_type})

    def size(self, key: str) -> int | None:
        stored = self.objects.get(key)
        return None if stored is None else len(stored.data)

    # --- lo que haría el servicio con un enlace --------------------------------------------

    def accept_put(self, url: str, data: bytes, content_type: str | None) -> str:
        """Guarda ``data`` si el enlace es de subida, válido y vigente. Devuelve la clave."""
        key, params = self._check("PUT", url)
        if content_type != params["type"]:
            raise LinkError(f"Content-Type distinto del firmado ({content_type!r} ≠ {params['type']!r})")
        self.objects[key] = _Stored(data, content_type)
        return key

    def read(self, url: str) -> tuple[bytes, dict[str, str]]:
        """Contenido y cabeceras de respuesta de un enlace de lectura válido y vigente."""
        key, params = self._check("GET", url)
        stored = self.objects.get(key)
        if stored is None:
            raise LinkError("No existe el archivo")
        headers = {"Content-Type": PDF_TYPE}
        if "disposition" in params:
            headers["Content-Disposition"] = params["disposition"]
        return stored.data, headers

    # --- firma ------------------------------------------------------------------------------

    def _payload(self, method: str, key: str, params: Mapping[str, str]) -> bytes:
        return "\n".join([method, key, *(f"{k}={params[k]}" for k in sorted(params))]).encode()

    def _sign(self, method: str, key: str, expires_in: int, extra: Mapping[str, str]) -> str:
        params = {"expires": str(int(self._clock()) + int(expires_in)), "method": method, **extra}
        params["signature"] = hmac.new(self._secret, self._payload(method, key, params), hashlib.sha256).hexdigest()
        return f"{self.base_url}/{self.bucket}/{quote(key)}?{urlencode(params)}"

    def _check(self, method: str, url: str) -> tuple[str, dict[str, str]]:
        parts = urlsplit(url)
        prefix = urlsplit(self.base_url).path.rstrip("/") + f"/{self.bucket}/"
        if not parts.path.startswith(prefix):
            raise LinkError("El enlace no es de este almacén")
        key = parts.path[len(prefix):]
        params = {k: v[0] for k, v in parse_qs(parts.query).items()}
        signature = params.pop("signature", "")
        expected = hmac.new(self._secret, self._payload(method, key, params), hashlib.sha256).hexdigest()
        if params.get("method") != method or not hmac.compare_digest(signature, expected):
            raise LinkError("Firma inválida")
        if int(params["expires"]) < self._clock():
            raise LinkError("El enlace venció")
        return key, params


def make_store(settings: StorageSettings | None) -> ObjectStore | None:
    return S3Store(settings) if settings is not None else None
