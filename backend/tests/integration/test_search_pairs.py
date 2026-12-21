"""Tabla permanente de pares texto/consulta para la búsqueda en español (estrategia C).

Cada fila de ``tests/data/busqueda_pares.csv`` dice si la consulta debe encontrar el texto
(``esperado`` = si/no). Las filas ``normal`` deben cumplirse siempre; las ``fallo_conocido``
documentan una limitación aceptada y solo se informan.

``esperado`` = ``familia``: "coinciden por familia (esperado)". Palabras distintas de una misma
familia que la búsqueda por raíz junta ("educativa" encuentra "educación"): el español estándar
(B) les da la misma raíz. No cuentan como aciertos ni como fallos; una prueba aparte avisa si
un cambio futuro altera ese comportamiento (decisión del 20 dic. 2026, CLAUDE.md §14). El recuento de aciertos de A, B y C
se muestra al final de la ejecución de pytest (sección "Búsqueda en español").
"""

import csv
from pathlib import Path

import psycopg
import pytest

from api.db.migrate import apply_migrations

pytestmark = pytest.mark.postgres

REPO_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"
PAIRS_FILE = Path(__file__).resolve().parents[1] / "data" / "busqueda_pares.csv"

STRATEGIES = {
    "A (sin tildes → raíz)": (
        "SELECT to_tsvector('public.spanish_unaccent'::regconfig, %(t)s)"
        " @@ plainto_tsquery('public.spanish_unaccent'::regconfig, %(q)s)"
    ),
    "B (raíz con tildes)": (
        "SELECT to_tsvector('pg_catalog.spanish'::regconfig, %(t)s)"
        " @@ plainto_tsquery('pg_catalog.spanish'::regconfig, %(q)s)"
    ),
    "C (es_tsvector + es_tsquery)": "SELECT es_tsvector(%(t)s) @@ es_tsquery(%(q)s)",
}


def load_pairs() -> list[dict[str, str]]:
    with PAIRS_FILE.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_pairs_table_is_well_formed():
    pairs = load_pairs()
    assert len(pairs) >= 50
    for row in pairs:
        assert row["esperado"] in {"si", "no", "familia"}, row
        assert row["estado"] in {"normal", "fallo_conocido"}, row
        assert row["texto"].strip() and row["consulta"].strip(), row
    assert any(row["esperado"] == "no" for row in pairs)


def test_spanish_search_pairs(empty_db, search_report):
    pairs = load_pairs()
    with psycopg.connect(empty_db) as conn:
        apply_migrations(conn, REPO_MIGRATIONS)
    results: dict[str, list[bool]] = {}
    with psycopg.connect(empty_db) as conn:
        for name, sql in STRATEGIES.items():
            results[name] = [
                conn.execute(sql, {"t": row["texto"], "q": row["consulta"]}).fetchone()[0]
                for row in pairs
            ]

    final = results["C (es_tsvector + es_tsquery)"]
    positives = [i for i, row in enumerate(pairs) if row["esperado"] == "si"]
    negatives = [i for i, row in enumerate(pairs) if row["esperado"] == "no"]

    search_report.append(f"{len(pairs)} pares: {len(positives)} deben coincidir, {len(negatives)} no.")
    family = [i for i, row in enumerate(pairs) if row["esperado"] == "familia"]
    for name, matched in results.items():
        hits = sum(matched[i] for i in positives)
        false_hits = sum(matched[i] for i in negatives)
        family_hits = sum(matched[i] for i in family)
        search_report.append(
            f"  {name:30} aciertos {hits:2}/{len(positives)}   falsas coincidencias {false_hits}/{len(negatives)}"
            f"   coinciden por familia {family_hits}/{len(family)}"
        )

    unexpected, known, fixed = [], [], []
    for i, row in enumerate(pairs):
        if row["esperado"] == "familia":
            continue  # ni acierto ni fallo: los revisa test_family_matches_are_unchanged
        ok = final[i] == (row["esperado"] == "si")
        label = f"[{row['grupo']}] «{row['texto']}» / «{row['consulta']}»"
        if row["estado"] == "fallo_conocido":
            (fixed if ok else known).append(label)
        elif not ok:
            unexpected.append(label)
    for title, items in (
        ("Fallos conocidos (aceptados)", known),
        ("Fallos conocidos que ya funcionan (actualizar la tabla)", fixed),
        ("FALLOS NO ESPERADOS", unexpected),
    ):
        if items:
            search_report.append(f"  {title}:")
            search_report.extend(f"    {item}" for item in items)

    assert unexpected == [], "Pares que no dan el resultado esperado:\n" + "\n".join(unexpected)


def test_family_matches_are_unchanged(empty_db):
    """Las filas "familia" deben seguir coincidiendo: si un cambio lo altera, hay que revisarlo
    y decidir con el desarrollador (no es un fallo de la búsqueda, es un cambio de comportamiento)."""
    rows = [row for row in load_pairs() if row["esperado"] == "familia"]
    assert len(rows) >= 4
    with psycopg.connect(empty_db) as conn:
        apply_migrations(conn, REPO_MIGRATIONS)
        changed = [
            f"«{row['consulta']}» ya no encuentra «{row['texto']}»"
            for row in rows
            if not conn.execute(STRATEGIES["C (es_tsvector + es_tsquery)"], {"t": row["texto"], "q": row["consulta"]}).fetchone()[0]
        ]
    assert changed == [], "Cambió el comportamiento por familia:\n" + "\n".join(changed)
