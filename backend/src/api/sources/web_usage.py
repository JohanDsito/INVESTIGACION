"""Cuántas búsquedas web quedan en el mes (CLAUDE.md §21, tarea 1; ajuste 1 del 30 dic. 2026).

- **El sistema cuenta los créditos** que gasta (``admin.web_search_usage``, migración 0021): un número por mes
  de Colombia y buscador, **nunca la consulta**. El contador vuelve a 0 el día 1.
- **Uso oficial de Tavily**: ``GET /usage`` (``account.plan_usage`` / ``plan_limit``;
  :func:`api.sources.tavily.account_usage`). Si responde, se toma su número más los créditos que el sistema
  gastó después de esa respuesta, **pero nunca menos de lo que el sistema contó**: con la clave real, Tavily
  seguía diciendo 0 varios minutos después de gastar 14 créditos (30 dic. 2026). Se pide como mucho una vez cada :data:`MIN_INTERVAL_S` segundos (Tavily
  permite 10 consultas de uso cada 10 minutos). Si no responde, se usa la cuenta del sistema con el límite
  configurado (``TAVILY_MONTHLY_CREDITS``, 1.000 por defecto: el plan gratis).
- La documentación de Tavily no dice cuándo empieza su ciclo de facturación: si no coincide con el mes,
  manda el mayor de los dos números.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import psycopg

from api.sources.tavily import AccountUsage

MIN_INTERVAL_S = 300
MONTH_SQL = "date_trunc('month', now() AT TIME ZONE 'America/Bogota')::date"


def current_month(conn: psycopg.Connection) -> date:
    return conn.execute(f"SELECT {MONTH_SQL}").fetchone()[0]


def record(conn: psycopg.Connection, totals: dict[str, int]) -> None:
    """Suma los créditos gastados en una petición (``{"tavily": 3}``) al mes actual."""
    for provider, credits in sorted(totals.items()):
        if credits <= 0:
            continue
        conn.execute(
            f"INSERT INTO admin.web_search_usage (month, provider, credits) VALUES ({MONTH_SQL}, %s, %s) "
            "ON CONFLICT (month, provider) DO UPDATE "
            "SET credits = admin.web_search_usage.credits + EXCLUDED.credits, updated_at = now()",
            (provider, credits),
        )


def month_credits(conn: psycopg.Connection, provider: str) -> int:
    row = conn.execute(
        f"SELECT credits FROM admin.web_search_usage WHERE month = {MONTH_SQL} AND provider = %s", (provider,)
    ).fetchone()
    return row[0] if row else 0


@dataclass(frozen=True)
class Official:
    usage: AccountUsage
    own_at_fetch: int  # créditos contados por el sistema cuando Tavily respondió
    month: date


class OfficialCache:
    """Última respuesta de ``GET /usage`` (en memoria; en Render se pierde al reiniciar, y está bien)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._value: Official | None = None
        self._asked_at: float | None = None
        self._asked_month: date | None = None

    def get(self, ask: Callable[[], AccountUsage | None], *, own: int, month: date) -> Official | None:
        with self._lock:
            now = self._clock()
            fresh = self._asked_at is not None and now - self._asked_at < MIN_INTERVAL_S
            if not (fresh and self._asked_month == month):
                usage = ask()
                self._asked_at, self._asked_month = now, month
                self._value = Official(usage, own, month) if usage is not None else None
            return self._value


def _next_month(month: date) -> date:
    return date(month.year + 1, 1, 1) if month.month == 12 else date(month.year, month.month + 1, 1)


def compute(*, own: int, official: Official | None, default_limit: int, per_search: int, month: date) -> dict:
    if official is not None and official.month == month:
        # El número oficial puede ir atrasado (visto: 0 minutos después de gastar 14), así que nunca
        # baja de lo que este sistema contó; gana si es mayor (créditos gastados fuera del sistema).
        estimate = official.usage.used + max(0, own - official.own_at_fetch)
        used, origin = (estimate, "tavily") if estimate > own else (own, "system")
        limit = official.usage.limit or default_limit
    else:
        used, limit, origin = own, default_limit, "system"
    remaining = max(0, limit - used)
    per_search = max(1, per_search)
    return {
        "provider": "tavily",
        "origin": origin,
        "used": used,
        "limit": limit,
        "remaining_credits": remaining,
        "credits_per_search": per_search,
        "remaining_searches": remaining // per_search,
        "month": month.strftime("%Y-%m"),
        "resets_on": _next_month(month).isoformat(),
    }
