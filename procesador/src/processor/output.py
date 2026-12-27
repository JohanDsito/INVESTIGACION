"""JSON de salida del procesador: construcción, validación a mano y escritura atómica.

El esquema está documentado en docs/esquema_json.md. Si cambia, subir SCHEMA_VERSION.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from processor.chunking import Chunk
from processor.cleaning import CleanPage
from processor.extract import Line, PageText
from processor.ocr_check import OcrCheck
from processor.printed_page import ManualRule, PrintedPage

SCHEMA_VERSION = "1.3"  # 1.1: extraction_error, text_source "none", text_layer "unreadable"; 1.2: OCR por verificar; 1.3: OCR forzado

TEXT_LAYER_STATUS = {"text", "no_text", "low_quality", "unreadable"}
TEXT_SOURCES = {"pdf_text_layer", "ocr", "none"}
CONFIDENCES = {"high", "inferred", "manual", "none"}
STYLES = {"arabic", "roman", None}
REMOVAL_REASONS = {"page_number_line", "bare_number", "running_header"}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


# ---------------------------------------------------------------- construcción


def line_to_dict(line: Line) -> dict:
    return {"text": line.text, "top": line.top, "bottom": line.bottom, "left": line.left, "right": line.right}


def line_from_dict(d: dict) -> Line:
    return Line(d["text"], d["top"], d["bottom"], d["left"], d["right"])


def page_text_from_record(record: dict) -> PageText:
    lines = tuple(line_from_dict(d) for d in record["lines"])
    text = "\n".join(line.text for line in lines)
    return PageText(
        pdf_page=record["pdf_page"], text=text, lines=lines, char_count=record["char_count"],
        width=record["width"], height=record["height"],
    )  # fmt: skip


def check_to_dict(check: OcrCheck) -> dict:
    return {"status": check.status.value, "visible_chars": check.visible_chars, "word_ratio": check.word_ratio}


def printed_to_dict(p: PrintedPage) -> dict:
    return {
        "page": p.printed_page,
        "value": p.printed_value,
        "style": p.style,
        "confidence": p.confidence.value,
        "needs_review": p.needs_review,
        "raw": p.raw,
        "source_line": p.source_line,
    }


def clean_to_dict(c: CleanPage) -> dict:
    return {
        "text": c.text,
        "removed": [{"line": i, "reason": reason} for i, reason in c.removed],
        "ends_with_hyphen": c.ends_with_hyphen,
    }


def chunk_to_dict(c: Chunk) -> dict:
    return {
        "chunk_id": c.chunk_id,
        "index": c.index,
        "text": c.text,
        "overlap_prev": c.overlap_prev,
        "pdf_page_start": c.pdf_page_start,
        "pdf_page_end": c.pdf_page_end,
        "printed_page_start": c.printed_page_start,
        "printed_page_end": c.printed_page_end,
        "printed_confidence_start": c.printed_confidence_start.value,
        "printed_confidence_end": c.printed_confidence_end.value,
        "page_spans": [
            {"pdf_page": s.pdf_page, "char_start": s.char_start, "char_end": s.char_end,
             "line_start": s.line_start, "line_end": s.line_end}
            for s in c.page_spans
        ],
    }  # fmt: skip


def rule_to_dict(r: ManualRule) -> dict:
    return {"pdf_from": r.pdf_from, "pdf_to": r.pdf_to, "first_printed": r.first_printed, "note": r.note}


def printed_summary(printed: list[PrintedPage]) -> dict:
    counts = Counter(p.confidence.value for p in printed)
    return {
        "high": counts["high"],
        "inferred": counts["inferred"],
        "manual": counts["manual"],
        "none": counts["none"],
        "needs_review": sum(p.needs_review for p in printed),
    }


# ---------------------------------------------------------------- escritura


def write_json_atomic(path: Path, data: Any) -> None:
    """Escribe a un temporal y lo renombra: un corte nunca deja un archivo a medias."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------- validación


class _Checker:
    def __init__(self):
        self.errors: list[str] = []

    def err(self, path: str, message: str) -> None:
        self.errors.append(f"{path}: {message}")

    def obj(self, value: Any, path: str, keys: dict[str, Any]) -> bool:
        """keys: nombre → tipo (o tupla de tipos). Informa faltantes y tipos incorrectos."""
        if not isinstance(value, dict):
            self.err(path, "debe ser un objeto")
            return False
        ok = True
        for key, types in keys.items():
            if key not in value:
                self.err(f"{path}.{key}", "falta")
                ok = False
            elif not _is_type(value[key], types):
                self.err(f"{path}.{key}", f"tipo incorrecto ({type(value[key]).__name__})")
                ok = False
        return ok

    def one_of(self, value: Any, allowed: set, path: str) -> None:
        if value not in allowed:
            self.err(path, f"valor no permitido: {value!r}")

    def unit(self, value: Any, path: str) -> None:
        if isinstance(value, (int, float)) and not 0.0 <= value <= 1.0:
            self.err(path, f"fuera de [0, 1]: {value}")


def _is_type(value: Any, types: Any) -> bool:
    types = types if isinstance(types, tuple) else (types,)
    if isinstance(value, bool) and bool not in types:
        return False  # en Python bool es int: no aceptarlo donde se espera un número
    if float in types and isinstance(value, int) and not isinstance(value, bool):
        return True
    return isinstance(value, types)


NUM = (int, float)
OPT_STR = (str, type(None))
OPT_INT = (int, type(None))


def validate_document(data: Any) -> list[str]:
    """Lista de errores (vacía si el documento es válido)."""
    c = _Checker()
    if not c.obj(
        data, "$",
        {"schema_version": str, "processor_version": str, "document": dict, "config": dict,
         "manual_rules": list, "pages": list, "chunks": list},
    ):  # fmt: skip
        return c.errors
    if data["schema_version"] != SCHEMA_VERSION:
        c.err("$.schema_version", f"se esperaba {SCHEMA_VERSION}")

    doc = data["document"]
    if c.obj(doc, "$.document", {"doc_id": OPT_STR, "source_file": str, "sha256": str, "page_count": int,
                                 "printed_page_summary": dict}):  # fmt: skip
        if not _SHA256.match(doc["sha256"]):
            c.err("$.document.sha256", "debe ser un hash SHA-256 en hexadecimal")
        if doc["page_count"] != len(data["pages"]):
            c.err("$.document.page_count", f"no coincide con el número de páginas ({len(data['pages'])})")

    forced_pages: set[int] = set()
    if c.obj(data["config"], "$.config", {"ocr_lang": str, "ocr_dpi": int, "min_chars": int, "min_word_ratio": NUM,
                                          "chunk_target_chars": int, "chunk_overlap_chars": int,
                                          "force_ocr": list}):  # fmt: skip
        previous_end = 0
        for j, rng in enumerate(data["config"]["force_ocr"]):
            ok = isinstance(rng, list) and len(rng) == 2 and all(_is_type(v, int) for v in rng)
            # Unidos y en orden, como los deja el procesador: cada rango empieza después del anterior + 1.
            if not (ok and (previous_end + 2 if previous_end else 1) <= rng[0] <= rng[1] <= len(data["pages"])):
                c.err(f"$.config.force_ocr[{j}]",
                      "debe ser [desde, hasta] dentro del PDF, en orden y sin solaparse con el anterior")  # fmt: skip
                continue
            previous_end = rng[1]
            forced_pages.update(range(rng[0], rng[1] + 1))
    for i, rule in enumerate(data["manual_rules"]):
        c.obj(rule, f"$.manual_rules[{i}]", {"pdf_from": int, "pdf_to": int, "first_printed": OPT_STR, "note": str})

    clean_lengths: dict[int, int] = {}
    confidences: list[str] = []
    review = 0
    for i, page in enumerate(data["pages"]):
        path = f"$.pages[{i}]"
        if not c.obj(page, path, {"pdf_page": int, "width": NUM, "height": NUM, "text_layer": dict,
                                  "text_source": str, "extraction_error": OPT_STR, "lines": list,
                                  "ocr": (dict, type(None)), "printed": dict, "clean": dict}):  # fmt: skip
            continue
        if page["pdf_page"] != i + 1:
            c.err(f"{path}.pdf_page", f"se esperaba {i + 1} (páginas consecutivas desde 1)")
        if c.obj(page["text_layer"], f"{path}.text_layer",
                 {"status": str, "visible_chars": int, "word_ratio": (int, float, type(None))}):  # fmt: skip
            c.one_of(page["text_layer"]["status"], TEXT_LAYER_STATUS, f"{path}.text_layer.status")
        c.one_of(page["text_source"], TEXT_SOURCES, f"{path}.text_source")
        if page["text_source"] == "ocr" and page["ocr"] is None:
            c.err(f"{path}.ocr", "text_source es 'ocr' pero falta el bloque ocr")
        if page["text_source"] != "ocr" and page["ocr"] is not None:
            c.err(f"{path}.ocr", "hay bloque ocr pero text_source no es 'ocr'")
        unreadable = page["text_layer"].get("status") == "unreadable" if isinstance(page["text_layer"], dict) else False
        if unreadable != (page["extraction_error"] is not None):
            c.err(f"{path}.extraction_error", "debe tener el motivo si y solo si la capa de texto es 'unreadable'")
        if page["text_source"] == "none":
            if not unreadable:
                c.err(f"{path}.text_source", "'none' solo para una página con la capa de texto 'unreadable'")
            if page["lines"]:
                c.err(f"{path}.lines", "una página fallida ('none') no tiene líneas")
        for j, line in enumerate(page["lines"]):
            lp = f"{path}.lines[{j}]"
            if c.obj(line, lp, {"text": str, "top": NUM, "bottom": NUM, "left": NUM, "right": NUM}):
                for key in ("top", "bottom", "left", "right"):
                    c.unit(line[key], f"{lp}.{key}")
        if page["ocr"] is not None:
            ocr = page["ocr"]
            if c.obj(ocr, f"{path}.ocr", {"lang": str, "dpi": int, "image_width": int, "image_height": int,
                                          "words": list, "mean_conf": (int, float, type(None)),
                                          "unread_lines": list, "needs_review": bool, "forced": bool,
                                          "layer_similarity": (int, float, type(None)),
                                          "layer_chars": (int, type(None))}):  # fmt: skip
                for j, w in enumerate(ocr["words"]):
                    c.obj(w, f"{path}.ocr.words[{j}]",
                          {"text": str, "conf": NUM, "left": int, "top": int, "width": int, "height": int,
                           "block": int, "paragraph": int, "line": int})  # fmt: skip
                for j, band in enumerate(ocr["unread_lines"]):
                    if not (isinstance(band, list) and len(band) == 2 and all(_is_type(v, NUM) for v in band)
                            and 0 <= band[0] <= band[1] <= 1):  # fmt: skip
                        c.err(f"{path}.ocr.unread_lines[{j}]", "debe ser [arriba, abajo] entre 0 y 1")
                if ocr["needs_review"] != bool(ocr["unread_lines"]):
                    c.err(f"{path}.ocr.needs_review", "debe ser verdadero si y solo si hay líneas sin leer")
                similarity, chars = ocr["layer_similarity"], ocr["layer_chars"]
                if not ocr["forced"] and (similarity is not None or chars is not None):
                    c.err(f"{path}.ocr.layer_similarity", "solo una página con OCR forzado tiene parecido y largo de la capa")
                if (similarity is None) != (chars is None):
                    c.err(f"{path}.ocr.layer_similarity", "layer_similarity y layer_chars van juntos (o ambos nulos)")
                if similarity is not None and not 0 <= similarity <= 100:
                    c.err(f"{path}.ocr.layer_similarity", "debe estar entre 0 y 100")
                if chars is not None and chars < 0:
                    c.err(f"{path}.ocr.layer_chars", "no puede ser negativo")
                if ocr["forced"] and page["pdf_page"] not in forced_pages:
                    c.err(f"{path}.ocr.forced", "página forzada que no está en config.force_ocr")
        if page["pdf_page"] in forced_pages and page["text_source"] != "none" and not (
            isinstance(page["ocr"], dict) and page["ocr"].get("forced") is True
        ):
            c.err(f"{path}.text_source", "la página está en config.force_ocr pero su texto no sale del OCR forzado")
        pr = page["printed"]
        if c.obj(pr, f"{path}.printed", {"page": OPT_STR, "value": OPT_INT, "style": OPT_STR, "confidence": str,
                                         "needs_review": bool, "raw": OPT_STR, "source_line": OPT_INT}):  # fmt: skip
            c.one_of(pr["confidence"], CONFIDENCES, f"{path}.printed.confidence")
            c.one_of(pr["style"], STYLES, f"{path}.printed.style")
            if (pr["page"] is None) != (pr["value"] is None):
                c.err(f"{path}.printed", "page y value deben ser ambos nulos o ambos con valor")
            if pr["source_line"] is not None and not 0 <= pr["source_line"] < len(page["lines"]):
                c.err(f"{path}.printed.source_line", "fuera de rango")
            confidences.append(pr["confidence"])
            review += bool(pr["needs_review"])
        cl = page["clean"]
        if c.obj(cl, f"{path}.clean", {"text": str, "removed": list, "ends_with_hyphen": bool}):
            clean_lengths[page["pdf_page"]] = len(cl["text"])
            for j, rem in enumerate(cl["removed"]):
                if c.obj(rem, f"{path}.clean.removed[{j}]", {"line": int, "reason": str}):
                    c.one_of(rem["reason"], REMOVAL_REASONS, f"{path}.clean.removed[{j}].reason")

    summary = doc.get("printed_page_summary") if isinstance(doc, dict) else None
    if isinstance(summary, dict) and len(confidences) == len(data["pages"]):
        counts = Counter(confidences)
        expected = {k: counts[k] for k in ("high", "inferred", "manual", "none")} | {"needs_review": review}
        if summary != expected:
            c.err("$.document.printed_page_summary", f"no coincide con las páginas: {expected}")

    page_count = len(data["pages"])
    seen_ids: set[str] = set()
    for i, ch in enumerate(data["chunks"]):
        path = f"$.chunks[{i}]"
        if not c.obj(ch, path, {"chunk_id": str, "index": int, "text": str, "overlap_prev": int,
                                "pdf_page_start": int, "pdf_page_end": int,
                                "printed_page_start": OPT_STR, "printed_page_end": OPT_STR,
                                "printed_confidence_start": str, "printed_confidence_end": str,
                                "page_spans": list}):  # fmt: skip
            continue
        if ch["chunk_id"] in seen_ids:
            c.err(f"{path}.chunk_id", f"repetido: {ch['chunk_id']}")
        seen_ids.add(ch["chunk_id"])
        if ch["index"] != i + 1:
            c.err(f"{path}.index", f"se esperaba {i + 1}")
        if not 1 <= ch["pdf_page_start"] <= page_count:
            c.err(f"{path}.pdf_page_start", "fuera de rango")
        if not ch["pdf_page_start"] <= ch["pdf_page_end"] <= page_count:
            c.err(f"{path}.pdf_page_end", "fuera de rango o anterior a pdf_page_start")
        c.one_of(ch["printed_confidence_start"], CONFIDENCES, f"{path}.printed_confidence_start")
        c.one_of(ch["printed_confidence_end"], CONFIDENCES, f"{path}.printed_confidence_end")
        for j, span in enumerate(ch["page_spans"]):
            sp = f"{path}.page_spans[{j}]"
            if not c.obj(span, sp, {"pdf_page": int, "char_start": int, "char_end": int,
                                    "line_start": int, "line_end": int}):  # fmt: skip
                continue
            length = clean_lengths.get(span["pdf_page"])
            if length is None:
                c.err(f"{sp}.pdf_page", "página inexistente")
            elif not 0 <= span["char_start"] <= span["char_end"] <= length:
                c.err(f"{sp}.char_end", f"fuera del texto limpio de la página ({length} caracteres)")
    return c.errors
