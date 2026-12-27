// Buscar fuentes en internet (CLAUDE.md §17): dirección de la consulta, filtros y textos de cada tarjeta.
import { plural } from "./logic";
import type { AccessCode, DocGroup, SourceCopy, SourceId, SourceResult, SourceStatus, WorldBankScope } from "./types";

export const SOURCES: { id: SourceId; label: string; help: string }[] = [
  { id: "openalex", label: "OpenAlex", help: "artículos, libros y tesis académicos" },
  { id: "worldbank", label: "Banco Mundial", help: "documentos e informes del Banco Mundial" },
];

// Orden de las etiquetas de acceso en los filtros; «De pago» solo aparece si una fuente lo dice.
export const ACCESS_ORDER: AccessCode[] = ["free", "legal_free_copy", "no_known_free_copy", "paid"];
export const ACCESS_LABELS: Record<AccessCode, string> = {
  free: "Gratis",
  legal_free_copy: "Versión gratuita legal",
  no_known_free_copy: "Sin copia gratuita conocida",
  paid: "De pago",
};

// Banco Mundial: qué traer (en la consulta) y tipo de cada resultado (en pantalla). «Todo» por defecto: todo se muestra.
export const WB_SCOPES: { id: WorldBankScope; label: string; status: string }[] = [
  { id: "all", label: "Todo", status: "" },
  { id: "studies", label: "Solo estudios e informes", status: "solo estudios e informes" },
  { id: "studies_evaluations", label: "Estudios y evaluaciones de proyectos", status: "estudios y evaluaciones de proyectos" },
];
export const DOC_GROUP_ORDER: DocGroup[] = ["study", "project_evaluation", "project_admin", "other"];
export const DOC_GROUP_LABELS: Record<DocGroup, string> = {
  study: "Estudio o informe",
  project_evaluation: "Evaluación o diseño de proyecto",
  project_admin: "Documento administrativo de proyecto",
  other: "Otro",
};

export const SOURCES_LIMIT = 20;
export const MAX_AUTHORS_SHOWN = 3;

export function sourcesPath(q: string, sources: SourceId[], limit = SOURCES_LIMIT, wbScope: WorldBankScope = "all"): string {
  const params = new URLSearchParams({ q, limit: String(limit) });
  // Con todas las fuentes no hace falta nombrarlas: la API las consulta todas.
  if (sources.length < SOURCES.length) for (const s of sources) params.append("source", s);
  if (wbScope !== "all" && sources.includes("worldbank")) params.set("wb_scope", wbScope);
  return `/sources/search?${params.toString()}`;
}

export function accessCounts(results: SourceResult[]): Map<AccessCode, number> {
  const counts = new Map<AccessCode, number>();
  for (const r of results) counts.set(r.access, (counts.get(r.access) ?? 0) + 1);
  return counts;
}

/** Cuántos resultados del Banco Mundial hay de cada tipo (OpenAlex no tiene esta clasificación). */
export function groupCounts(results: SourceResult[]): Map<DocGroup, number> {
  const counts = new Map<DocGroup, number>();
  for (const r of results) if (r.doc_group) counts.set(r.doc_group, (counts.get(r.doc_group) ?? 0) + 1);
  return counts;
}

/** Los resultados con un acceso, una fuente y un tipo elegidos; sin los posibles duplicados si se pidió ocultarlos.
 *  El tipo solo filtra los resultados que lo tienen (los del Banco Mundial). */
export function filterResults(
  results: SourceResult[],
  access: Set<AccessCode>,
  sources: Set<SourceId>,
  hideDuplicates = false,
  groups?: Set<DocGroup>,
): SourceResult[] {
  return results.filter(
    (r) =>
      access.has(r.access) &&
      sources.has(r.source) &&
      !(hideDuplicates && r.duplicate) &&
      !(groups && r.doc_group && !groups.has(r.doc_group)),
  );
}

export function summaryText(results: SourceResult[], duplicates: number): string {
  const total = plural(results.length, "resultado", "resultados");
  if (duplicates === 0) return `${total} · ninguno marcado como posible duplicado`;
  return `${total} · ${plural(duplicates, "marcado como posible duplicado", "marcados como posibles duplicados")}`;
}

/** «del n.º 3 (OpenAlex)»: a qué resultado se parece un posible duplicado. */
export function duplicateOfText(r: SourceResult, results: SourceResult[]): string | null {
  if (!r.duplicate) return null;
  const of = results.find((x) => x.number === r.duplicate?.of);
  return of ? `n.º ${of.number} (${of.source_name})` : `n.º ${r.duplicate.of}`;
}

export function authorsText(r: SourceResult): string | null {
  if (r.authors.length === 0) return null;
  const shown = r.authors.slice(0, MAX_AUTHORS_SHOWN);
  const rest = r.authors.length - shown.length + r.more_authors;
  return rest > 0 ? `${shown.join("; ")} y ${plural(rest, "más", "más")}` : shown.join("; ");
}

export function metaText(r: SourceResult): string {
  return [authorsText(r), r.year !== null ? String(r.year) : null, r.venue].filter(Boolean).join(" · ");
}

export function statusText(s: SourceStatus, wbScope: WorldBankScope = "all"): string {
  const scope = s.source === "worldbank" ? WB_SCOPES.find((x) => x.id === wbScope)?.status : "";
  const name = scope ? `${s.name} (${scope})` : s.name;
  if (s.status === "error") return `${name}: ${s.message ?? "no respondió."}`;
  if (s.total === null) return `${name}: ${plural(s.returned, "resultado", "resultados")}`;
  if (s.total === 0) return `${name}: ningún resultado`;
  const shown = s.returned < s.total ? `; se muestran los ${s.returned} primeros` : "";
  return `${name}: ${plural(s.total, "resultado", "resultados")}${shown}`;
}

// Idiomas: OpenAlex da el código ISO («es»), el Banco Mundial el nombre en inglés («Spanish»).
const LANGUAGES: Record<string, string> = {
  es: "español", spanish: "español", en: "inglés", english: "inglés", fr: "francés", french: "francés",
  pt: "portugués", portuguese: "portugués", de: "alemán", german: "alemán", it: "italiano", italian: "italiano",
};

// Tipos de OpenAlex más comunes; los del Banco Mundial son su propia clasificación y se dejan tal cual.
const OPENALEX_TYPES: Record<string, string> = {
  article: "artículo", preprint: "preimpresión", book: "libro", "book-chapter": "capítulo de libro",
  dissertation: "tesis", report: "informe", review: "artículo de revisión", dataset: "conjunto de datos", editorial: "editorial",
  letter: "carta", other: "otro",
};

export function languageName(code: string | null): string | null {
  if (!code) return null;
  return LANGUAGES[code.trim().toLowerCase()] ?? code;
}

export function typeName(r: SourceResult): string | null {
  if (!r.doc_type) return null;
  return r.source === "openalex" ? (OPENALEX_TYPES[r.doc_type] ?? r.doc_type) : r.doc_type;
}

/** Enlaces de la tarjeta, en orden: la copia gratuita, la página en la fuente y el DOI (sin repetir). */
export function resultLinks(r: SourceResult): { href: string; label: string }[] {
  const links: { href: string; label: string }[] = [];
  const seen = new Set<string>();
  const add = (href: string | null, label: string) => {
    if (href && !seen.has(href)) {
      seen.add(href);
      links.push({ href, label });
    }
  };
  add(r.free_url, "Abrir la copia gratuita");
  add(r.url, r.access === "no_known_free_copy" || r.access === "paid" ? "Ver dónde conseguirlo" : "Ver en la fuente");
  add(r.doi_url, `DOI ${r.doi}`);
  return links;
}

// --- Si un enlace no abre (propuesta aprobada el 27 dic. 2026) --------------------------------------
// Los enlaces los da la fuente y a veces cambian o el sitio se cae. Alternativas, sin consultar nada al buscar:
// otras copias abiertas, la copia guardada por el archivo web y el título en Google Académico.

export const LINK_HELP =
  "Si un enlace no abre, prueba otra copia o el archivo web: los enlaces los da la fuente y a veces cambian o el sitio se cae.";

/** «Repositorio Uni (repo.uni.example) · versión aceptada». */
export function copyLabel(c: SourceCopy): string {
  const where = c.name ? `${c.name} (${c.host})` : c.host;
  return c.version ? `${where} · ${c.version}` : where;
}

/** La copia guardada por la Wayback Machine de la copia gratuita (o de la página). No del DOI: es solo una redirección. */
export function archiveUrl(r: SourceResult): string | null {
  const target = r.free_url ?? r.url;
  if (!target) return null;
  let host: string;
  try {
    host = new URL(target).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
  if (host === "doi.org" || host === "dx.doi.org") return null;
  return `https://web.archive.org/web/${target}`;
}

/** Búsqueda del título exacto en Google Académico: la hace el investigador en su navegador (sin raspado). */
export function scholarUrl(r: SourceResult): string | null {
  return r.title ? `https://scholar.google.com/scholar?q=${encodeURIComponent(`"${r.title}"`)}` : null;
}
