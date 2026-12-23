"""``GET /health``: la única ruta sin sesión. No devuelve datos.

Hace una consulta real a la base: la llamada anti-pausa de GitHub Actions la usa cada 2–3 días
para que Supabase no pause el proyecto (CLAUDE.md §15). Si la base no responde: 503.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends

from .database import get_conn

router = APIRouter()


@router.get("/health")
def health(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    conn.execute("SELECT 1").fetchone()
    return {"estado": "ok", "base_de_datos": "ok"}
