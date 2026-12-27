"""Medición de la API publicada (Paso API, tarea 4; CLAUDE.md §15).

Biblioteca de medición: un libro en español de dominio público (texto plano del Proyecto
Gutenberg) convertido al JSON del procesador y copiado hasta unas 15.000 páginas, en un proyecto
de Supabase **solo para medir** (nunca la base del cliente). Uso::

    python backend/tools/medicion_render.py corpus libro.txt --salida medicion.json
    python backend/tools/medicion_render.py cargar medicion.json --copias 20
    python backend/tools/medicion_render.py medir https://<servicio>.onrender.com

- ``cargar`` y ``medir`` usan ``DATABASE_URL_MEDICION`` (variable de entorno o ``.env``), nunca
  ``DATABASE_URL``, y se niegan a seguir si las dos apuntan a la misma base.
- ``medir`` crea (o renueva) la cuenta ``medicion`` con una contraseña al azar que solo vive en
  memoria, inicia sesión por la API y mide cada operación varias veces: tiempo total visto desde
  este PC y tiempo del servidor (cabecera ``Server-Timing``), que incluye las consultas a Supabase.
- Las páginas no pasan por OCR: para medir búsqueda y verificador basta el texto.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import secrets
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "procesador" / "src"))
sys.path.insert(0, str(REPO / "backend" / "src"))

from api.auth import change_password, create_user  # noqa: E402
from api.db.config import connection_params, default_env_file, describe, parse_env_file  # noqa: E402
from api.db.load_json import load_document  # noqa: E402
from api.db.migrate import apply_migrations  # noqa: E402
from processor import __version__ as PROCESSOR_VERSION  # noqa: E402
from processor.chunking import ChunkConfig, chunk_pages  # noqa: E402
from processor.cleaning import CleanLine, CleanPage  # noqa: E402
from processor.output import SCHEMA_VERSION, chunk_to_dict, printed_summary, printed_to_dict, validate_document  # noqa: E402
from processor.printed_page import Confidence, PrintedPage  # noqa: E402

PAGE_CHARS = 3000  # parecido a los libros de prueba (~3,6 fragmentos por página)
PRINTED_OFFSET = 4  # página impresa = PDF + 4
LINE_HEIGHT = 0.016
MAX_HEIGHT = 0.88  # alto útil desde el margen superior: todo cabe en la hoja (coordenadas de 0 a 1)
MEASURE_USER = "medicion"
RUNS = 3

# --- corpus --------------------------------------------------------------------------------------


def _body(text: str) -> str:
    start = re.search(r"\*\*\* START OF TH(?:E|IS) PROJECT GUTENBERG EBOOK[^\n]*\n", text)
    end = re.search(r"\*\*\* END OF TH(?:E|IS) PROJECT GUTENBERG EBOOK", text)
    return text[start.end() if start else 0 : end.start() if end else len(text)]


def _paragraphs(text: str) -> list[list[str]]:
    paragraphs, current = [], []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = " ".join(raw.split())
        if line:
            current.append(line)
        elif current:
            paragraphs.append(current)
            current = []
    if current:
        paragraphs.append(current)
    return paragraphs


def build_corpus(text: str, title: str) -> dict:
    """JSON del procesador (esquema actual) con páginas de unos 3.000 caracteres."""
    pages_lines: list[list[tuple[str, bool]]] = [[]]  # (línea, empieza párrafo)
    size = 0
    height = 0.0  # alto ocupado en la hoja, con los espacios entre párrafos
    for paragraph in _paragraphs(_body(text)):
        for i, line in enumerate(paragraph):
            step = LINE_HEIGHT * (1.5 if i == 0 else 1.0)
            if size >= PAGE_CHARS or height + step > MAX_HEIGHT:
                pages_lines.append([])
                size, height = 0, 0.0
            pages_lines[-1].append((line, i == 0))
            size += len(line) + 1
            height += step
    pages_lines = [p for p in pages_lines if p]

    clean_pages, printed, records = [], [], []
    for n, lines in enumerate(pages_lines, start=1):
        number = str(n + PRINTED_OFFSET)
        raw_lines = [{"text": number, "top": 0.04, "bottom": 0.055, "left": 0.48, "right": 0.52}]
        clean_lines = []
        top = 0.08
        for text_line, starts in lines:
            if starts and clean_lines:
                top += LINE_HEIGHT * 0.5  # espacio entre párrafos
            left = 0.14 if starts else 0.1
            right = min(0.9, left + len(text_line) * 0.0115)
            raw_lines.append({"text": text_line, "top": round(top, 4), "bottom": round(top + 0.014, 4),
                              "left": left, "right": round(right, 4)})  # fmt: skip
            clean_lines.append(CleanLine(text_line, len(raw_lines) - 1, top, top + 0.014, left, right))
            top += LINE_HEIGHT
        clean = CleanPage(n, tuple(clean_lines), ((0, "page_number_line"),), False)
        mark = PrintedPage(n, number, int(number), "arabic", Confidence.HIGH, False, 0, number)
        clean_pages.append(clean)
        printed.append(mark)
        records.append({
            "pdf_page": n, "width": 420.0, "height": 595.0,
            "text_layer": {"status": "text", "visible_chars": sum(len(t) for t, _ in lines), "word_ratio": 0.95},
            "text_source": "pdf_text_layer", "extraction_error": None, "lines": raw_lines, "ocr": None,
            "printed": printed_to_dict(mark),
            "clean": {"text": clean.text, "removed": [{"line": 0, "reason": "page_number_line"}],
                      "ends_with_hyphen": False},
        })  # fmt: skip

    config = ChunkConfig()
    chunks = chunk_pages(clean_pages, printed, config, doc_id="MEDICION")
    body = "\n".join(p["clean"]["text"] for p in records)
    data = {
        "schema_version": SCHEMA_VERSION,
        "processor_version": PROCESSOR_VERSION,
        "document": {
            "doc_id": None,
            "source_file": f"{title}.txt",
            "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "page_count": len(records),
            "printed_page_summary": printed_summary(printed),
        },
        "config": {"ocr_lang": "spa+eng+fra", "ocr_dpi": 300, "min_chars": 10, "min_word_ratio": 0.6,
                   "chunk_target_chars": config.target_chars, "chunk_overlap_chars": config.overlap_chars,
                   "force_ocr": []},
        "manual_rules": [],
        "pages": records,
        "chunks": [chunk_to_dict(c) for c in chunks],
    }  # fmt: skip
    errors = validate_document(data)
    if errors:
        raise SystemExit("El JSON de medición no es válido:\n" + "\n".join(errors[:20]))
    return data


def cmd_corpus(args: argparse.Namespace) -> None:
    text = args.texto.read_text(encoding="utf-8-sig")
    data = build_corpus(text, args.texto.stem)
    args.salida.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"{args.salida}: {data['document']['page_count']} páginas, {len(data['chunks'])} fragmentos")


# --- base de medición ----------------------------------------------------------------------------


def _measure_params() -> dict[str, str]:
    env_file = default_env_file(Path.cwd())
    file_values = parse_env_file(env_file) if env_file else {}
    url = os.environ.get("DATABASE_URL_MEDICION") or file_values.get("DATABASE_URL_MEDICION", "")
    if not url:
        raise SystemExit("Falta DATABASE_URL_MEDICION (variable de entorno o .env).")
    params = connection_params(url)
    production = os.environ.get("DATABASE_URL") or file_values.get("DATABASE_URL", "")
    if production:
        prod = connection_params(production)
        same = all(params.get(k) == prod.get(k) for k in ("host", "port", "dbname", "user"))
        if same:
            raise SystemExit("DATABASE_URL_MEDICION apunta a la misma base que DATABASE_URL: no se sigue.")
    return params


def cmd_cargar(args: argparse.Namespace) -> None:
    params = _measure_params()
    print(f"Base de medición: {describe(params)}")
    data = json.loads(args.json.read_text(encoding="utf-8"))
    with psycopg.connect(**params) as conn:
        applied = apply_migrations(conn, REPO / "db" / "migrations")
        print(f"  Migraciones aplicadas: {len(applied)}")
        loaded = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
        conn.commit()
    start = time.perf_counter()
    for copy in range(loaded, args.copias):
        d = json.loads(json.dumps(data))
        d["document"]["sha256"] = hashlib.sha256(f"{data['document']['sha256']}-{copy}".encode()).hexdigest()
        d["document"]["source_file"] = f"{Path(data['document']['source_file']).stem}-copia-{copy + 1:02d}.txt"
        with psycopg.connect(**params) as conn:
            result = load_document(conn, d)
        print(f"  {result.doc_id}: {result.pages} páginas ({time.perf_counter() - start:.0f} s)", flush=True)
    with psycopg.connect(**params, autocommit=True) as conn:
        conn.execute("VACUUM ANALYZE pages")
        conn.execute("VACUUM ANALYZE chunks")
        pages, chunks = conn.execute("SELECT (SELECT count(*) FROM pages), (SELECT count(*) FROM chunks)").fetchone()
        size = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        if not conn.execute("SELECT 1 FROM synonym_terms LIMIT 1").fetchone():
            (gid,) = conn.execute("INSERT INTO synonym_groups (label) VALUES ('medición') RETURNING id").fetchone()
            for term in ("caballero", "hidalgo", "caballero andante"):
                conn.execute("INSERT INTO synonym_terms (group_id, term) VALUES (%s, %s)", (gid, term))
    print(f"Total: {pages} páginas, {chunks} fragmentos, {size / 1e6:.1f} MB")


# --- medición ------------------------------------------------------------------------------------

SEARCHES = [
    ("palabra muy común", "caballero", {}),
    ("palabra muy común con sinónimos", "caballero", {"synonyms": "true"}),
    ("palabra muy común sin sinónimos", "caballero", {"synonyms": "false"}),
    ("dos palabras", "molinos viento", {}),
    ("frase", "«en un lugar de la Mancha»", {}),
    ("exclusión", "Dulcinea -Toboso", {}),
    ("sin tildes", "insula gobernador", {}),
    ("con errores (aproximada)", "Dulsinea del Tovoso señora", {}),
    ("sin resultados", "xqzw", {}),
    # Con el primer documento de la base (FIRST_DOC se sustituye al medir).
    ("palabra muy común en un documento", "caballero", {"doc": "FIRST_DOC"}),
    ("aproximada completa en un documento", "Dulsinea del Tovoso señora",
     {"doc": "FIRST_DOC", "approximate_full": "true"}),
]


def _request(base: str, method: str, path: str, *, token=None, body=None, params=None, timeout=180):
    url = base.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload, status, headers = resp.read(), resp.status, resp.headers
    except urllib.error.HTTPError as exc:
        payload, status, headers = exc.read(), exc.code, exc.headers
    total = (time.perf_counter() - start) * 1000
    server = re.search(r"dur=([\d.]+)", headers.get("Server-Timing", "") or "")
    return status, (json.loads(payload) if payload else None), total, float(server.group(1)) if server else None


def _quotes(data: dict, rng: random.Random) -> list[tuple[str, str]]:
    texts = [p["clean"]["text"] for p in data["pages"] if len(p["clean"]["text"]) > 1500]
    out = []
    for label, damaged in (("cita copiada", False), ("cita copiada", False), ("cita con OCR dañado (10 %)", True)):
        t = " ".join(rng.choice(texts).split())
        a = t.find(" ", rng.randrange(0, len(t) - 400)) + 1
        quote = t[a : t.rfind(" ", a, a + 220)]
        if damaged:
            quote = "".join(rng.choice("ceaoiln") if c.isalpha() and rng.random() < 0.10 else c for c in quote)
        out.append((label, quote))
    out.append(("cita inventada", "La política educativa colombiana privilegió la cobertura sobre la calidad en las zonas rurales."))
    return out


def _median_row(label: str, runs: list[tuple[float, float | None]]) -> str:
    total = statistics.median(r[0] for r in runs)
    servers = [r[1] for r in runs if r[1] is not None]
    server = f"{statistics.median(servers):7.0f}" if servers else "      —"
    return f"  {label:38} total {total:7.0f} ms · servidor {server} ms"


def cmd_medir(args: argparse.Namespace) -> None:
    params = _measure_params()
    data = json.loads(args.json.read_text(encoding="utf-8")) if args.json else None
    password = secrets.token_urlsafe(24)
    with psycopg.connect(**params) as conn:
        if conn.execute("SELECT 1 FROM admin.users WHERE username = %s", (MEASURE_USER,)).fetchone():
            change_password(conn, MEASURE_USER, password)
        else:
            create_user(conn, MEASURE_USER, password, "Cuenta de medición")
        (first_doc,) = conn.execute("SELECT doc_id FROM documents ORDER BY id LIMIT 1").fetchone()

    base = args.url
    print(f"API: {base}")
    start = time.perf_counter()
    status, _, _, _ = _request(base, "GET", "/health", timeout=240)
    print(f"  /health {status} (despertar: {(time.perf_counter() - start):.1f} s)")
    logins = []
    token = None
    for _ in range(RUNS):
        status, body, total, server = _request(base, "POST", "/auth/login",
                                               body={"username": MEASURE_USER, "password": password})  # fmt: skip
        if status != 200:
            raise SystemExit(f"No se pudo iniciar sesión: {status} {body}")
        token = body["token"]
        logins.append((total, server))
    print(_median_row("inicio de sesión (argon2id)", logins))
    print(_median_row("/health", [_request(base, "GET", "/health")[2:] for _ in range(RUNS)]))

    for label, q, extra in SEARCHES:
        extra = {k: (first_doc if v == "FIRST_DOC" else v) for k, v in extra.items()}
        runs, info = [], ""
        for _ in range(RUNS):
            status, body, total, server = _request(base, "GET", "/search", token=token, params={"q": q, **extra})
            if status != 200:
                raise SystemExit(f"Búsqueda «{q}»: {status} {body}")
            runs.append((total, server))
            order = "" if body.get("ranked", True) else " (sin ordenar)"
            info = (f" · {body['total']} coincidencias{order}, {len(body['hits'])} mostradas, "
                    f"aproximada {body.get('approximate_status', '?')}")
        print(_median_row(f"buscar: {label}", runs) + info)

    if data:
        for label, quote in _quotes(data, random.Random(20261223)):
            runs, verdict = [], None
            for _ in range(RUNS):
                status, body, total, server = _request(base, "POST", "/verify", token=token, body={"quote": quote})
                if status != 200:
                    raise SystemExit(f"Verificar: {status} {body}")
                runs.append((total, server))
                verdict = f"{body['verdict']} ({body['similarity']} %, {len(body['matches'])} apariciones)"
            print(_median_row(f"verificar: {label}", runs) + f" · {verdict}")

    _request(base, "POST", "/auth/logout", token=token)


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="medicion_render.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("corpus", help="convierte un texto de Gutenberg en el JSON del procesador")
    c.add_argument("texto", type=Path)
    c.add_argument("--salida", type=Path, required=True)
    l = sub.add_parser("cargar", help="migra la base de medición y carga copias hasta N documentos")
    l.add_argument("json", type=Path)
    l.add_argument("--copias", type=int, default=20)
    m = sub.add_parser("medir", help="mide la API publicada")
    m.add_argument("url")
    m.add_argument("--json", type=Path, help="JSON del corpus, para tomar las citas del verificador")
    args = parser.parse_args(argv)
    {"corpus": cmd_corpus, "cargar": cmd_cargar, "medir": cmd_medir}[args.cmd](args)


if __name__ == "__main__":
    main()
