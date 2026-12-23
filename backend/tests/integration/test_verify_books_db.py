"""Verificador de citas con los dos libros y calibración de umbrales (CLAUDE.md §14, decisión 7).

Las citas se toman del JSON al ejecutar (el repositorio no guarda texto de los libros), con
semillas fijas. La calibración comprueba los umbrales (≥ 95 % "coincide", 75–95 % "revisar",
< 75 % "no encontrada") con:

- pasajes copiados tal cual (de *Respuestas* y del OCR de *El oficio*): deben coincidir;
- citas bien escritas frente a pasajes con OCR dañado: daño simulado (2 a 20 % de las letras,
  con confusiones típicas del OCR: "rn"/"m", "e"/"c", "l"/"i", palabras pegadas o partidas)
  y el caso real de *El oficio* ("Qualitative" leído "nunliiative"). Hasta el 20 % nunca
  deben salir "no encontrada" (que un pasaje correcto no se pierda por culpa del OCR);
- citas inventadas y pasajes con las palabras desordenadas: nunca pueden llegar al 75 %.

El informe sale al final de pytest ("Verificador de citas: calibración de umbrales").
"""

from __future__ import annotations

import random
import re
import statistics
import time
import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations
from api.search.verify import MATCH, NOT_FOUND, PARTIAL_THRESHOLD, verify

pytestmark = [pytest.mark.postgres, pytest.mark.fixtures_required]

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"
SEED = 20261223

# Citas inventadas para la prueba (no están en los libros).
INVENTED = [
    "La política educativa colombiana de los años sesenta privilegió la expansión de la cobertura sobre la calidad de la enseñanza en las zonas rurales.",
    "Los rectores de los colegios oficiales denunciaron ante el Ministerio la falta de maestros titulados en los departamentos de la costa.",
    "El Banco Mundial recomendó en 1978 reducir el gasto en educación superior para financiar la primaria universal.",
    "La deserción escolar en el campo se explica sobre todo por el trabajo infantil durante las cosechas de café.",
    "Según el informe de la misión, la eficiencia interna del sistema mejoró notablemente después de la reforma curricular.",
    "Los docentes normalistas resistieron la evaluación por competencias porque la consideraban una imposición tecnocrática.",
    "El capital cultural de las familias campesinas no fue reconocido por la escuela oficial durante el Frente Nacional.",
    "La sociología de la educación en Colombia adoptó tardíamente los conceptos de campo y habitus en sus investigaciones.",
    "En las escuelas unitarias un solo maestro atendía a los niños de los cinco grados de primaria al mismo tiempo.",
    "Las pruebas de Estado se convirtieron en el principal criterio para clasificar a los colegios y distribuir recursos públicos.",
    "Il est évident que la réussite scolaire dépend largement de l'origine sociale des élèves et de leur famille.",
    "Education quality in Latin America was measured mainly through enrollment rates until the late nineteen eighties.",
]  # fmt: skip

# Confusiones típicas del OCR (letra → lo que se lee).
CONFUSIONS = {"e": "c", "c": "e", "a": "o", "o": "a", "n": "u", "u": "n", "h": "b", "b": "h", "l": "i",
              "i": "l", "t": "l", "f": "t", "m": "rn", "s": "a", "r": "t", "d": "cl"}  # fmt: skip
NEVER_LOST_UP_TO = 0.20  # daño simulado hasta el que un pasaje correcto nunca sale "no encontrada"


def damage(text: str, rate: float, rng: random.Random) -> str:
    """Simula errores de OCR en ``rate`` de las letras (y pega palabras en ``rate / 2`` de los espacios)."""
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch.isalpha() and rng.random() < rate:
            if text[i : i + 2] == "rn":
                out.append("m")
                i += 2
                continue
            op = rng.random()
            if op < 0.6:
                out.append(CONFUSIONS.get(ch.lower(), rng.choice("aeilnorstu")))
            elif op < 0.75:
                pass  # letra perdida
            elif op < 0.85:
                out.append(ch + rng.choice("ilr"))  # letra de más
            else:
                out.append(ch + " ")  # palabra partida
        elif ch == " " and rng.random() < rate / 2:
            pass  # palabras pegadas
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def passages(data: dict, n: int, rng: random.Random, lo: int = 150, hi: int = 350) -> list[tuple[int, str]]:
    """``n`` pasajes (página PDF, texto) de entre ``lo`` y ``hi`` letras, cortados en palabras."""
    pages = [p for p in data["pages"] if len(p["clean"]["text"]) > 900]
    out: list[tuple[int, str]] = []
    while len(out) < n:
        page = rng.choice(pages)
        text = page["clean"]["text"]
        a = text.find(" ", rng.randrange(0, len(text) - hi - 1)) + 1
        b = text.rfind(" ", a, a + rng.randrange(lo, hi))
        if b - a >= lo * 0.8:
            out.append((page["pdf_page"], text[a:b]))
    return out


def _new_db(pg_cluster) -> str:
    name = f"t_verify_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE \"{name}\" TEMPLATE template0 ENCODING 'UTF8'")
    url = pg_cluster.url(name)
    with psycopg.connect(url) as conn:
        apply_migrations(conn, MIGRATIONS_DIR)
    return name


def _drop_db(pg_cluster, name: str) -> None:
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture(scope="module")
def books(pg_cluster, book_json):
    data = {name: read_document(book_json(name)) for name in ("respuestas", "oficio")}
    name = _new_db(pg_cluster)
    try:
        with psycopg.connect(pg_cluster.url(name)) as conn:
            for d in data.values():
                load_document(conn, d)
        yield pg_cluster.url(name), data
    finally:
        _drop_db(pg_cluster, name)


def _run(url: str, items: list[tuple[int | None, str]]) -> tuple[list, list[float], float]:
    """Verifica cada cita; devuelve resultados, parecidos y milisegundos por cita."""
    results = []
    start = time.perf_counter()
    with psycopg.connect(url) as conn:
        for _, quote in items:
            results.append(verify(conn, quote))
    ms = 1000 * (time.perf_counter() - start) / len(items)
    return results, [r.similarity for r in results], ms


def _line(label: str, sims: list[float], ms: float) -> str:
    s = sorted(sims)
    return (f"{label:44} n={len(s):3}  mín {s[0]:5.1f}  p10 {s[len(s) // 10]:5.1f}  "
            f"mediana {statistics.median(s):5.1f}  máx {s[-1]:5.1f}  ({ms:.0f} ms/cita)")  # fmt: skip


def _found_on(result, pdf_page: int) -> bool:
    return any(pdf_page in [p.pdf_page for p in m.pages] for m in result.matches)


# --- Criterios de aceptación ------------------------------------------------------------------


def test_a_quote_from_respuestas_gives_the_printed_page(books):
    """PDF 40 de *Respuestas* → página impresa 44 (alta)."""
    url, data = books
    text = next(p for p in data["respuestas"]["pages"] if p["pdf_page"] == 40)["clean"]["text"]
    a = text.find(" ", len(text) // 3) + 1
    quote = text[a : text.rfind(" ", a, a + 160)]
    with psycopg.connect(url) as conn:
        result = verify(conn, quote)
    assert result.verdict == MATCH
    assert result.matches[0].page_label == "p. 44"


def test_criterion_2_a_well_written_title_finds_the_ocr_damaged_passage(books):
    """La imagen de la PDF 60 dice "Qualitative"; el OCR leyó "nunliiative" (verificado el 23 dic.)."""
    url, data = books
    chunk = next(c for c in data["oficio"]["chunks"] if "nunliiative" in c["text"])
    page = next(p for p in data["oficio"]["pages"] if p["pdf_page"] == chunk["pdf_page_start"])
    with psycopg.connect(url) as conn:
        result = verify(conn, "Some Functions of Qualitative Analysis in Social Research")
    damaged = [m for m in result.matches if "nunliiative" in m.passage]
    assert damaged, [(m.page_label, m.similarity, m.passage) for m in result.matches]
    assert damaged[0].similarity >= PARTIAL_THRESHOLD
    assert [p.printed_page for p in damaged[0].pages] == [page["printed"]["page"]]


def test_criterion_7_invented_quotes_are_not_found(books):
    url, _ = books
    results, _, _ = _run(url, [(None, q) for q in INVENTED])
    assert all(r.verdict == NOT_FOUND and r.matches == () for r in results)


# --- Calibración ------------------------------------------------------------------------------


def test_calibration_exact_quotes_match_with_their_page(books, verify_report):
    url, data = books
    rng = random.Random(SEED)
    for name, label in (("respuestas", "Respuestas"), ("oficio", "El oficio (OCR tal cual)")):
        items = passages(data[name], 40, rng)
        results, sims, ms = _run(url, items)
        verify_report.append(_line(f"Copiadas de {label}", sims, ms))
        assert all(r.verdict == MATCH for r in results), sorted(sims)[:3]
        assert all(_found_on(r, page) for r, (page, _) in zip(results, items))


def test_calibration_invented_and_shuffled_quotes_never_reach_the_threshold(books, verify_report):
    url, data = books
    rng = random.Random(SEED + 1)
    _, sims, ms = _run(url, [(None, q) for q in INVENTED])
    verify_report.append(_line("Inventadas", sims, ms))
    assert max(sims) < PARTIAL_THRESHOLD
    shuffled = []
    for _, quote in passages(data["respuestas"], 20, rng):
        words = quote.split()
        rng.shuffle(words)
        shuffled.append((None, " ".join(words)))
    _, sims, ms = _run(url, shuffled)
    verify_report.append(_line("Palabras desordenadas (Respuestas)", sims, ms))
    assert max(sims) < PARTIAL_THRESHOLD


def test_calibration_half_real_quotes_are_never_a_match(books, verify_report):
    """Media cita de un libro y media del otro: a lo sumo "revisar", nunca "coincide"."""
    url, data = books
    rng = random.Random(SEED + 2)
    items = [(None, a + " " + b) for (_, a), (_, b) in
             zip(passages(data["respuestas"], 15, rng, 80, 160), passages(data["oficio"], 15, rng, 80, 160))]  # fmt: skip
    results, sims, ms = _run(url, items)
    verify_report.append(_line("Mitad de cada libro", sims, ms))
    assert all(r.verdict != MATCH for r in results)


def test_calibration_well_written_quotes_against_simulated_ocr_damage(pg_cluster, books, make_document, verify_report):
    _, data = books
    rng = random.Random(SEED + 3)
    items = passages(data["respuestas"], 30, rng)
    source = {p["pdf_page"]: p["clean"]["text"] for p in data["respuestas"]["pages"]}
    order = sorted({page for page, _ in items})
    for rate in (0.02, 0.05, 0.10, 0.15, 0.20):
        damage_rng = random.Random(int(rate * 1000))
        texts = [damage(source[page], rate, damage_rng) for page in order]
        doc = make_document(sha256=f"{int(rate * 100):02d}".ljust(64, "f"), doc_id="DOC-800", n_pages=len(texts))
        doc["chunks"] = []
        for i, text in enumerate(texts):
            doc["pages"][i]["clean"]["text"] = text
            doc["chunks"].append({
                "chunk_id": f"DOC-800-{i + 1:05d}", "index": i + 1, "text": text, "overlap_prev": 0,
                "pdf_page_start": i + 1, "pdf_page_end": i + 1,
                "printed_page_start": str(i + 11), "printed_page_end": str(i + 11),
                "printed_confidence_start": "high", "printed_confidence_end": "high",
                "page_spans": [{"pdf_page": i + 1, "char_start": 0, "char_end": len(text),
                                "line_start": 1, "line_end": 1}],
            })  # fmt: skip
        name = _new_db(pg_cluster)
        try:
            with psycopg.connect(pg_cluster.url(name)) as conn:
                load_document(conn, doc)
            results, sims, ms = _run(pg_cluster.url(name), items)
        finally:
            _drop_db(pg_cluster, name)
        found = sum(_found_on(r, order.index(page) + 1) for r, (page, _) in zip(results, items))
        verify_report.append(_line(f"Bien escrita vs OCR simulado al {int(rate * 100)} %", sims, ms)
                             + f"  encontradas {found}/{len(items)}")  # fmt: skip
        if rate <= NEVER_LOST_UP_TO:
            assert found == len(items), (rate, sorted(sims)[:3])
            assert all(r.verdict != NOT_FOUND for r in results), (rate, sorted(sims)[:3])


def test_calibration_real_ocr_case(books, verify_report):
    url, data = books
    with psycopg.connect(url) as conn:
        result = verify(conn, "Some Functions of Qualitative Analysis in Social Research")
    for m in result.matches:
        passage = re.sub(r"\s+", " ", m.passage)
        verify_report.append(f"  Título bien escrito → {m.page_label}: {m.similarity:.1f} % «{passage}»")
    assert any("nunliiative" in m.passage for m in result.matches)
