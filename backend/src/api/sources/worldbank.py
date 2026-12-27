"""Cliente del Banco Mundial, Documents & Reports (CLAUDE.md §17; verificado en la tarea 0, 27 dic. 2026).

- ``GET https://search.worldbank.org/api/v3/wds?format=json&qterm=…&rows=…&os=0``, sin clave.
- Las palabras van en Y y **no ignora las tildes** («educación» ≠ «educacion»): la consulta se envía
  tal como se escribió.
- ``documents`` es un objeto con claves ``D<id>`` (y a veces ``facets``); los campos de varios valores
  son objetos ``{"0": …}``. No hay esquema publicado: se lee con cuidado.
- Documentos públicos → acceso «Gratis». El sistema solo muestra metadatos y enlaza al sitio.

**Tipo de documento** (propuesta aprobada el 27 dic. 2026; verificado con consultas reales):
- cada documento trae ``docty`` (tipo detallado) y ``majdocty`` (grupo grande, a veces dos separados por «;»).
  Cada resultado lleva su grupo (``GROUP_LABELS``): estudio o informe, evaluación o diseño de proyecto,
  documento administrativo de proyecto u otro. Los planes de compras están en «Project Documents», junto
  con las evaluaciones de los proyectos, que sí sirven: por eso el grupo no sale solo de ``majdocty``.
- ``scope``: «all» (todo, por defecto), «studies» (filtro ``majdocty_exact``) o «studies_evaluations».
  La API no excluye tipos (``!`` o ``-`` dan 0) y dos filtros de campos distintos van en Y (dan 0
  juntos): «studies_evaluations» hace dos consultas a la vez, una por campo, y alterna sus resultados.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

from api.sources.http import Fetch, FetchError
from api.sources.http import fetch as default_fetch
from api.sources.model import Access, SourcePage, SourceResult, SourceError, clean_text, web_url

ENDPOINT = "https://search.worldbank.org/api/v3/wds"
MAX_ROWS = 100  # la API acepta 500 (comprobado); la bandeja no necesita tantos
FIELDS = ("id", "display_title", "docdt", "docty", "majdocty", "count", "lang", "pdfurl", "url", "authr")
VENUE = "Banco Mundial"
_YEAR = re.compile(r"^(\d{4})-\d{2}-\d{2}")

SCOPES = ("all", "studies", "studies_evaluations")
GROUP_LABELS = {
    "study": "Estudio o informe",
    "project_evaluation": "Evaluación o diseño de proyecto",
    "project_admin": "Documento administrativo de proyecto",
    "other": "Otro",
}
# Grupos grandes (``majdocty``) de estudios e informes.
STUDY_GROUPS = ("Publications & Research", "Publications", "Economic & Sector Work", "Country Focus")
PROJECT_GROUP = "Project Documents"
# Tipos detallados (``docty``) de «Project Documents» que evalúan, diseñan o siguen un proyecto. Las ayudas
# memoria de las misiones van aquí (propuesta aprobada); el resto del grupo es administrativo.
EVALUATION_TYPES = (
    "Implementation Completion and Results Report",
    "Implementation Completion Report Review",
    "Project Performance Assessment Report",
    "Project Completion Report",
    "Project Appraisal Document",
    "Staff Appraisal Report",
    "Project Information Document",
    "Program Information Document",
    "Program Document",
    "Project Paper",
    "Memorandum & Recommendation of the President",
    "Implementation Status and Results Report",
    "Aide Memoire",
)


def doc_group(docty: str | None, majdocty: str | None) -> str:
    groups = {g.strip() for g in (majdocty or "").split(";") if g.strip()}
    if groups & set(STUDY_GROUPS):
        return "study"
    if docty in EVALUATION_TYPES:
        return "project_evaluation"
    if PROJECT_GROUP in groups:
        return "project_admin"
    return "other"


def search(query: str, *, fetch: Fetch = default_fetch, limit: int, timeout: float, scope: str = "all") -> SourcePage:
    text = " ".join(query.split())
    if not text:
        raise ValueError("La búsqueda está vacía.")
    if not 1 <= limit <= MAX_ROWS:
        raise ValueError(f"limit debe estar entre 1 y {MAX_ROWS}.")
    if scope not in SCOPES:
        raise ValueError(f"scope debe ser uno de {SCOPES}.")
    params = {"format": "json", "qterm": text, "rows": limit, "os": 0, "fl": ",".join(FIELDS)}
    studies = {**params, "majdocty_exact": "^".join(STUDY_GROUPS)}
    if scope == "all":
        return _page(_ask(params, fetch, timeout), limit)
    if scope == "studies":
        return _page(_ask(studies, fetch, timeout), limit)
    evaluations = {**params, "docty_exact": "^".join(EVALUATION_TYPES)}
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="banco-mundial") as pool:
        answers = [pool.submit(_ask, p, fetch, timeout) for p in (studies, evaluations)]
        (total_a, docs_a), (total_b, docs_b) = (a.result() for a in answers)
    mixed, seen = [], set()
    for pair in zip(docs_a, docs_b):
        for d in pair:
            _add(d, mixed, seen)
    for d in docs_a[len(docs_b):] + docs_b[len(docs_a):]:
        _add(d, mixed, seen)
    total = None if total_a is None or total_b is None else total_a + total_b
    return _page((total, mixed), limit)


def _add(d: dict, out: list[dict], seen: set) -> None:
    key = d.get("id")
    if key is None or key not in seen:
        seen.add(key)
        out.append(d)


def _page(answer: tuple[int | None, list[dict]], limit: int) -> SourcePage:
    total, docs = answer
    return SourcePage("worldbank", total, tuple(_result(d, i) for i, d in enumerate(docs[:limit], start=1)))


def _ask(params: dict, fetch: Fetch, timeout: float) -> tuple[int | None, list[dict]]:
    try:
        body = fetch(f"{ENDPOINT}?{urlencode(params)}", {}, timeout)
    except FetchError as exc:
        raise SourceError(_message(exc)) from None
    try:
        data = json.loads(body)
        documents = data["documents"]
        if not isinstance(documents, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise SourceError("El Banco Mundial devolvió una respuesta que no se entiende.") from None
    docs = [d for key, d in documents.items() if key.startswith("D") and isinstance(d, dict)]
    return _int(data.get("total")), docs


def _message(exc: FetchError) -> str:
    if exc.kind == "timeout":
        return "El Banco Mundial no respondió a tiempo."
    if exc.kind == "network":
        return "No se pudo conectar con el Banco Mundial."
    return f"El Banco Mundial respondió con un error (HTTP {exc.status})."


def _int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _values(field: object, key: str) -> list[str]:
    """``{"0": {"author": "A"}, "1": {"author": "B"}}`` → ["A", "B"] (también acepta una lista)."""
    items = field.values() if isinstance(field, dict) else field if isinstance(field, list) else []
    out = []
    for item in items:
        value = item.get(key) if isinstance(item, dict) else item
        if text := clean_text(value):
            out.append(text)
    return out


def _result(doc: dict, rank: int) -> SourceResult:
    authors = _values(doc.get("authors"), "author")
    date = doc.get("docdt")
    match = _YEAR.match(date) if isinstance(date, str) else None
    raw_id = doc.get("id")
    return SourceResult(
        source="worldbank",
        source_id=str(raw_id) if raw_id is not None else "",
        rank=rank,
        title=clean_text(doc.get("display_title")),
        authors=tuple(authors[:10]),
        more_authors=max(0, len(authors) - 10),
        year=int(match.group(1)) if match else None,
        venue=VENUE,
        doc_type=clean_text(doc.get("docty")),
        language=clean_text(doc.get("lang")),
        doi=None,
        access=Access.FREE,
        url=web_url(doc.get("url")),
        free_url=web_url(doc.get("pdfurl")),
        doc_group=doc_group(clean_text(doc.get("docty")), clean_text(doc.get("majdocty"))),
    )
