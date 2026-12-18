"""Tarea 6 (unitarias): párrafos y fragmentos con página inicial y final (impresa y del PDF)."""

import re

import pytest

from processor.chunking import ChunkConfig, build_document, chunk_document, chunk_pages
from processor.cleaning import CleanLine, CleanPage
from processor.printed_page import Confidence, PrintedPage

LEFT, RIGHT = 0.10, 0.90


def ln(text: str, top: float, left: float = LEFT, right: float = RIGHT, height: float = 0.015) -> CleanLine:
    return CleanLine(text=text, source_index=0, top=top, bottom=top + height, left=left, right=right)


def cpage(n: int, lines: list[CleanLine]) -> CleanPage:
    lines = [CleanLine(l.text, i, l.top, l.bottom, l.left, l.right) for i, l in enumerate(lines)]
    return CleanPage(pdf_page=n, lines=tuple(lines), removed=(), ends_with_hyphen=False)


def body(texts: list[str], start_top: float = 0.1, step: float = 0.02, indent_first: bool = False):
    out = []
    for i, t in enumerate(texts):
        left = LEFT + 0.03 if (indent_first and i == 0) else LEFT
        out.append(ln(t, start_top + i * step, left=left))
    return out


def pinfo(n: int, printed: int | None, conf: Confidence = Confidence.HIGH) -> PrintedPage:
    if printed is None:
        return PrintedPage(n, None, None, None, Confidence.NONE, True, None)
    return PrintedPage(n, str(printed), printed, "arabic", conf, False, 0)


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- párrafos


def test_indented_line_starts_paragraph():
    lines = body(["Primer párrafo línea uno", "línea dos del primero"], indent_first=True)
    lines += body(["Segundo párrafo empieza", "y sigue aquí."], start_top=0.14, indent_first=True)
    doc = build_document([cpage(1, lines)])
    assert doc.text == "Primer párrafo línea uno línea dos del primero\n\nSegundo párrafo empieza y sigue aquí."


def test_short_line_ending_in_period_ends_paragraph():
    lines = [ln("una línea completa del cuerpo que llega", 0.10), ln("al final.", 0.12, right=0.3)]
    lines += [ln("Nuevo párrafo sin sangría", 0.14), ln("que continúa.", 0.16)]
    doc = build_document([cpage(1, lines)])
    assert doc.text.count("\n\n") == 1
    assert doc.text.split("\n\n")[1].startswith("Nuevo párrafo")


def test_large_vertical_gap_starts_paragraph():
    lines = body(["uno", "dos", "tres", "cuatro"]) + body(["Nota al pie separada"], start_top=0.30)
    doc = build_document([cpage(1, lines)])
    assert doc.text == "uno dos tres cuatro\n\nNota al pie separada"


def test_split_visual_line_is_not_a_new_paragraph():
    """El oficio: una línea partida en dos a la misma altura; la segunda parte no es una sangría."""
    lines = [
        ln("texto que sigue normalmente", 0.10),
        ln('bien los que creían utilizar",9', 0.12, right=0.47),
        ln("Hayek concluye de inmediato que", 0.1195, left=0.48),
        ln("los hechos sociales se diferencian", 0.14),
    ]
    doc = build_document([cpage(1, lines)])
    assert "\n\n" not in doc.text


def test_paragraph_continues_across_pages():
    p1 = cpage(1, body(["Empieza el párrafo en la uno", "y llega al final de la página"], indent_first=True))
    p2 = cpage(2, body(["y continúa en la página dos.", "Más texto del mismo párrafo"]))
    doc = build_document([p1, p2])
    assert "\n\n" not in doc.text


def test_indented_first_line_on_next_page_breaks_paragraph():
    p1 = cpage(1, body(["Primer párrafo", "termina aquí"]))
    p2 = cpage(2, body(["Segundo párrafo", "sigue"], indent_first=True))
    assert build_document([p1, p2]).text == "Primer párrafo termina aquí\n\nSegundo párrafo sigue"


def test_empty_page_in_between_breaks_paragraph():
    p1 = cpage(1, body(["fin del capítulo"]))
    p3 = cpage(3, body(["inicio del siguiente"]))
    doc = build_document([p1, cpage(2, []), p3])
    assert doc.text == "fin del capítulo\n\ninicio del siguiente"


# ---------------------------------------------------------------- fragmentos


def long_paragraphs(n_paragraphs: int, sentences: int, page: int = 1) -> list[CleanLine]:
    lines, top = [], 0.05
    for p in range(n_paragraphs):
        for s in range(sentences):
            lines.append(ln(f"Oración {s} del párrafo {p} con palabras de relleno para medir.", top, left=LEFT + (0.03 if s == 0 else 0)))
            top += 0.02  # mayor que la altura de línea (0.015): no se superponen
    return lines


def make_doc(n_pages: int = 3, paragraphs_per_page: int = 3, sentences: int = 6):
    pages, info = [], []
    for n in range(1, n_pages + 1):
        pages.append(cpage(n, long_paragraphs(paragraphs_per_page, sentences, n)))
        info.append(pinfo(n, n + 10))
    return pages, info


def test_chunks_respect_target_and_overlap():
    pages, info = make_doc()
    config = ChunkConfig(target_chars=400, overlap_chars=120)
    chunks = chunk_pages(pages, info, config, doc_id="DOC-001")
    assert len(chunks) > 3
    for c in chunks:
        assert len(c.text) <= 400
        assert c.overlap_prev <= 120
    assert chunks[0].overlap_prev == 0
    assert any(c.overlap_prev > 0 for c in chunks[1:])


def test_overlap_starts_at_sentence_boundary():
    pages, info = make_doc()
    chunks = chunk_pages(pages, info, ChunkConfig(target_chars=400, overlap_chars=120))
    for c in chunks[1:]:
        if c.overlap_prev:
            assert c.text.startswith("Oración"), c.text[:30]


def test_no_text_is_lost():
    pages, info = make_doc()
    config = ChunkConfig(target_chars=400, overlap_chars=120)
    doc = build_document(pages)
    chunks = chunk_document(doc, info, config)
    covered = set()
    for c in chunks:
        assert doc.text[c.doc_start : c.doc_end] == c.text
        covered.update(range(c.doc_start, c.doc_end))
    missing = [i for i, ch in enumerate(doc.text) if not ch.isspace() and i not in covered]
    assert missing == []
    for prev, cur in zip(chunks, chunks[1:]):
        assert cur.doc_start > prev.doc_start  # siempre avanza
        assert cur.overlap_prev == max(0, prev.doc_end - cur.doc_start)


def test_prefers_cutting_at_paragraph_end():
    pages, info = make_doc(n_pages=1, paragraphs_per_page=4, sentences=3)  # párrafos de ~190 caracteres
    doc = build_document(pages)
    chunks = chunk_document(doc, info, ChunkConfig(target_chars=450, overlap_chars=0))
    assert len(chunks) == 2
    for c in chunks[:-1]:
        assert doc.text[c.doc_end : c.doc_end + 2] == "\n\n"  # el corte cae en un fin de párrafo


def test_paragraph_longer_than_target_is_split_at_sentences():
    pages = [cpage(1, long_paragraphs(1, 30))]
    chunks = chunk_pages(pages, [pinfo(1, 5)], ChunkConfig(target_chars=300, overlap_chars=0))
    assert len(chunks) > 1
    assert all(c.text.endswith("medir.") for c in chunks)


def test_text_without_spaces_is_hard_cut():
    pages = [cpage(1, [ln("x" * 2500, 0.1)])]
    chunks = chunk_pages(pages, [pinfo(1, 1)], ChunkConfig(target_chars=1000, overlap_chars=100))
    assert [len(c.text) for c in chunks] == [1000, 1000, 500]


def test_chunk_crossing_pages_keeps_start_and_end_pages():
    p1 = cpage(1, body(["El párrafo empieza en la primera página", "y sigue hasta el final"], indent_first=True))
    p2 = cpage(2, body(["y termina en la segunda página."]))
    chunks = chunk_pages([p1, p2], [pinfo(1, 44), pinfo(2, 45, Confidence.INFERRED)], ChunkConfig())
    assert len(chunks) == 1
    c = chunks[0]
    assert (c.pdf_page_start, c.pdf_page_end) == (1, 2)
    assert (c.printed_page_start, c.printed_page_end) == ("44", "45")
    assert (c.printed_confidence_start, c.printed_confidence_end) == (Confidence.HIGH, Confidence.INFERRED)


def test_null_printed_page_is_kept_as_null():
    chunks = chunk_pages([cpage(1, body(["texto"]))], [pinfo(1, None)], ChunkConfig())
    assert chunks[0].printed_page_start is None
    assert chunks[0].printed_confidence_start is Confidence.NONE


def test_page_spans_point_into_clean_page_text():
    pages, info = make_doc()
    chunks = chunk_pages(pages, info, ChunkConfig(target_chars=400, overlap_chars=120))
    by_page = {p.pdf_page: p for p in pages}
    for c in chunks:
        assert c.page_spans[0].pdf_page == c.pdf_page_start
        assert c.page_spans[-1].pdf_page == c.pdf_page_end
        pieces = [by_page[s.pdf_page].text[s.char_start : s.char_end] for s in c.page_spans]
        assert norm(" ".join(pieces)) == norm(c.text)
        for s in c.page_spans:
            assert 0 <= s.line_start <= s.line_end


def test_ids_are_sequential_and_deterministic():
    pages, info = make_doc()
    config = ChunkConfig(target_chars=400, overlap_chars=120)
    a = chunk_pages(pages, info, config, doc_id="DOC-007")
    b = chunk_pages(pages, info, config, doc_id="DOC-007")
    assert a == b
    assert [c.chunk_id for c in a] == [f"DOC-007-{i:05d}" for i in range(1, len(a) + 1)]
    assert [c.index for c in a] == list(range(1, len(a) + 1))


def test_empty_document():
    assert chunk_pages([cpage(1, [])], [pinfo(1, None)], ChunkConfig()) == []


@pytest.mark.parametrize("target, overlap", [(0, 0), (100, 100), (100, -1)])
def test_invalid_config(target, overlap):
    with pytest.raises(ValueError):
        ChunkConfig(target_chars=target, overlap_chars=overlap)
