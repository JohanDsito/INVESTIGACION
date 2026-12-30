"""Guía del programa del PC del cliente, en ``/guia-programa`` (CLAUDE.md §20, tarea 6).

Pública y sin sesión: el aviso «hay una versión nueva» del programa enlaza aquí (``DESKTOP_GUIDE_URL``),
y el cliente la abre antes de haber entrado. Solo lleva la guía (HTML, estilos y capturas del programa
hechas en Windows Sandbox con un usuario de prueba): ningún dato del servidor ni de usuarios. No se deja
indexar (``X-Robots-Tag`` en ``api.web.app`` y ``<meta name="robots">`` en la página).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

GUIDE_DIR = Path(__file__).with_name("guia")
GUIDE_PATH = "/guia-programa"
NO_INDEX = "noindex, nofollow"

router = APIRouter()


@router.get(GUIDE_PATH)
def guide() -> FileResponse:
    """La guía del programa del PC (pública: sin datos)."""
    return FileResponse(GUIDE_DIR / "index.html", media_type="text/html; charset=utf-8")


def install(app: FastAPI) -> None:
    app.include_router(router)
    app.mount(f"{GUIDE_PATH}/archivos", StaticFiles(directory=GUIDE_DIR, check_dir=False), name="guia")
