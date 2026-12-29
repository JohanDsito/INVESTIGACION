"""Proceso completo de un PDF → un JSON por documento.

Etapa por página (la cara: OCR), con caché para poder reanudar:
    extracción → ¿necesita OCR? → OCR si hace falta
    Si la capa de texto de una página no pasa la comprobación de seguridad (PageExtractionError),
    esa página se rehace con OCR; si el OCR no está disponible, queda fallida (sin texto, por
    verificar) y no se guarda en la caché, para reintentarla la próxima vez. El resto sigue igual.
    Cada página terminada se guarda en <salida>/.trabajo/<sha256[:16]>-<clave de configuración>/.
    Al repetir el proceso, las páginas guardadas se reutilizan. Un cambio en el archivo o en la
    configuración de la etapa por página usa otra carpeta de trabajo.
Etapas del documento completo (rápidas, se rehacen siempre):
    página impresa → limpieza → fragmentos → JSON validado.
OCR forzado (``force_ocr``, páginas del PDF): la página se lee y se comprueba igual, pero su texto sale
del OCR; se guardan el parecido con la capa original y el largo de esa capa, sin su texto. No forma
parte de la clave de la carpeta de trabajo: cambiar los rangos rehace solo las páginas que cambian.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium

from processor import __version__
from processor.chunking import ChunkConfig, chunk_pages
from processor.cleaning import clean_pages
from processor.extract import PageExtractionError, PageText, extract_page
from processor.ocr import (
    DEFAULT_DPI,
    DEFAULT_LANG,
    OcrResult,
    OcrUnavailableError,
    check_ocr_available,
    layer_similarity,
    ocr_pdf_page,
)
from processor.ocr_check import DEFAULT_MIN_CHARS, DEFAULT_MIN_WORD_RATIO, check_page
from processor.output import (
    SCHEMA_VERSION,
    check_to_dict,
    chunk_to_dict,
    clean_to_dict,
    line_to_dict,
    page_text_from_record,
    printed_summary,
    printed_to_dict,
    rule_to_dict,
    validate_document,
    write_json_atomic,
)
from processor.page_ranges import Ranges, check_ranges, merge_ranges, ranges_to_pages
from processor.printed_page import (
    EDGE_LINES,
    Confidence,
    PrintedPage,
    detect_printed_pages,
    load_manual_rules,
    long_null_runs,
    merge_forced_printed,
)

# 2: extraction_error y páginas ilegibles; 3: OCR por verificar; 4: OCR forzado; 5: líneas del borde de la capa
# en las páginas forzadas, para su página impresa (27 dic. 2026)
PAGE_CACHE_VERSION = 5
UNREADABLE_LAYER = {"status": "unreadable", "visible_chars": 0, "word_ratio": None}
WORK_DIR_NAME = ".trabajo"


class InvalidPdfError(RuntimeError):
    """El archivo no se puede abrir como PDF."""


class ProcessCancelled(Exception):
    """Se pidió parar (``should_stop``). Las páginas terminadas quedan en la carpeta de trabajo."""


@dataclass(frozen=True)
class ProcessConfig:
    ocr_lang: str = DEFAULT_LANG
    ocr_dpi: int = DEFAULT_DPI
    min_chars: int = DEFAULT_MIN_CHARS
    min_word_ratio: float = DEFAULT_MIN_WORD_RATIO
    chunk: ChunkConfig = field(default_factory=ChunkConfig)
    force_ocr: Ranges = ()  # páginas del PDF cuyo texto sale del OCR aunque tengan capa de texto

    def page_stage_key(self) -> str:
        """Huella de lo que afecta a la etapa por página (si cambia, no se reutiliza la caché)."""
        payload = json.dumps(
            {"cache": PAGE_CACHE_VERSION, "processor": __version__, "lang": self.ocr_lang, "dpi": self.ocr_dpi,
             "min_chars": self.min_chars, "min_word_ratio": self.min_word_ratio},
            sort_keys=True,
        )  # fmt: skip
        return hashlib.sha256(payload.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class ProgressEvent:
    done: int
    total: int
    pdf_page: int
    reused: bool  # la página venía de un proceso anterior
    ocr: bool  # la página pasó por OCR


@dataclass(frozen=True)
class ProcessResult:
    output_path: Path
    page_count: int
    pages_processed: int
    pages_reused: int
    pages_ocr: int
    printed_summary: dict
    chunk_count: int
    recovered_pages: tuple[int, ...] = ()  # capa de texto ilegible, rehechas con OCR
    failed_pages: tuple[int, ...] = ()  # capa de texto ilegible y sin OCR: sin texto, por verificar
    long_null_runs: tuple[tuple[int, int], ...] = ()  # tramos largos sin página impresa (aviso)
    ocr_review_pages: tuple[int, ...] = ()  # OCR con líneas de tinta sin leer: por verificar
    forced_pages: tuple[int, ...] = ()  # OCR forzado
    forced_similarity: tuple[tuple[int, float | None], ...] = ()  # parecido con la capa original (0–100)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _ocr_record(result: OcrResult, forced: bool = False, layer: PageText | None = None) -> dict:
    """Bloque ``ocr``. Forzado con capa legible: parecido y largo de la capa, nunca su texto."""
    similarity = layer_similarity(layer.text, result.page.text) if forced and layer is not None else None
    return {
        "lang": result.lang,
        "dpi": result.dpi,
        "image_width": result.image_width,
        "image_height": result.image_height,
        "words": [
            {"text": w.text, "conf": w.conf, "left": w.left, "top": w.top, "width": w.width,
             "height": w.height, "block": w.block, "paragraph": w.paragraph, "line": w.line}
            for w in result.words
        ],
        "mean_conf": result.mean_conf,
        "unread_lines": [[round(top, 4), round(bottom, 4)] for top, bottom in result.unread_lines],
        "needs_review": bool(result.unread_lines),
        "forced": forced,
        "layer_similarity": similarity,
        "layer_chars": layer.char_count if forced and layer is not None else None,
    }  # fmt: skip


def _edge_lines(text: PageText) -> list[dict]:
    """Las líneas del borde (las que mira el detector de página impresa), no el resto del texto."""
    order = sorted(range(len(text.lines)), key=lambda i: text.lines[i].top)
    keep = sorted(set(order[:EDGE_LINES]) | set(order[-EDGE_LINES:]))
    return [line_to_dict(text.lines[i]) for i in keep]


def _process_page(pdf_path: Path, page: pdfium.PdfPage, n: int, config: ProcessConfig, forced: bool = False) -> dict:
    try:
        text = extract_page(page, n)
    except PageExtractionError as exc:
        return _unreadable_page(pdf_path, page, n, config, str(exc), forced)
    check = check_page(text, min_chars=config.min_chars, min_word_ratio=config.min_word_ratio)
    record = {"cache_version": PAGE_CACHE_VERSION, "text_layer": check_to_dict(check), "extraction_error": None,
              "layer_edge_lines": None}  # fmt: skip
    if check.needs_ocr or forced:
        # Forzada: un fallo del OCR detiene el proceso, no se cae en silencio a la capa de texto.
        result = ocr_pdf_page(pdf_path, n, lang=config.ocr_lang, dpi=config.ocr_dpi)
        record["text_source"] = "ocr"
        record["ocr"] = _ocr_record(result, forced, text)
        if forced and not check.needs_ocr:
            # Solo en la caché local: la página impresa se detecta con la capa (no va al JSON). Una capa
            # que no pasa la comprobación (casi vacía, de mala calidad) no sirve: se usa el OCR, como sin forzar.
            record["layer_edge_lines"] = _edge_lines(text)
        text = result.page
    else:
        record["text_source"] = "pdf_text_layer"
        record["ocr"] = None
    record.update(
        pdf_page=n, width=text.width, height=text.height, char_count=text.char_count,
        lines=[line_to_dict(line) for line in text.lines],
    )  # fmt: skip
    return record


def _unreadable_page(
    pdf_path: Path, page: pdfium.PdfPage, n: int, config: ProcessConfig, error: str, forced: bool = False
) -> dict:
    """La capa de texto no es fiable: OCR de la página; si no se puede, página fallida sin texto."""
    record = {"cache_version": PAGE_CACHE_VERSION, "text_layer": dict(UNREADABLE_LAYER), "extraction_error": error,
              "layer_edge_lines": None}  # fmt: skip
    try:
        result = ocr_pdf_page(pdf_path, n, lang=config.ocr_lang, dpi=config.ocr_dpi)
    except (OcrUnavailableError, RuntimeError, OSError):  # sin Tesseract o con un error del OCR
        width, height = page.get_size()
        record.update(text_source="none", ocr=None, pdf_page=n, width=width, height=height, char_count=0, lines=[])
        return record
    text = result.page
    record.update(
        text_source="ocr", ocr=_ocr_record(result, forced), pdf_page=n, width=text.width, height=text.height,
        char_count=text.char_count, lines=[line_to_dict(line) for line in text.lines],
    )  # fmt: skip
    return record


_RECORD_KEYS = {
    "cache_version", "pdf_page", "width", "height", "char_count", "lines", "text_layer", "text_source", "ocr",
    "extraction_error", "layer_edge_lines",
}  # fmt: skip


def _load_cached(path: Path, n: int, forced: bool = False) -> dict | None:
    """Página guardada por un proceso anterior; None si no existe, está dañada o se forzó (o no) distinto."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or not _RECORD_KEYS <= record.keys():
        return None
    if record["cache_version"] != PAGE_CACHE_VERSION or record["pdf_page"] != n:
        return None
    if record["text_source"] == "none":  # página fallida: se reintenta (p. ej., ya hay Tesseract)
        return None
    if bool((record["ocr"] or {}).get("forced")) != forced:  # cambiaron los rangos de OCR forzado
        return None
    return record


def process_pdf(
    pdf_path: str | Path,
    out_dir: str | Path,
    config: ProcessConfig | None = None,
    doc_id: str | None = None,
    manual_rules_path: str | Path | None = None,
    on_progress: Callable[[ProgressEvent], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> ProcessResult:
    pdf_path, out_dir = Path(pdf_path), Path(out_dir)
    config = config or ProcessConfig()
    if not pdf_path.is_file():
        raise FileNotFoundError(pdf_path)
    rules = load_manual_rules(manual_rules_path) if manual_rules_path else []
    force_ranges = merge_ranges(config.force_ocr)
    forced_set = ranges_to_pages(force_ranges)
    if forced_set:
        check_ocr_available(config.ocr_lang)  # antes de empezar, no a mitad del documento
    sha = file_sha256(pdf_path)

    try:
        pdf = pdfium.PdfDocument(str(pdf_path))
    except pdfium.PdfiumError as exc:
        raise InvalidPdfError(f"{pdf_path.name}: {exc}") from exc
    try:
        check_ranges(force_ranges, len(pdf))
    except ValueError:
        pdf.close()
        raise
    work = out_dir / WORK_DIR_NAME / f"{sha[:16]}-{config.page_stage_key()}"
    work.mkdir(parents=True, exist_ok=True)

    records: list[dict] = []
    processed = reused = ocr_pages = 0
    try:
        total = len(pdf)
        for n in range(1, total + 1):
            if should_stop is not None and should_stop():  # entre páginas: nunca una a medias
                raise ProcessCancelled(f"Se canceló antes de la página {n} de {total}.")
            cache_file = work / f"pagina_{n:05d}.json"
            forced = n in forced_set
            record = _load_cached(cache_file, n, forced)
            was_cached = record is not None
            if record is None:
                page = pdf[n - 1]
                try:
                    record = _process_page(pdf_path, page, n, config, forced)
                finally:
                    page.close()
                if record["text_source"] != "none":
                    write_json_atomic(cache_file, record)
                processed += 1
            else:
                reused += 1
            records.append(record)
            is_ocr = record["text_source"] == "ocr"
            ocr_pages += is_ocr
            if on_progress:
                on_progress(ProgressEvent(n, total, n, was_cached, is_ocr))
    finally:
        pdf.close()

    pages = [page_text_from_record(r) for r in records]
    printed = detect_printed_pages(pages, manual_rules=rules)
    with_layer = {r["pdf_page"] for r in records if r["layer_edge_lines"]}
    if with_layer:  # OCR forzado: la página impresa se detecta con la capa original
        layer_pages = [
            page_text_from_record({**r, "lines": r["layer_edge_lines"]}) if r["pdf_page"] in with_layer else p
            for r, p in zip(records, pages)
        ]
        printed = merge_forced_printed(detect_printed_pages(layer_pages, manual_rules=rules), printed, with_layer)
    failed = tuple(r["pdf_page"] for r in records if r["text_source"] == "none")
    recovered = tuple(r["pdf_page"] for r in records if r["extraction_error"] and r["text_source"] == "ocr")
    for n in failed:  # sin texto no hay nada que verificar: nula y por verificar (salvo ajuste manual)
        if printed[n - 1].confidence is not Confidence.MANUAL:
            printed[n - 1] = PrintedPage(n, None, None, None, Confidence.NONE, True, None)
    clean = clean_pages(pages, printed)
    chunks = chunk_pages(clean, printed, config.chunk, doc_id=doc_id or sha[:12])

    summary = printed_summary(printed)
    data = {
        "schema_version": SCHEMA_VERSION,
        "processor_version": __version__,
        "document": {
            "doc_id": doc_id,
            "source_file": pdf_path.name,
            "sha256": sha,
            "page_count": len(pages),
            "printed_page_summary": summary,
        },
        "config": {
            "ocr_lang": config.ocr_lang,
            "ocr_dpi": config.ocr_dpi,
            "min_chars": config.min_chars,
            "min_word_ratio": config.min_word_ratio,
            "chunk_target_chars": config.chunk.target_chars,
            "chunk_overlap_chars": config.chunk.overlap_chars,
            "force_ocr": [[a, b] for a, b in force_ranges],
        },
        "manual_rules": [rule_to_dict(r) for r in rules],
        "pages": [
            {
                "pdf_page": r["pdf_page"],
                "width": r["width"],
                "height": r["height"],
                "text_layer": r["text_layer"],
                "text_source": r["text_source"],
                "extraction_error": r["extraction_error"],
                "lines": r["lines"],
                "ocr": r["ocr"],
                "printed": printed_to_dict(p),
                "clean": clean_to_dict(c),
            }
            for r, p, c in zip(records, printed, clean)
        ],
        "chunks": [chunk_to_dict(c) for c in chunks],
    }
    errors = validate_document(data)
    if errors:  # error de programación: no escribir un JSON inválido
        raise RuntimeError("El JSON generado no es válido:\n" + "\n".join(errors[:20]))
    output_path = out_dir / f"{pdf_path.stem}.json"
    write_json_atomic(output_path, data)
    return ProcessResult(
        output_path=output_path,
        page_count=len(pages),
        pages_processed=processed,
        pages_reused=reused,
        pages_ocr=ocr_pages,
        printed_summary=summary,
        chunk_count=len(chunks),
        recovered_pages=recovered,
        failed_pages=failed,
        long_null_runs=tuple(long_null_runs(printed)),
        ocr_review_pages=tuple(r["pdf_page"] for r in records if r["ocr"] and r["ocr"]["needs_review"]),
        forced_pages=tuple(r["pdf_page"] for r in records if r["ocr"] and r["ocr"]["forced"]),
        forced_similarity=tuple(
            (r["pdf_page"], r["ocr"]["layer_similarity"]) for r in records if r["ocr"] and r["ocr"]["forced"]
        ),
    )
