"""Tiempos de respuesta con unas 15.000 páginas simuladas (tarea 7 del Paso 3, CLAUDE.md §14).

Solo corre con ``pytest --medir-tiempos`` (tarda 3–4 minutos). Biblioteca simulada: los dos
libros y 26 copias de cada uno (otro sha256 y otro DOC_ID), más una de *Respuestas*: 14.999
páginas, ~54.000 fragmentos. Después, ``VACUUM ANALYZE`` (como haría el autovacuum).

De cada consulta se mide la primera ejecución y la mediana de las siguientes, en local, con
el clúster de prueba. **Salvedades**: las copias repiten el vocabulario (una palabra común
aparece 27 veces más, una biblioteca real tendrá más palabras distintas); y en Render con
Supabase cada búsqueda suma la latencia de red de sus 11–16 consultas a la base y una CPU
compartida: allí se vuelve a medir en el Paso API.

Falla si alguna mediana pasa de ``LIMIT_MS``. Las cifras salen al final de pytest, en la
sección "Tiempos de respuesta con 15.000 páginas simuladas".
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import random
import statistics
import time
import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations
from api.search.engine import search
from api.search.verify import verify

pytestmark = [pytest.mark.postgres, pytest.mark.fixtures_required, pytest.mark.timing]

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"
COPIES = 27  # pares de libros (549 páginas cada uno), más una copia de Respuestas: 14.999 páginas
LIMIT_MS = 3000
RUNS = 3

# Grupos de sinónimos inventados para medir (la lista real está pendiente con el cliente).
SYNONYMS = {
    "campo": ["campo", "espacio social", "universo social"],
    "habitus": ["habitus", "disposiciones", "esquemas de percepción"],
    "escuela": ["sistema escolar", "sistema de enseñanza", "escuela"],
}
SEARCHES = [
    ("campo", {"synonyms": False}, "palabra muy común"),
    ("sociólogo", {}, "palabra muy común"),
    ("campo", {}, "palabra muy común, con sinónimos"),
    ("capital cultural", {}, "dos palabras"),
    ('"oficio de sociólogo"', {}, "frase"),
    ("habitus -campo", {"synonyms": False}, "exclusión"),
    ("habitus campo", {}, "dos términos con sinónimos"),
    ("sistema escolar", {}, "término de dos palabras con sinónimos"),
    ("sociologia de la educacion", {}, "sin tildes"),
    ("Some Functions of Qualitative Analysis in Social Research", {}, "título en inglés (con aproximadas)"),
    ("nunliiative", {}, "palabra rara"),
    ("xqzw", {}, "sin resultados (con aproximadas)"),
]


@pytest.fixture(scope="module")
def library(pg_cluster, book_json):
    books = [read_document(book_json(name)) for name in ("respuestas", "oficio")]
    name = f"t_timing_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE \"{name}\" TEMPLATE template0 ENCODING 'UTF8'")
    url = pg_cluster.url(name)
    try:
        start = time.perf_counter()
        pages = 0
        with psycopg.connect(url) as conn:
            apply_migrations(conn, MIGRATIONS_DIR)
            for i, source in enumerate(books * COPIES + books[:1]):
                data = source
                if i >= len(books):
                    data = copy.deepcopy(source)
                    data["document"]["sha256"] = hashlib.sha256(f"copia-{i}".encode()).hexdigest()
                    data["document"]["doc_id"] = f"DOC-{1000 + i}"
                load_document(conn, data)
                pages += data["document"]["page_count"]
            for label, terms in SYNONYMS.items():
                (gid,) = conn.execute(
                    "INSERT INTO synonym_groups (label) VALUES (%s) RETURNING id", (label,)
                ).fetchone()
                for term in terms:
                    conn.execute("INSERT INTO synonym_terms (group_id, term) VALUES (%s, %s)", (gid, term))
            conn.commit()
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("VACUUM ANALYZE")
            (chunks,) = conn.execute("SELECT count(*) FROM chunks").fetchone()
            (size,) = conn.execute("SELECT pg_database_size(current_database())").fetchone()
        info = (f"Biblioteca simulada: {pages} páginas, {chunks} fragmentos, {size / 1e6:.0f} MB "
                f"(carga en {time.perf_counter() - start:.0f} s)")  # fmt: skip
        yield url, books, info, pages
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _timed(fn) -> tuple[object, float, float]:
    """Resultado, milisegundos de la primera ejecución y mediana de las ``RUNS`` siguientes."""
    start = time.perf_counter()
    result = fn()
    first = 1000 * (time.perf_counter() - start)
    runs = []
    for _ in range(RUNS):
        start = time.perf_counter()
        fn()
        runs.append(1000 * (time.perf_counter() - start))
    return result, first, statistics.median(runs)


def test_search_times(library, timing_report):
    url, _, info, pages = library
    assert pages >= 14_900
    timing_report.append(info)
    timing_report.append("Búsqueda (20 resultados):")
    slow = []
    with psycopg.connect(url) as conn:
        for text, options, kind in SEARCHES:
            result, first, median = _timed(lambda: search(conn, text, **options))
            extra = " sin sinónimos" if options.get("synonyms") is False else ""
            timing_report.append(
                f"  {text!r:60}{extra:15} {median:6.0f} ms (primera {first:5.0f})  "
                f"coinciden {result.total:6}  [{kind}]"
            )
            if median > LIMIT_MS:
                slow.append((text, round(median)))
    assert not slow, slow


# "Mostrar más" en la interfaz (Paso 4, tarea 4): la misma búsqueda con límite 20, 40… hasta 200.
MANY = [
    ("campo", {"synonyms": False}, "palabra muy común"),
    ("sociólogo", {}, "palabra muy común"),
    ("campo", {}, "palabra muy común, con sinónimos"),
    ("capital cultural", {}, "dos palabras"),
    ("habitus -campo", {"synonyms": False}, "exclusión"),
]
LIMITS = (20, 40, 200)


def test_many_results_times(library, timing_report):
    import json

    from api.web.library import _hit

    url, _, _, _ = library
    timing_report.append("Más resultados (límite 20 / 40 / 200), con el tamaño de la respuesta de 200:")
    slow, unstable = [], []
    with psycopg.connect(url) as conn:
        for text, options, kind in MANY:
            cells, refs = [], {}
            for limit in LIMITS:
                result, first, median = _timed(lambda: search(conn, text, limit=limit, **options))
                cells.append(f"{median:5.0f}")
                refs[limit] = [(h.doc_id, h.chunk_index) for h in result.hits]
                if median > LIMIT_MS:
                    slow.append((text, limit, round(median)))
            body = json.dumps([_hit(h) for h in result.hits], ensure_ascii=False).encode()
            for small, big in zip(LIMITS, LIMITS[1:]):
                if refs[big][: len(refs[small])] != refs[small]:
                    unstable.append((text, small, big))
            extra = " sin sinónimos" if options.get("synonyms") is False else ""
            order = "por relevancia" if result.ranked else "sin ordenar"
            timing_report.append(
                f"  {text!r:20}{extra:15} {' / '.join(cells)} ms  {len(result.hits):3} resultados, "
                f"{len(body) / 1024:4.0f} KB  coinciden {result.total:6} ({order})  [{kind}]"
            )
    assert not unstable, unstable
    assert not slow, slow


def _calibration_module():
    """Las mismas citas que la calibración (``test_verify_books_db.py``)."""
    path = Path(__file__).with_name("test_verify_books_db.py")
    spec = importlib.util.spec_from_file_location("verify_calibration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_verify_times(library, timing_report):
    calibration = _calibration_module()
    INVENTED, passages = calibration.INVENTED, calibration.passages
    url, books, _, _ = library
    rng = random.Random(7)
    quotes = ([("copiada de Respuestas", q) for _, q in passages(books[0], 5, rng)]
              + [("copiada de El oficio", q) for _, q in passages(books[1], 5, rng)]
              + [("inventada", q) for q in INVENTED[:5]]
              + [("título con OCR dañado", "Some Functions of Qualitative Analysis in Social Research")])  # fmt: skip
    timing_report.append("Verificador:")
    medians: dict[str, list[float]] = {}
    with psycopg.connect(url) as conn:
        for kind, quote in quotes:
            _, _, median = _timed(lambda: verify(conn, quote))
            medians.setdefault(kind, []).append(median)
    for kind, values in medians.items():
        timing_report.append(f"  {kind:24} mediana {statistics.median(values):6.0f} ms  máx {max(values):6.0f} ms  (n={len(values)})")
    worst = max(v for values in medians.values() for v in values)
    assert worst <= LIMIT_MS, worst
