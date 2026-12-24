"""Llamada contra la pausa de Supabase (Paso API, tarea 7).

Supabase gratis pausa el proyecto tras 7 días sin actividad. GitHub Actions ejecuta este script
cada 2 días: llama a /health de la API, que despierta Render y hace una consulta real a la base.

- Éxito: respuesta 200 con {"status": "ok", "database": "ok"}.
- Render dormido tarda ~1 min en despertar y puede responder 502/503 mientras tanto: se reintenta.
- Si ningún intento sale bien, termina con código 1 y una anotación de error, para que GitHub
  marque la ejecución como fallida y avise.

Solo biblioteca estándar. No imprime cabeceras ni el cuerpo completo de la respuesta.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

DEFAULT_URL = "https://investigacion-y1n1.onrender.com/health"
ATTEMPTS = 6
TIMEOUT_S = 90
WAIT_S = 20


@dataclass(frozen=True)
class Check:
    ok: bool
    detail: str


def judge(status: int | None, body: bytes) -> Check:
    """Decide si una respuesta de /health indica que la API y la base responden."""
    if status is None:
        return Check(False, "sin respuesta")
    if status != 200:
        return Check(False, f"HTTP {status}")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return Check(False, "HTTP 200 pero la respuesta no es JSON")
    if not isinstance(data, dict):
        return Check(False, "HTTP 200 pero la respuesta no tiene la forma esperada")
    if data.get("status") == "ok" and data.get("database") == "ok":
        return Check(True, "API y base de datos responden")
    return Check(False, "HTTP 200 pero la base no respondió bien")


def fetch(url: str, timeout: float) -> tuple[int | None, bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "anti-pausa/1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(4096), ""
    except urllib.error.HTTPError as error:
        return error.code, error.read(4096), ""
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        reason = getattr(error, "reason", error)
        return None, b"", type(reason).__name__


def run(url: str, *, attempts: int = ATTEMPTS, timeout: float = TIMEOUT_S, wait: float = WAIT_S,
        fetcher=fetch, sleep=time.sleep, out=print) -> int:
    if not url.startswith("https://"):
        out(f"::error title=Anti-pausa::La dirección debe empezar por https:// ({url!r}).")
        return 1
    start = time.monotonic()
    last = Check(False, "sin intentos")
    for attempt in range(1, attempts + 1):
        status, body, error = fetcher(url, timeout)
        last = judge(status, body)
        elapsed = time.monotonic() - start
        note = f" ({error})" if error else ""
        out(f"Intento {attempt}/{attempts}: {last.detail}{note} — {elapsed:.0f} s")
        if last.ok:
            return 0
        if attempt < attempts:
            sleep(wait)
    out(f"::error title=Anti-pausa::{url} no respondió bien tras {attempts} intentos "
        f"(último: {last.detail}). Supabase puede pausarse si esto sigue fallando: "
        "revisa Render y Supabase.")
    return 1


if __name__ == "__main__":
    target = sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip() else DEFAULT_URL
    sys.exit(run(target))
