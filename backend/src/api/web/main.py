"""Instancia de la API para uvicorn: ``uvicorn api.web.main:app``.

La configuración sale del entorno (``DATABASE_URL`` y las de :mod:`api.web.settings`). Si falta
o no es válida, el proceso termina con el mensaje en español, sin traza ni secretos.
"""

from api.db.config import ConfigError

from .app import create_app

try:
    app = create_app()
except ConfigError as exc:
    raise SystemExit(f"Error de configuración: {exc}") from None
