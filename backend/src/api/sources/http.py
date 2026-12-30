"""Consultas HTTP a las fuentes, con la biblioteca estándar (sin dependencias nuevas; CLAUDE.md §17).

``fetch(url, headers, timeout)`` devuelve el cuerpo o lanza :class:`FetchError`. Cada fuente
recibe la función como parámetro, así las pruebas no usan la red. Nada de esto registra la
dirección consultada: lleva la búsqueda del investigador (y nunca la clave, que va en cabecera).
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping

USER_AGENT = "sistema-apoyo-investigacion/0.1"
MAX_BYTES = 5_000_000  # ninguna respuesta de búsqueda debería acercarse

Fetch = Callable[[str, Mapping[str, str], float], bytes]
Post = Callable[[str, Mapping[str, object], Mapping[str, str], float], bytes]  # dirección, cuerpo JSON, cabeceras, tiempo


class FetchError(Exception):
    """kind: «timeout», «network» o «http» (con status y el comienzo del cuerpo)."""

    def __init__(self, kind: str, status: int | None = None, body: bytes = b""):
        super().__init__(kind if status is None else f"{kind} {status}")
        self.kind, self.status, self.body = kind, status, body


def fetch(url: str, headers: Mapping[str, str], timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **headers})
    return _send(request, timeout)


def post_json(url: str, payload: Mapping[str, object], headers: Mapping[str, str], timeout: float) -> bytes:
    """POST con un cuerpo JSON (Tavily). Mismos errores que :func:`fetch`; el cuerpo no se registra."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, method="POST",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json", "Content-Type": "application/json", **headers},
    )  # fmt: skip
    return _send(request, timeout)


def _send(request: urllib.request.Request, timeout: float) -> bytes:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310 (solo https, fijado por cada fuente)
            body = answer.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise FetchError("http", exc.code, exc.read(2_000)) from None
    except (TimeoutError, socket.timeout):
        raise FetchError("timeout") from None
    except urllib.error.URLError as exc:
        kind = "timeout" if isinstance(exc.reason, (TimeoutError, socket.timeout)) else "network"
        raise FetchError(kind) from None
    except OSError:
        raise FetchError("network") from None
    if len(body) > MAX_BYTES:
        raise FetchError("http", 200, b"respuesta demasiado grande")
    return body
