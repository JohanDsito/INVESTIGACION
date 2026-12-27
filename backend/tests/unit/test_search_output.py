"""Texto de los comandos ``buscar`` y ``verificar`` (sin base de datos)."""

from types import SimpleNamespace

from api.db.search_output import excerpt, number, search_lines, verification_lines
from api.search.engine import APPROXIMATE, EXACT, DocCount, Hit
from api.search.pages import PageRef
from api.search.verify import MATCH, NOT_FOUND, PARTIAL, QuoteMatch, Verification

SURE = PageRef(40, "44", "high")
INFERRED = PageRef(41, "45", "inferred", raw="4 5")
NONE = PageRef(42, None, "none", needs_review=True)


def _hit(text, highlights=(), *, source=EXACT, pages=(SURE,), score=1.234, similarity=None):
    return Hit(
        doc_id="DOC-100", source_file="libro.pdf", title="Un libro", chunk_index=7, text=text,
        score=score, exact_words=1, pages=pages, match_pages=pages, highlights=tuple(highlights),
        source=source, similarity=similarity,
    )  # fmt: skip


def _result(hits, total=None, approximate_total=None, warnings=(), notes=(), *, ranked=True,
            upper_bound=False, approximate_status="done", doc_counts=()):
    query = SimpleNamespace(warnings=tuple(warnings), notes=tuple(notes))
    return SimpleNamespace(
        query=query, hits=tuple(hits), total=len(hits) if total is None else total,
        approximate_total=approximate_total, warnings=tuple(warnings), notes=tuple(notes),
        ranked=ranked, total_is_upper_bound=upper_bound, approximate_status=approximate_status,
        doc_counts=tuple(doc_counts),
    )  # fmt: skip


# --- excerpt -----------------------------------------------------------------------------------


def test_short_text_is_shown_whole_with_marks():
    assert excerpt("el campo escolar", [(3, 8)]) == "el **campo** escolar"


def test_overlapping_highlights_are_merged():
    assert excerpt("capital cultural", [(0, 7), (3, 16)]) == "**capital cultural**"


def test_whitespace_and_line_breaks_are_collapsed():
    assert excerpt("una\n\nlínea   y\notra", []) == "una línea y otra"


def test_long_text_is_cut_around_the_first_highlight_at_word_boundaries():
    words = [f"palabra{i}" for i in range(200)]
    text = " ".join(words)
    start = text.index("palabra120")
    out = excerpt(text, [(start, start + len("palabra120"))], width=100)
    assert out.startswith("…") and out.endswith("…")
    assert "**palabra120**" in out
    body = out.strip("…").replace("**", "")
    assert all(w.startswith("palabra") for w in body.split())  # sin palabras cortadas
    assert len(body) <= 100


def test_full_shows_the_whole_text():
    text = "x " * 400
    assert excerpt(text, [], width=50, full=True) == " ".join(text.split())


def test_number_uses_decimal_comma():
    assert number(93.04) == "93,0"
    assert number(1.234, 2) == "1,23"


# --- buscar ------------------------------------------------------------------------------------


def test_search_lines_show_page_source_and_highlight():
    lines = search_lines(_result([_hit("el campo escolar", [(3, 8)])]), limit=20, approximate=True, synonyms=True)
    text = "\n".join(lines)
    assert "DOC-100-00007 · p. 44 · coincidencia exacta · relevancia 1,23" in text
    assert "Un libro (libro.pdf)" in text
    assert "el **campo** escolar" in text


def test_doubtful_pages_keep_their_marks():
    hit = _hit("texto", pages=(INFERRED, NONE))
    text = "\n".join(search_lines(_result([hit]), limit=20, approximate=True, synonyms=True))
    assert "p. 45 (inferida; se leyó «4 5»)" in text
    assert "sin página impresa (PDF 42) · por verificar" in text


def test_approximate_hits_show_similarity_and_go_after():
    hits = [_hit("uno"), _hit("dos", source=APPROXIMATE, score=None, similarity=0.72)]
    text = "\n".join(search_lines(_result(hits, total=1, approximate_total=3), limit=20,
                                  approximate=True, synonyms=True))  # fmt: skip
    assert "aproximada · parecido 72 %" in text
    assert "1 exacta(s) y 1 aproximada(s)" in text
    assert "3 fragmento(s) más solo por la búsqueda aproximada" in text


def test_approximate_not_calculated_or_disabled_is_said():
    full = "\n".join(search_lines(_result([_hit("a")], total=50), limit=1, approximate=True, synonyms=True))
    assert "aproximadas sin calcular (las exactas llenan los 1 puestos)" in full
    off = "\n".join(search_lines(_result([_hit("a")]), limit=20, approximate=False, synonyms=True))
    assert "búsqueda aproximada desactivada" in off


def test_unranked_results_say_so():
    counts = [DocCount("DOC-100", "Un libro", "libro.pdf", 18000), DocCount("DOC-1000", None, "otro.pdf", 711)]
    result = _result([_hit("la calidad", [(3, 10)], score=None)], total=18711, ranked=False, upper_bound=True,
                     warnings=['"calidad" aparece en hasta 18.711 fragmentos: …'], doc_counts=counts)  # fmt: skip
    text = "\n".join(search_lines(result, limit=1, approximate=True, synonyms=True))
    assert "Coincidencias por palabras: hasta 18711 fragmento(s)" in text
    assert "Orden: sin ordenar por relevancia (alternando documentos)." in text
    assert "Por documento (usa --doc para buscar solo en uno):" in text
    assert "  DOC-100 · Un libro (libro.pdf): hasta 18.000" in text
    assert "  DOC-1000 · otro.pdf: hasta 711" in text
    assert "coincidencia exacta · sin ordenar por relevancia" in text
    assert "relevancia 0" not in text
    ranked = "\n".join(search_lines(_result([_hit("a")]), limit=20, approximate=True, synonyms=True))
    assert "Orden: por relevancia." in ranked


def test_a_cut_approximate_search_is_said():
    result = _result([], approximate_status="cut", warnings=["La búsqueda aproximada … se cortó …"])
    text = "\n".join(search_lines(result, limit=20, approximate=True, synonyms=True))
    assert "búsqueda aproximada cortada por tiempo" in text
    assert "Aviso: La búsqueda aproximada … se cortó …" in text


def test_warnings_notes_and_disabled_synonyms_are_shown():
    result = _result([], warnings=["Faltan las comillas de cierre."], notes=["«calidad»: también se buscó «eficiencia interna»."])
    text = "\n".join(search_lines(result, limit=20, approximate=True, synonyms=True))
    assert "Aviso: Faltan las comillas de cierre." in text
    assert "Sinónimos: «calidad»: también se buscó «eficiencia interna»." in text
    assert "Sin resultados." in text
    off = "\n".join(search_lines(_result([]), limit=20, approximate=True, synonyms=False))
    assert "Sinónimos: desactivados." in off


# --- verificar ---------------------------------------------------------------------------------


def _match(similarity, pages=(SURE,)):
    return QuoteMatch("DOC-100", "libro.pdf", None, "el pasaje\nreal", similarity, pages)


def test_verification_with_matches():
    v = Verification("una cita", 100.0, MATCH, (_match(100.0),), None, 1)
    text = "\n".join(verification_lines(v))
    assert "Veredicto: coincide · parecido 100,0 %" in text
    assert "DOC-100 · p. 44 · parecido 100,0 % · coincide" in text
    assert "Pasaje: «el pasaje real»" in text
    assert "sin sinónimos" in text
    assert "hay que mirarlas" not in text


def test_partial_match_asks_to_check_the_page():
    v = Verification("una cita", 88.2, PARTIAL, (_match(88.2, (INFERRED,)),), None, 3)
    text = "\n".join(verification_lines(v))
    assert "coincide en parte: revisar · parecido 88,2 %" in text
    assert "p. 45 (inferida; se leyó «4 5»)" in text
    assert "se verificó en 3 trozos" in text
    assert "parecido 88,2 % · coincide en parte: revisar" in text
    assert "hay que mirarlas" in text


def test_each_match_carries_its_own_verdict():
    """Con el veredicto general «coincide», una aparición del 93 % sigue marcada «revisar» (R2)."""
    v = Verification("una cita", 100.0, MATCH, (_match(100.0), _match(93.0)), None, 1)
    text = "\n".join(verification_lines(v))
    assert "parecido 100,0 % · coincide\n" in text + "\n"
    assert "parecido 93,0 % · coincide en parte: revisar" in text
    assert "hay que mirarlas" in text


def test_not_found_shows_the_closest_only_as_a_hint():
    v = Verification("una cita", 53.3, NOT_FOUND, (), _match(53.3), 1)
    text = "\n".join(verification_lines(v))
    assert "no encontrada: no verificada · parecido 53,3 %" in text
    assert "Ninguna aparición llega al 75 %." in text
    assert "solo una pista: la cita queda no verificada" in text
    assert "parecido 53,3 % · no encontrada: no verificada" in text
    assert "hay que mirarlas" not in text


def test_not_found_without_any_candidate():
    v = Verification("una cita", 0.0, NOT_FOUND, (), None, 1)
    text = "\n".join(verification_lines(v))
    assert "Ninguna aparición llega al 75 %." in text
    assert "pista" not in text


# --- OCR por verificar (migración 0017) -------------------------------------------------------

OCR_REVIEW = PageRef(43, "46", "high", ocr_review=True)


def test_search_hit_on_a_page_with_ocr_to_review_says_so():
    hit = _hit("texto", pages=(SURE, OCR_REVIEW))
    text = "\n".join(search_lines(_result([hit]), limit=20, approximate=True, synonyms=True))
    # La página sigue siendo segura: la marca es del texto, no del número.
    assert "pp. 44–46" not in text and "p. 46" in text
    assert "OCR por verificar (PDF 43): puede faltar texto; revisa la imagen de la página." in text


def test_search_hit_without_ocr_review_has_no_mark():
    text = "\n".join(search_lines(_result([_hit("texto")]), limit=20, approximate=True, synonyms=True))
    assert "OCR por verificar" not in text


def test_match_on_a_page_with_ocr_to_review_says_so():
    v = Verification("una cita", 100.0, MATCH, (_match(100.0, (OCR_REVIEW,)),), None, 1)
    text = "\n".join(verification_lines(v))
    assert "OCR por verificar (PDF 43)" in text


def test_not_found_with_ocr_to_review_warns_that_the_scan_may_hide_the_quote():
    v = Verification("una cita", 53.3, NOT_FOUND, (), _match(53.3, (OCR_REVIEW,)), 1)
    text = "\n".join(verification_lines(v))
    assert "OCR por verificar (PDF 43)" in text
    assert "puede deberse al escaneo" in text


def test_not_found_without_ocr_review_has_no_scan_warning():
    v = Verification("una cita", 53.3, NOT_FOUND, (), _match(53.3), 1)
    assert "escaneo" not in "\n".join(verification_lines(v))
