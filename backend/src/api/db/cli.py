"""Comando ``python -m api.db``: herramientas de base de datos del backend.

Subcomandos: ``migrar``, ``cargar-json``, ``sincronizar-ids``, ``cargar-codigos``, ``cargar-glosario``, ``uso``,
``buscar`` y ``verificar`` (para probar a mano la búsqueda y el verificador de citas en una base
local con los libros de prueba: los libros no se cargan en Supabase), y los de cuentas de la API:
``crear-usuario``, ``cambiar-contrasena``, ``usuarios``, ``crear-token-procesador``, ``tokens``,
``revocar`` y ``registro``. Las contraseñas se piden sin mostrarlas (o por la entrada estándar con
``--contrasena-stdin``); nunca se pasan como argumento.
Los mensajes están en español. La cadena de conexión (``DATABASE_URL``) nunca se imprime: solo se muestran servidor, puerto y base de datos.

Códigos de salida: 0 bien, 1 error, 130 interrumpido.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from datetime import datetime
from pathlib import Path

import psycopg

from api.auth import (
    AuthError,
    PasswordError,
    change_password,
    create_processor_token,
    create_user,
    list_audit,
    list_tokens,
    list_users,
    revoke_token,
    revoke_user_tokens,
)
from api.auth.passwords import check_rules
from api.glossary import SEED_FILE, GlossaryError, load_seed, read_seed
from api.library import UnknownDocuments, check_doc_ids

from .codes import load_codes, read_codes
from .config import ConfigError, connection_params, database_url, default_env_file, describe, find_repo_root
from .ids import sync_counters
from .load_json import LoadError, LoadResult, load_document, read_document
from .matrix import MATRIX_FILENAME, MatrixError, read_matrix_ids
from .migrate import Migration, MigrationError, apply_migrations, discover
from .search_output import search_lines, verification_lines
from .storage import StorageUsage, storage_usage, table_sizes

MAX_LIMIT = 200  # resultados como máximo en ``buscar``


class CliError(Exception):
    """Error que se muestra al usuario tal cual, sin traza."""


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m api.db",
        description="Herramientas de base de datos del sistema (migraciones y cargas).",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="subcomando")
    migrar = sub.add_parser(
        "migrar",
        help="aplica las migraciones pendientes",
        description=(
            "Aplica, en orden, las migraciones de db/migrations que falten en la base de datos "
            "indicada por DATABASE_URL (variable de entorno o archivo .env)."
        ),
    )
    migrar.add_argument(
        "--migraciones",
        type=Path,
        metavar="CARPETA",
        help="carpeta de migraciones (por defecto, db/migrations del repositorio)",
    )
    cargar = sub.add_parser(
        "cargar-json",
        help="carga el JSON de un documento procesado",
        description=(
            "Carga en la base de datos el JSON que genera el procesador (páginas y fragmentos). "
            "Las líneas originales y las cajas de palabras del OCR no se guardan en la base."
        ),
    )
    cargar.add_argument("archivo", type=Path, metavar="ARCHIVO", help="JSON generado por el procesador")
    cargar.add_argument(
        "--doc-id",
        metavar="DOC-NNN",
        help="DOC_ID del documento (manda sobre el del JSON); sin él, se asigna el siguiente libre",
    )
    cargar.add_argument(
        "--reemplazar",
        action="store_true",
        help="si el PDF ya está cargado, sustituye sus páginas y fragmentos (conserva el DOC_ID)",
    )
    sincronizar = sub.add_parser(
        "sincronizar-ids",
        help="sube los contadores de DOC_ID y EVID_ID a los de la matriz",
        description=(
            "Lee la matriz en modo solo lectura (DOC_ID de la hoja 01, EVID_ID de la hoja 09) y "
            "sube cada contador al número más alto encontrado. Nunca baja un contador ni "
            "escribe en el Excel."
        ),
    )
    sincronizar.add_argument(
        "matriz",
        type=Path,
        nargs="?",
        metavar="MATRIZ",
        help=f"archivo .xlsx de la matriz (por defecto, fixtures/{MATRIX_FILENAME})",
    )
    codigos = sub.add_parser(
        "cargar-codigos",
        help="carga los códigos teóricos (hoja 02), los estatutos (hoja 00) y los riesgos (hoja 12) de la matriz",
        description=(
            "Lee la matriz en modo solo lectura y carga en la base los códigos teóricos de la "
            "hoja 02, los nombres de los estatutos de evidencia de la hoja 00 y la lista de "
            "riesgos epistemológicos de la hoja 12. Volver a cargar actualiza los textos; lo que "
            "ya no está en la matriz no se borra, se informa."
        ),
    )
    codigos.add_argument(
        "matriz",
        type=Path,
        nargs="?",
        metavar="MATRIZ",
        help=f"archivo .xlsx de la matriz (por defecto, fixtures/{MATRIX_FILENAME})",
    )
    glosario = sub.add_parser(
        "cargar-glosario",
        help="carga el vocabulario inicial del glosario español–inglés (entra como «propuesto, por revisar»)",
        description=(
            "Lee db/seeds/glosario_es_en.tsv (o el archivo indicado) y agrega a la base los pares que "
            "faltan, como «propuesto, por revisar». Nunca toca lo que el investigador confirmó, editó o "
            "borró, ni vuelve a proponer un par que él agregó a mano."
        ),
    )
    glosario.add_argument("--archivo", type=Path, metavar="ARCHIVO", help="archivo .tsv del glosario")
    sub.add_parser(
        "uso",
        help="muestra el espacio usado por la base de datos",
        description=(
            "Muestra cuánto ocupa la base de datos frente al límite del plan (0,5 GB por "
            "defecto) y el tamaño de cada tabla. Avisa al pasar el umbral (80 % por defecto)."
        ),
    )
    buscar = sub.add_parser(
        "buscar",
        help="busca en los documentos cargados (para probar a mano)",
        description=(
            "Busca en los fragmentos de los documentos cargados. Palabras sueltas en AND, "
            "«frase exacta» entre comillas y -palabra para excluir. Primero las coincidencias "
            "por palabras y, si quedan puestos, las aproximadas (errores de OCR). En PowerShell "
            "escribe la consulta entre comillas simples y las frases con comillas latinas o "
            "curvas: 'capital «campo científico» -habitus'."
        ),
    )
    buscar.add_argument("consulta", nargs="+", metavar="CONSULTA", help="texto que se busca")
    buscar.add_argument(
        "--doc", action="append", metavar="DOC-NNN", dest="docs",
        help="busca solo en este documento (se puede repetir)",
    )
    buscar.add_argument(
        "--limite", type=int, default=20, metavar="N", help=f"resultados que se muestran (1–{MAX_LIMIT}; 20 por defecto)",
    )
    buscar.add_argument("--sin-sinonimos", action="store_true", help="no añade los sinónimos de la lista")
    buscar.add_argument("--sin-aproximada", action="store_true", help="solo coincidencias por palabras")
    buscar.add_argument(
        "--aproximada-completa", action="store_true",
        help="búsqueda aproximada sin el corte de 2 s (exige --doc)",
    )
    buscar.add_argument("--completo", action="store_true", help="muestra el fragmento entero, no un extracto")
    verificar = sub.add_parser(
        "verificar",
        help="verifica una cita: si está en los documentos y en qué página (para probar a mano)",
        description=(
            "Busca la cita tal cual (sin sinónimos) y da el veredicto: coincide (95 % o más), "
            "coincide en parte: revisar (75–95 %) o no encontrada: no verificada (menos de 75 %), "
            "con el documento, las páginas y el pasaje real. Para citas largas o con comillas, "
            "guárdala en un archivo de texto UTF-8 y usa --archivo."
        ),
    )
    verificar.add_argument("cita", nargs="*", metavar="CITA", help="texto de la cita")
    verificar.add_argument("--archivo", type=Path, metavar="ARCHIVO", help="lee la cita de un archivo de texto (UTF-8)")
    verificar.add_argument(
        "--doc", action="append", metavar="DOC-NNN", dest="docs",
        help="verifica solo en este documento (se puede repetir)",
    )
    _add_account_commands(sub)
    return parser


def _add_account_commands(sub) -> None:
    stdin_help = "lee la contraseña de la entrada estándar (una línea) en vez de pedirla"
    crear = sub.add_parser(
        "crear-usuario", help="crea una cuenta de la API",
        description="Crea una cuenta de la API. La contraseña (12 caracteres o más) se pide dos veces sin mostrarla.",
    )
    crear.add_argument("usuario", metavar="USUARIO", help="nombre de usuario (minúsculas, números, . _ -)")
    crear.add_argument("--nombre", metavar="NOMBRE", help="nombre para mostrar (opcional)")
    crear.add_argument("--contrasena-stdin", action="store_true", help=stdin_help)
    cambiar = sub.add_parser(
        "cambiar-contrasena", help="cambia la contraseña de una cuenta (y cierra sus sesiones web)",
        description="Cambia la contraseña de una cuenta, cierra todas sus sesiones web y quita su bloqueo por "
                    "intentos fallidos. Sirve para recuperar una contraseña olvidada.",
    )
    cambiar.add_argument("usuario", metavar="USUARIO")
    cambiar.add_argument("--contrasena-stdin", action="store_true", help=stdin_help)
    sub.add_parser("usuarios", help="lista las cuentas de la API")
    token = sub.add_parser(
        "crear-token-procesador", help="crea un token para que el procesador suba documentos",
        description="Crea un token del procesador para la cuenta indicada. Solo sirve para subir documentos; "
                    "no vence hasta que se revoca. Se muestra una sola vez.",
    )
    token.add_argument("usuario", metavar="USUARIO")
    token.add_argument("--nombre", metavar="NOMBRE", help="para reconocerlo después (p. ej. «PC del investigador»)")
    tokens = sub.add_parser("tokens", help="lista los tokens del procesador y las sesiones web activas")
    tokens.add_argument("usuario", nargs="?", metavar="USUARIO", help="solo los de esta cuenta")
    revocar = sub.add_parser(
        "revocar", help="revoca un token o sesión (o todos los de una cuenta)",
        description="Revoca un token del procesador o una sesión web por su número (ver «tokens»), o todos los "
                    "de una cuenta con --usuario.",
    )
    which = revocar.add_mutually_exclusive_group(required=True)
    which.add_argument("numero", nargs="?", type=int, metavar="NÚMERO", help="número del token o sesión")
    which.add_argument("--usuario", metavar="USUARIO", help="revoca todos los tokens y sesiones de la cuenta")
    registro = sub.add_parser("registro", help="muestra las últimas acciones registradas (quién, qué, cuándo)")
    registro.add_argument("--limite", type=int, default=30, metavar="N", help="acciones que se muestran (30 por defecto)")


def _migrations_dir(arg: Path | None, cwd: Path) -> Path:
    if arg is not None:
        return arg
    root = find_repo_root(cwd) or find_repo_root(Path(__file__).parent)
    if root is None:
        raise CliError("No se encontró la carpeta db/migrations. Indícala con --migraciones.")
    return root / "db" / "migrations"


def _connect(params: dict[str, str]) -> psycopg.Connection:
    try:
        return psycopg.connect(**params)
    except psycopg.Error as exc:
        message = str(exc).strip()
        password = params.get("password")
        if password:
            message = message.replace(password, "***")
        raise CliError(f"No se pudo conectar a la base de datos: {message}") from None


def _cmd_migrar(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    directory = _migrations_dir(args.migraciones, cwd)
    discover(directory)  # valida los archivos antes de conectar
    params = connection_params(database_url(os.environ, default_env_file(cwd)))
    print(f"Base de datos: {describe(params)}")
    print(f"Migraciones: {directory}")

    def report(migration: Migration) -> None:
        print(f"  Aplicada: {migration.name}", flush=True)

    with _connect(params) as conn:
        applied = apply_migrations(conn, directory, on_applied=report)
    if applied:
        print(f"Listo: {len(applied)} migración(es) aplicada(s).")
    else:
        print("No hay migraciones pendientes.")
    return 0


def _connection_from_environment() -> tuple[dict[str, str], psycopg.Connection]:
    params = connection_params(database_url(os.environ, default_env_file(Path.cwd())))
    print(f"Base de datos: {describe(params)}")
    return params, _connect(params)


def _print_load(result: LoadResult) -> None:
    s = result.printed_summary
    action = "Reemplazado" if result.replaced else "Cargado"
    print(f"{action}: {result.doc_id} · {result.source_file}")
    if result.doc_id_assigned:
        print(
            f"  {result.doc_id} asignado por el sistema (documento nuevo). Si el documento ya "
            "está en la matriz, bórralo y cárgalo con --doc-id y su DOC_ID."
        )
    print(f"  Páginas: {result.pages} · Fragmentos: {result.chunks}")
    print(
        f"  Página impresa: {s.get('high', 0)} alta, {s.get('inferred', 0)} inferida, "
        f"{s.get('manual', 0)} manual, {s.get('none', 0)} sin número; "
        f"{s.get('needs_review', 0)} por verificar"
    )


def _cmd_cargar_json(args: argparse.Namespace) -> int:
    data = read_document(args.archivo)  # antes de conectar: un archivo malo no toca la base
    _, conn = _connection_from_environment()
    with conn:
        result = load_document(conn, data, doc_id=args.doc_id, replace=args.reemplazar)
        _print_load(result)
        _print_usage(storage_usage(conn))
    return 0


def _mb(value: int) -> str:
    """Megabytes de 1.000.000 bytes (como cuenta Supabase), con coma decimal."""
    return f"{value / 1_000_000:.1f}".replace(".", ",") + " MB"


def _pct(ratio: float) -> str:
    return f"{ratio * 100:.1f}".replace(".", ",") + " %"


def _print_usage(usage: StorageUsage) -> None:
    print(
        f"Espacio usado: {_mb(usage.used_bytes)} de {_mb(usage.limit_bytes)} "
        f"({_pct(usage.used_ratio)}; aviso al {_pct(usage.warn_ratio).replace(',0 ', ' ')})"
    )
    if usage.warning:
        print(
            f"Aviso: la base de datos pasó el {_pct(usage.warn_ratio).replace(',0 ', ' ')} del "
            f"límite ({_mb(usage.used_bytes)} de {_mb(usage.limit_bytes)}). Revisa el espacio "
            "antes de cargar más documentos."
        )


def _cmd_uso(args: argparse.Namespace) -> int:
    _, conn = _connection_from_environment()
    with conn:
        usage = storage_usage(conn)
        tables = table_sizes(conn)
    _print_usage(usage)
    print("Tablas, de mayor a menor (datos + índices):")
    width = max((len(t.table_name) for t in tables), default=0)
    for t in tables:
        print(
            f"  {t.table_name:<{width}}  {_mb(t.total_bytes):>10}  "
            f"(datos {_mb(t.table_bytes)} · índices {_mb(t.index_bytes)})"
        )
    return 0


def _matrix_path(arg: Path | None) -> Path:
    if arg is not None:
        return arg
    root = find_repo_root(Path.cwd()) or find_repo_root(Path(__file__).parent)
    if root is None:
        raise CliError("Indica la ruta de la matriz (.xlsx).")
    return root / "fixtures" / MATRIX_FILENAME


def _cmd_cargar_glosario(args: argparse.Namespace) -> int:
    path = args.archivo
    if path is None:
        root = find_repo_root(Path.cwd()) or find_repo_root(Path(__file__).parent)
        if root is None:
            raise CliError("No se encontró db/seeds/glosario_es_en.tsv. Indícalo con --archivo.")
        path = root / SEED_FILE
    entries = read_seed(path)  # antes de conectar: un archivo malo no toca la base
    print(f"Glosario: {path} ({len(entries)} pares)")
    _, conn = _connection_from_environment()
    with conn:
        result = load_seed(conn, entries)
    print(
        f"  {result.added} {'nuevo' if result.added == 1 else 'nuevos'} (entran como «propuesto, por revisar»); "
        f"{result.already} ya {'estaba' if result.already == 1 else 'estaban'} (no se tocan)"
    )
    return 0


def _cmd_cargar_codigos(args: argparse.Namespace) -> int:
    path = _matrix_path(args.matriz)
    data = read_codes(path)  # antes de conectar: un archivo malo no toca la base
    print(f"Matriz: {path} (solo lectura)")
    _, conn = _connection_from_environment()
    with conn:
        report = load_codes(conn, data)
    print(
        f"  Códigos teóricos: {len(data.codes)} ({report.codes_added} nuevos, "
        f"{report.codes_updated} actualizados, {report.codes_unchanged} sin cambios)"
    )
    print(
        f"  Riesgos epistemológicos: {len(data.risks)} ({report.risks_added} nuevos, "
        f"{report.risks_unchanged} sin cambios)"
    )
    subtypes = sum(1 for s in data.statuses if s.parent_code)
    print(
        f"  Estatutos de evidencia: {len(data.statuses) - subtypes} y {subtypes} "
        f"{'subtipo' if subtypes == 1 else 'subtipos'} ({report.statuses_added} nuevos, "
        f"{report.statuses_updated} actualizados, {report.statuses_unchanged} sin cambios)"
    )
    if report.codes_not_in_matrix:
        print(
            "  En la base pero ya no en la matriz (se conservan): códigos "
            + ", ".join(report.codes_not_in_matrix)
        )
    if report.statuses_not_in_matrix:
        print(
            "  En la base pero ya no en la matriz (se conservan): estatutos "
            + ", ".join(report.statuses_not_in_matrix)
        )
    if report.risks_not_in_matrix:
        print(
            "  En la base pero ya no en la matriz (se conservan): riesgos "
            + ", ".join(report.risks_not_in_matrix)
        )
    return 0


def _cmd_sincronizar_ids(args: argparse.Namespace) -> int:
    path = _matrix_path(args.matriz)
    ids = read_matrix_ids(path)  # antes de conectar: un archivo malo no toca la base
    print(f"Matriz: {path} (solo lectura)")
    print(f"  Hoja 01: {ids.doc_count} DOC_ID, el más alto DOC-{ids.doc_max:03d}")
    print(f"  Hoja 09: {ids.evid_count} EVID_ID" + (f", el más alto EVID-{ids.evid_max:03d}" if ids.evid_count else ""))
    if ids.ignored:
        print(f"  Celdas ignoradas (no son un ID válido): {len(ids.ignored)}")
        for item in ids.ignored[:20]:
            print(f"    {item}")
    _, conn = _connection_from_environment()
    with conn:
        changes = sync_counters(conn, doc_max=ids.doc_max, evid_max=ids.evid_max)
    for kind, (before, after) in changes.items():
        note = "" if after != before else " (sin cambios)"
        print(f"  {kind}: {before} → {after}{note}")
    return 0


_SEARCH_NOT_READY = (
    "La base de datos no tiene las funciones de búsqueda. Aplica las migraciones pendientes "
    "con «python -m api.db migrar»."
)


def _check_docs(conn: psycopg.Connection, docs: list[str] | None) -> list[str] | None:
    try:
        return check_doc_ids(conn, docs)
    except UnknownDocuments as exc:
        raise CliError(str(exc)) from None


def _cmd_buscar(args: argparse.Namespace) -> int:
    from api.search.compile import QueryError
    from api.search.engine import search

    if not 1 <= args.limite <= MAX_LIMIT:
        raise CliError(f"--limite debe estar entre 1 y {MAX_LIMIT}.")
    text = " ".join(args.consulta)
    _, conn = _connection_from_environment()
    with conn:
        docs = _check_docs(conn, args.docs)
        try:
            result = search(
                conn, text, doc_ids=docs, limit=args.limite,
                approximate=not args.sin_aproximada, synonyms=not args.sin_sinonimos,
                approximate_full=args.aproximada_completa,
            )
        except QueryError as exc:
            raise CliError(str(exc)) from None
        except (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable):
            raise CliError(_SEARCH_NOT_READY) from None
    print(f"Consulta: {text}" + (f" · documentos: {', '.join(docs)}" if docs else ""))
    for line in search_lines(
        result, limit=args.limite, approximate=args.aproximada_completa or not args.sin_aproximada,
        synonyms=not args.sin_sinonimos, full=args.completo,
    ):
        print(line)
    return 0


def _quote_text(args: argparse.Namespace) -> str:
    if args.archivo is not None and args.cita:
        raise CliError("Escribe la cita o indica --archivo, no las dos cosas.")
    if args.archivo is not None:
        try:
            return args.archivo.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            raise CliError(f"No existe el archivo {args.archivo}.") from None
        except UnicodeDecodeError:
            raise CliError(f"El archivo {args.archivo} no está en UTF-8. Guárdalo como UTF-8.") from None
        except OSError as exc:
            raise CliError(f"No se pudo leer {args.archivo}: {exc.strerror}.") from None
    return " ".join(args.cita)


def _cmd_verificar(args: argparse.Namespace) -> int:
    from api.search.verify import normalize, verify

    quote = _quote_text(args)  # antes de conectar
    if not normalize(quote)[0]:
        raise CliError("Escribe la cita que quieres verificar (o indica --archivo).")
    _, conn = _connection_from_environment()
    with conn:
        docs = _check_docs(conn, args.docs)
        try:
            result = verify(conn, quote, doc_ids=docs)
        except (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable):
            raise CliError(_SEARCH_NOT_READY) from None
    if docs:
        print(f"Documentos: {', '.join(docs)}")
    for line in verification_lines(result):
        print(line)
    return 0


def _read_password(args: argparse.Namespace) -> str:
    if args.contrasena_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Contraseña (no se ve al escribir): ")
        if getpass.getpass("Repite la contraseña: ") != password:
            raise CliError("Las contraseñas no coinciden.")
    check_rules(password)  # antes de conectar
    return password


def _when(value: datetime | None) -> str:
    return value.astimezone().strftime("%Y-%m-%d %H:%M") if value else "—"


def _cmd_crear_usuario(args: argparse.Namespace) -> int:
    password = _read_password(args)
    _, conn = _connection_from_environment()
    with conn:
        create_user(conn, args.usuario, password, args.nombre)
    print(f"Cuenta creada: {args.usuario.strip().lower()}")
    return 0


def _cmd_cambiar_contrasena(args: argparse.Namespace) -> int:
    password = _read_password(args)
    _, conn = _connection_from_environment()
    with conn:
        closed = change_password(conn, args.usuario, password)
    print(f"Contraseña cambiada: {args.usuario.strip().lower()} · sesiones web cerradas: {closed}")
    return 0


def _cmd_usuarios(args: argparse.Namespace) -> int:
    _, conn = _connection_from_environment()
    with conn:
        users = list_users(conn)
    if not users:
        print("No hay cuentas. Crea una con «crear-usuario».")
    for username, display, created, changed, disabled in users:
        state = f" · desactivada el {_when(disabled)}" if disabled else ""
        print(f"  {username}" + (f" ({display})" if display else "")
              + f" · creada {_when(created)} · contraseña cambiada {_when(changed)}{state}")  # fmt: skip
    return 0


def _cmd_crear_token(args: argparse.Namespace) -> int:
    _, conn = _connection_from_environment()
    with conn:
        token_id, token = create_processor_token(conn, args.usuario, args.nombre)
    print(f"Token del procesador n.º {token_id} para {args.usuario.strip().lower()}:")
    print(f"  {token}")
    print("Guárdalo ahora: no se vuelve a mostrar. Solo sirve para subir documentos; se revoca con "
          f"«revocar {token_id}».")  # fmt: skip
    return 0


def _cmd_tokens(args: argparse.Namespace) -> int:
    _, conn = _connection_from_environment()
    with conn:
        rows = list_tokens(conn, args.usuario)
    if not rows:
        print("No hay tokens ni sesiones activas.")
    for token_id, username, kind, label, created, used, expires in rows:
        named = f" «{label}»" if label else ""
        what = {"processor": f"procesador{named}", "desktop": f"programa del PC{named}"}.get(kind, "sesión web")
        if expires is None:
            until = "no vence"
        elif kind == "desktop":
            until = f"vence {_when(expires)}"
        else:
            until = f"vence {_when(expires)} (o a las 12 h sin uso)"
        print(f"  n.º {token_id} · {username} · {what} · creado {_when(created)} · último uso {_when(used)} · {until}")
    return 0


def _cmd_revocar(args: argparse.Namespace) -> int:
    _, conn = _connection_from_environment()
    with conn:
        if args.usuario:
            count = revoke_user_tokens(conn, args.usuario)
            print(f"Revocados {count} token(s) y sesión(es) de {args.usuario.strip().lower()}.")
        else:
            owner = revoke_token(conn, args.numero)
            print(f"Revocado el n.º {args.numero} ({owner}).")
    return 0


_ACTIONS = {
    "login": "inició sesión", "login_failed": "intento fallido", "login_blocked": "intento bloqueado",
    "logout": "cerró sesión", "user_created": "cuenta creada", "password_changed": "contraseña cambiada",
    "token_created": "token creado", "token_revoked": "token revocado",
    "document_uploaded": "subió un documento", "document_replaced": "reemplazó un documento",
}  # fmt: skip


def _cmd_registro(args: argparse.Namespace) -> int:
    if not 1 <= args.limite <= 1000:
        raise CliError("--limite debe estar entre 1 y 1000.")
    _, conn = _connection_from_environment()
    with conn:
        rows = list_audit(conn, args.limite)
    if not rows:
        print("El registro está vacío.")
    for at, username, action, origin, detail in rows:
        extra = ", ".join(f"{k}: {v}" for k, v in detail.items()) if detail else ""
        print(f"  {_when(at)} · {username} · {_ACTIONS.get(action, action)} · desde "
              f"{'la API' if origin == 'api' else 'un comando'}" + (f" · {extra}" if extra else ""))  # fmt: skip
    return 0


_ACCOUNT_COMMANDS = {
    "crear-usuario": _cmd_crear_usuario,
    "cambiar-contrasena": _cmd_cambiar_contrasena,
    "usuarios": _cmd_usuarios,
    "crear-token-procesador": _cmd_crear_token,
    "tokens": _cmd_tokens,
    "revocar": _cmd_revocar,
    "registro": _cmd_registro,
}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "migrar":
            return _cmd_migrar(args)
        if args.command == "cargar-json":
            return _cmd_cargar_json(args)
        if args.command == "sincronizar-ids":
            return _cmd_sincronizar_ids(args)
        if args.command == "cargar-codigos":
            return _cmd_cargar_codigos(args)
        if args.command == "cargar-glosario":
            return _cmd_cargar_glosario(args)
        if args.command == "uso":
            return _cmd_uso(args)
        if args.command == "buscar":
            return _cmd_buscar(args)
        if args.command == "verificar":
            return _cmd_verificar(args)
        if args.command in _ACCOUNT_COMMANDS:
            return _ACCOUNT_COMMANDS[args.command](args)
        raise CliError(f"Subcomando desconocido: {args.command}")
    except (CliError, ConfigError, MigrationError, LoadError, MatrixError, AuthError, PasswordError, GlossaryError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrumpido.", file=sys.stderr)
        return 130
