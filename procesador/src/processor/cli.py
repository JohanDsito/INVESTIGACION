"""Programa de línea de comandos.

    python -m processor procesar ARCHIVO.pdf --salida CARPETA [opciones]
    python -m processor subir SALIDA.json --pdf ARCHIVO.pdf [--reemplazar] [--doc-id DOC-NNN] [--api URL]
    python -m processor enviar ARCHIVO.pdf [--titulo …] [--autores …] [--anio …] [--institucion …] [--api URL]

Códigos de salida: 0 = bien, 1 = error, 130 = interrumpido (Ctrl+C; se puede reanudar).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from processor.chunking import ChunkConfig
from processor.ocr import DEFAULT_DPI, DEFAULT_LANG, OcrUnavailableError
from processor.page_ranges import PageRangeError, parse_page_ranges
from processor.pipeline import InvalidPdfError, ProcessConfig, ProgressEvent, process_pdf
from processor.send import SendCancelled, SendError, SendEvent, send
from processor.upload import TOKEN_ENV, UploadError, settings, upload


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
    p.add_argument(
        "--forzar-ocr", default=None, metavar="PÁGINAS",
        help="Páginas del PDF (no impresas) cuyo texto se rehace con OCR aunque tengan capa de texto, "
             "p. ej. 95-119,290. Guarda el parecido con la capa original. Necesita Tesseract.",
    )  # fmt: skip
    s = sub.add_parser(
        "subir",
        help="Sube un documento procesado (PDF y JSON) a la biblioteca.",
        description=(
            "Sube el PDF y su JSON a la biblioteca: los archivos van directo al almacenamiento y "
            "las páginas y fragmentos a la base de datos, por la API. Repetirlo no duplica nada. "
            f"El token se lee de {TOKEN_ENV} (entorno o .env de esta carpeta) o se pide sin mostrarlo."
        ),
    )
    s.add_argument("json", help="JSON generado por «procesar».")
    s.add_argument("--pdf", required=True, help="El PDF que se procesó.")
    s.add_argument("--reemplazar", action="store_true", help="Vuelve a cargar un documento ya subido (p. ej., tras reprocesarlo).")
    s.add_argument("--doc-id", default=None, help="DOC_ID de la matriz (ej.: DOC-001). Opcional.")
    s.add_argument("--api", default=None, help="Dirección de la API (https://…). Por defecto, PROCESSOR_API_URL.")
    e = sub.add_parser(
        "enviar",
        help="Procesa un PDF y lo sube a la biblioteca en un solo paso (programa del PC del cliente).",
        description=(
            "Comprueba primero si el PDF ya está en la biblioteca; si no, lo procesa en la carpeta de "
            "datos del programa, lo sube con su ficha y borra esa carpeta al terminar. Si falla o se "
            "interrumpe, volver a ejecutarlo sigue donde quedó. "
            f"El token se lee de {TOKEN_ENV} (entorno o .env de esta carpeta) o se pide sin mostrarlo."
        ),
    )
    e.add_argument("archivo", help="Ruta del PDF.")
    e.add_argument("--titulo", default=None, help="Título del documento (ficha).")
    e.add_argument("--autores", default=None, help="Autor(es) o institución autora (ficha).")
    e.add_argument("--anio", default=None, help="Año o período (ficha).")
    e.add_argument("--institucion", default=None, help="Organismo, institución o revista (ficha).")
    e.add_argument("--doc-id", default=None, help="DOC_ID de la matriz (ej.: DOC-001). Opcional.")
    e.add_argument("--idiomas", default=DEFAULT_LANG, help=f"Idiomas del OCR (por defecto {DEFAULT_LANG}).")
    e.add_argument("--api", default=None, help="Dirección de la API (https://…). Por defecto, PROCESSOR_API_URL.")
    return parser


def _token(args_api: str | None) -> tuple[str, str] | int:
    """Dirección de la API y token (del entorno, del .env o pedido sin mostrarlo); o un código de error."""
    try:
        api_url, token = settings(os.environ, Path.cwd() / ".env", args_api)
    except UploadError as exc:
        return _fail(str(exc))
    if token is None:
        if not sys.stdin.isatty():
            return _fail(f"Falta el token del procesador: defínelo en {TOKEN_ENV}.")
        token = getpass.getpass("Token del procesador (no se muestra): ").strip()
        if not token:
            return _fail("No se escribió el token.")
    return api_url, token


def _cmd_enviar(args: argparse.Namespace) -> int:
    got = _token(args.api)
    if isinstance(got, int):
        return got
    api_url, token = got
    metadata = {"title": args.titulo, "authors": args.autores, "year_period": args.anio,
                "institution": args.institucion}  # fmt: skip
    last_line = [""]

    def show(event: SendEvent) -> None:
        if event.stage == "process":
            _print_progress(ProgressEvent(event.done, event.total, event.done, bool(event.reused), bool(event.ocr)))
        elif event.stage.startswith("upload_") and event.done is not None:
            if event.done == event.total:
                print(event.message, flush=True)
        elif event.stage != "done" and event.message != last_line[0]:
            print(event.message, flush=True)
            last_line[0] = event.message

    try:
        result = send(
            args.archivo, api_url=api_url, token=token, metadata=metadata, doc_id=args.doc_id,
            config=ProcessConfig(ocr_lang=args.idiomas), on_event=show,
        )  # fmt: skip
    except SendError as exc:
        return _fail(str(exc))
    except SendCancelled as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 130
    print(result.message)
    for warning in result.warnings:
        print(f"Aviso: {warning}")
    return 0


def _cmd_subir(args: argparse.Namespace) -> int:
    got = _token(args.api)
    if isinstance(got, int):
        return got
    api_url, token = got
    try:
        result = upload(
            args.json, args.pdf, api_url=api_url, token=token, replace=args.reemplazar,
            doc_id=args.doc_id, on_step=lambda step: print(step, flush=True),
        )  # fmt: skip
    except UploadError as exc:
        return _fail(str(exc))
    except KeyboardInterrupt:
        print("\nSubida interrumpida. Vuelve a ejecutar el mismo comando: no se duplica nada.", file=sys.stderr)
        return 130
    if result.status == "already_loaded":
        print(result.message or f"Este PDF ya está cargado como {result.doc_id}.")
        return 0
    action = "Reemplazado" if result.status == "replaced" else "Subido"
    print(f"{action}: {result.doc_id} · {result.pages} páginas · {result.chunks} fragmentos.")
    for warning in result.warnings:
        print(f"Aviso: {warning}")
    return 0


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
    if args.command == "subir":
        return _cmd_subir(args)
    if args.command == "enviar":
        return _cmd_enviar(args)

    if args.tamano <= 0:
        return _fail("El tamaño del fragmento debe ser positivo.")
    if not 0 <= args.solapamiento < args.tamano:
        return _fail("El solapamiento debe ser mayor o igual que 0 y menor que el tamaño del fragmento.")
    try:
        force = parse_page_ranges(args.forzar_ocr) if args.forzar_ocr is not None else ()
    except PageRangeError as exc:
        return _fail(f"--forzar-ocr: {exc}")
    config = ProcessConfig(
        ocr_lang=args.idiomas,
        ocr_dpi=args.dpi,
        chunk=ChunkConfig(target_chars=args.tamano, overlap_chars=args.solapamiento),
        force_ocr=force,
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
    except PageRangeError as exc:
        return _fail(f"--forzar-ocr: {exc}")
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
    if result.recovered_pages:
        print(f"Páginas con la capa de texto ilegible, rehechas con OCR: {_page_list(result.recovered_pages)}")
    if result.failed_pages:
        print(f"Páginas fallidas, sin texto y por verificar: {_page_list(result.failed_pages)}")
        print(
            "  Su capa de texto no es fiable y no se pudo hacer OCR (¿falta Tesseract?). "
            "Vuelva a ejecutar el mismo comando cuando esté instalado: solo se rehacen esas páginas."
        )
    if result.ocr_review_pages:
        print(f"Páginas con OCR por verificar (líneas con tinta que el OCR no leyó): {_page_list(result.ocr_review_pages)}")
        print("  Puede faltar texto en esas páginas: revise la imagen antes de dar una cita por no encontrada.")
    if result.forced_pages:
        print(f"Páginas con OCR forzado: {_compact(result.forced_pages)} ({_similarity_text(result.forced_similarity)}).")
    if result.long_null_runs:
        runs = ", ".join(f"PDF {a}–{b} ({b - a + 1} páginas)" for a, b in result.long_null_runs)
        print(f"Páginas sin número impreso seguidas: {runs}.")
        print(
            "  Si esas páginas tienen número impreso (p. ej., varios tomos en un PDF, con la numeración "
            "que vuelve a empezar), revise si hace falta un ajuste manual (--ajuste)."
        )
    print(f"Archivo: {result.output_path}")
    return 0


def _page_list(pages: tuple[int, ...]) -> str:
    return ", ".join(str(n) for n in pages)


def _compact(pages: tuple[int, ...]) -> str:
    """«95–119, 290»: las páginas seguidas, como rango."""
    parts: list[str] = []
    start = prev = None
    for n in pages:
        if start is not None and n == prev + 1:
            prev = n
            continue
        if start is not None:
            parts.append(str(start) if start == prev else f"{start}–{prev}")
        start = prev = n
    if start is not None:
        parts.append(str(start) if start == prev else f"{start}–{prev}")
    return ", ".join(parts)


def _percent(value: float) -> str:
    return f"{value:.1f}".replace(".", ",") + " %"


def _similarity_text(pairs: tuple[tuple[int, float | None], ...]) -> str:
    values = sorted((v, n) for n, v in pairs if v is not None)
    if not values:
        return "sin capa original legible con la que comparar"
    if len(values) == 1:
        return f"parecido con la capa original: {_percent(values[0][0])}"
    middle = values[len(values) // 2][0] if len(values) % 2 else (values[len(values) // 2 - 1][0] + values[len(values) // 2][0]) / 2
    low, page = values[0]
    return f"parecido con la capa original: mediana {_percent(middle)}, mínimo {_percent(low)} en PDF {page}"

