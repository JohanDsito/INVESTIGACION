"""Contadores de DOC_ID y EVID_ID (tabla id_counters, migración 0003)."""

from __future__ import annotations

import psycopg


def sync_counters(conn: psycopg.Connection, doc_max: int, evid_max: int) -> dict[str, tuple[int, int]]:
    """Sube cada contador al número dado si es mayor; nunca lo baja.

    Devuelve ``{"DOC": (antes, después), "EVID": (antes, después)}``.
    """
    changes: dict[str, tuple[int, int]] = {}
    with conn.transaction():
        for kind, highest in (("DOC", doc_max), ("EVID", evid_max)):
            before = conn.execute(
                "SELECT last_value FROM public.id_counters WHERE kind = %s FOR UPDATE", (kind,)
            ).fetchone()[0]
            after = max(before, highest)
            if after != before:
                conn.execute(
                    "UPDATE public.id_counters SET last_value = %s WHERE kind = %s", (after, kind)
                )
            changes[kind] = (before, after)
    return changes
