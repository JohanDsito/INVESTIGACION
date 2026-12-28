"""Glosario español–inglés: vocabulario inicial (CLAUDE.md §19, tarea 1).

- ``db/seeds/glosario_es_en.tsv``: vocabulario general de investigación educativa que escribió Claude
  (no es material del cliente). Columnas separadas por tabulador: español, inglés y nota opcional.
- ``read_seed`` lo lee y lo comprueba antes de conectar a la base: una línea mala no toca nada.
- ``load_seed`` agrega solo los pares que faltan, como «propuesto, por revisar» (``origin = 'seed'``).
  Nunca toca lo confirmado, editado o borrado: cada entrada del archivo guarda su par original
  (``seed_key``), que no cambia aunque el investigador la edite, y un par que él agregó a mano tampoco
  se vuelve a proponer (índice único del par).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING

import psycopg

if TYPE_CHECKING:
    from api.sources.translate import GlossaryEntry

SEED_FILE = Path("db") / "seeds" / "glosario_es_en.tsv"
MAX_TERM = 200
_HEADER = ("español", "inglés")


class GlossaryError(Exception):
    """Archivo del glosario que no se puede usar; el mensaje, en español, dice qué línea falla."""


@dataclass(frozen=True)
class SeedEntry:
    term_es: str
    term_en: str
    note: str | None


@dataclass(frozen=True)
class SeedResult:
    added: int  # pares nuevos, como «propuesto»
    already: int  # pares que ya estaban (del archivo o agregados por el investigador)


def norm_term(text: str) -> str:
    """Igual que ``f_norm_term`` de la base: sin tildes, minúsculas y espacios simples."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(plain.lower().split())


def seed_key(entry: SeedEntry) -> str:
    return f"{norm_term(entry.term_es)}|{norm_term(entry.term_en)}"


def read_seed(path: Path) -> list[SeedEntry]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise GlossaryError(f"No se encontró el archivo del glosario: {path}") from None
    except UnicodeDecodeError:
        raise GlossaryError(f"El archivo del glosario no está en UTF-8: {path}") from None
    entries: list[SeedEntry] = []
    seen: dict[str, int] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        cells = raw.split("\t")
        if tuple(c.strip().lower() for c in cells[:2]) == _HEADER:
            continue
        if not 2 <= len(cells) <= 3:
            raise GlossaryError(
                f"Línea {number}: se esperan 2 o 3 columnas separadas por tabulador (español, inglés y nota)."
            )
        es, en = (" ".join(c.split()) for c in cells[:2])
        note = " ".join(cells[2].split()) if len(cells) == 3 else ""
        if not es or not en:
            raise GlossaryError(f"Línea {number}: el término en español o en inglés está vacío.")
        if len(es) > MAX_TERM or len(en) > MAX_TERM:
            raise GlossaryError(f"Línea {number}: un término pasa de {MAX_TERM} caracteres.")
        entry = SeedEntry(es, en, note or None)
        key = seed_key(entry)
        if key in seen:
            raise GlossaryError(f"Línea {number}: el par «{es}» → «{en}» repite el de la línea {seen[key]}.")
        seen[key] = number
        entries.append(entry)
    return entries


def active_entries(conn: psycopg.Connection) -> list[GlossaryEntry]:
    """El glosario que traduce: sin las entradas borradas, por número (el orden del archivo inicial)."""
    from api.sources.translate import GlossaryEntry

    rows = conn.execute(
        "SELECT id, term_es, term_en, status FROM glossary_terms WHERE deleted_at IS NULL ORDER BY id"
    ).fetchall()
    return [GlossaryEntry(*row) for row in rows]


def load_seed(conn: psycopg.Connection, entries: list[SeedEntry]) -> SeedResult:
    added = 0
    for entry in entries:
        cursor = conn.execute(
            "INSERT INTO glossary_terms (term_es, term_en, note, status, origin, seed_key) "
            "VALUES (%s, %s, %s, 'proposed', 'seed', %s) ON CONFLICT DO NOTHING",
            (entry.term_es, entry.term_en, entry.note, seed_key(entry)),
        )
        added += cursor.rowcount
    return SeedResult(added=added, already=len(entries) - added)
