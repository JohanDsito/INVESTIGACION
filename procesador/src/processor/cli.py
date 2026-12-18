"""Programa de línea de comandos.

    python -m processor procesar ARCHIVO.pdf --salida CARPETA [opciones]

Códigos de salida: 0 = bien, 1 = error, 130 = interrumpido (Ctrl+C; se puede reanudar).
"""

from __future__ import annotations

import argparse
import sys

from processor.chunking import ChunkConfig
from processor.ocr import DEFAULT_DPI, DEFAULT_LANG, OcrUnavailableError
from processor.pipeline import InvalidPdfError, ProcessConfig, ProgressEvent, process_pdf


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m processor", description="Procesador local de documentos.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("procesar", help="Procesa un PDF y genera su JSON.")
    p.add_argument("archivo", help="Ruta del PDF.")
    p.add_argument("--salida", required=True, help="Carpeta donde se guarda el JSON (y la carpeta .trabajo).")
    p.add_argument("--doc-id", default=None, help="DOC_ID de la matriz (ej.: DOC-001). Opcional.")
    p.add_argument("--ajuste", default=None, help="Archivo JSON con el ajuste manual de páginas. Opcional.")
    p.add_argument("--idiomas", default=DEFAULT_LANG, help=f"Idiomas del OCR (por defecto {DEFAULT_LANG}).")
    p.add_argument("--dpi", type=int, default=DEFAULT_DPI, help=f"Resolución del OCR (por defecto {DEFAULT_DPI}).")
    p.add_argument("--tamano", type=int, default=1000, help="Tamaño objetivo del fragmento en caracteres.")
    p.add_argument("--solapamiento", type=int, default=200, help="Solapamiento entre fragmentos en caracteres.")
    return parser


def _print_progress(event: ProgressEvent) -> None:
    note = " (ya procesada)" if event.reused else (" (OCR)" if event.ocr else "")
    if sys.stdout.isatty():  # consola: una sola línea que se actualiza
        print(f"\rPágina {event.done}/{event.total}{note}".ljust(40), end="", flush=True)
        if event.done == event.total:
            print()
        return
    step = max(1, event.total // 10)  # salida redirigida: un aviso cada 10 % y al final
    if event.done % step == 0 or event.done == event.total:
        print(f"Página {event.done}/{event.total}{note}", flush=True)


def _fail(message: str) -> int:
    print(f"\nError: {message}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parser().parse_args(argv)

    if args.tamano <= 0:
        return _fail("El tamaño del fragmento debe ser positivo.")
    if not 0 <= args.solapamiento < args.tamano:
        return _fail("El solapamiento debe ser mayor o igual que 0 y menor que el tamaño del fragmento.")
    config = ProcessConfig(
        ocr_lang=args.idiomas,
        ocr_dpi=args.dpi,
        chunk=ChunkConfig(target_chars=args.tamano, overlap_chars=args.solapamiento),
    )

    try:
        result = process_pdf(
            args.archivo, args.salida, config=config, doc_id=args.doc_id,
            manual_rules_path=args.ajuste, on_progress=_print_progress,
        )  # fmt: skip
    except FileNotFoundError as exc:
        return _fail(f"No se encontró el archivo: {exc.filename or exc}")
    except InvalidPdfError as exc:
        return _fail(f"No se pudo abrir el PDF ({exc}).")
    except OcrUnavailableError as exc:
        return _fail(str(exc))
    except ValueError as exc:  # p. ej. archivo de ajuste manual inválido
        return _fail(str(exc))
    except KeyboardInterrupt:
        print(
            "\nProceso interrumpido. Las páginas terminadas quedaron guardadas: "
            "vuelva a ejecutar el mismo comando para continuar.",
            file=sys.stderr,
        )
        return 130

    s = result.printed_summary
    print(
        f"Listo: {result.page_count} páginas ({result.pages_ocr} con OCR; "
        f"{result.pages_reused} reutilizadas de un proceso anterior)."
    )
    print(
        f"Página impresa: {s['high']} alta, {s['inferred']} inferida, {s['manual']} manual, "
        f"{s['none']} sin número ({s['needs_review']} por verificar)."
    )
    print(f"Fragmentos: {result.chunk_count}")
    print(f"Archivo: {result.output_path}")
    return 0
