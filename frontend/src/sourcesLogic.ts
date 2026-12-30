// Buscar fuentes en internet (CLAUDE.md §17 y §18): dirección de la consulta, filtros y textos de cada tarjeta.
import { plural, thousands } from "./logic";
import type {
  AccessCode,
  DocGroup,
  LanguageStatus,
  SearchLanguage,
  SourceCopy,
  SourceId,
  SourceResult,
  SourceStatus,
  WebGroupId,
  WebUsage,
  WorldBankScope,
} from "./types";

export const SOURCES: { id: SourceId; label: string; help: string }[] = [ // las cuatro académicas
  { id: "openalex", label: "OpenAlex", help: "artículos, libros y tesis académicos" },
  { id: "worldbank", label: "Banco Mundial", help: "documentos e informes del Banco Mundial" },
  { id: "eric", label: "ERIC", help: "investigación educativa, casi toda en inglés" },
  { id: "lareferencia", label: "LA Referencia", help: "tesis y artículos de repositorios de América Latina" },
];

// Búsqueda web (§21): un grupo de sitios por consulta (un crédito de Tavily cada una). Solo si se nombran en la
// dirección: sin «source», el servidor busca solo en las cuatro académicas.
export const WEB_GROUPS: { id: WebGroupId; label: string }[] = [
  { id: "web_gov", label: "Gobierno de Colombia" },
  { id: "web_org", label: "Organismos y fundaciones" },
  { id: "web_press", label: "Prensa y revistas" },
];
export const ALL_SOURCE_IDS: SourceId[] = [...SOURCES.map((s) => s.id), ...WEB_GROUPS.map((g) => g.id)];

export function isWeb(id: SourceId): id is WebGroupId {
  return id.startsWith("web_");
}

// Orden de las etiquetas de acceso en los filtros; «De pago» solo aparece si una fuente lo dice.
export const ACCESS_ORDER: AccessCode[] = ["free", "legal_free_copy", "no_known_free_copy", "not_stated", "paid"];
export const ACCESS_LABELS: Record<AccessCode, string> = {
  free: "Gratis",
  legal_free_copy: "Versión gratuita legal",
  no_known_free_copy: "Sin copia gratuita conocida",
  not_stated: "Acceso no indicado por la fuente",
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

/** Búsqueda en inglés (§19): activa por defecto; `query` es la versión corregida por el investigador
 *  (sin ella, la API traduce con el glosario). */
export interface EnglishOption {
  search: boolean;
  query?: string | null;
}

export function sourcesPath(
  q: string,
  sources: SourceId[],
  limit = SOURCES_LIMIT,
  wbScope: WorldBankScope = "all",
  english: EnglishOption = { search: true },
  web: { webEnglish?: boolean } = {},
): string {
  const params = new URLSearchParams({ q, limit: String(limit) });
  // Con las cuatro académicas (y ningún grupo web) no hace falta nombrarlas: es lo que la API busca sin «source».
  const academicOnly = sources.length === SOURCES.length && SOURCES.every((s) => sources.includes(s.id));
  if (!academicOnly) for (const s of ALL_SOURCE_IDS.filter((id) => sources.includes(id))) params.append("source", s);
  if (wbScope !== "all" && sources.includes("worldbank")) params.set("wb_scope", wbScope);
  if (!english.search) params.set("english", "false");
  else if (english.query?.trim()) params.set("q_en", english.query.trim());
  if (web.webEnglish && english.search && sources.some(isWeb)) params.set("web_english", "true");
  return `/sources/search?${params.toString()}`;
}

// --- Búsqueda web: créditos y cuántas búsquedas quedan (§21) ----------------------------------------

/** Créditos de una búsqueda: uno por grupo de sitios, el doble si la web también busca en inglés. */
export function webCredits(groups: number, english: boolean): number {
  return groups * (english ? 2 : 1);
}

const MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
  "noviembre", "diciembre"];

function parseDay(iso: string | null | undefined): [number, number, number] | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso ?? "");
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
  return [y, mo, d];
}

/** «1 de enero». */
export function resetsOnText(iso: string): string {
  const day = parseDay(iso);
  return day ? `${day[2]} de ${MONTHS[day[1] - 1]}` : iso;
}

/** «20 de agosto de 2019», o null si no es una fecha. */
export function publishedText(iso: string | null | undefined): string | null {
  const day = parseDay(iso);
  return day ? `${day[2]} de ${MONTHS[day[1] - 1]} de ${day[0]}` : null;
}

export function usageText(u: WebUsage): string {
  const credits = `${thousands(u.remaining_credits)} de ${thousands(u.limit)} créditos, ${u.origin === "tavily" ? "según Tavily" : "contados por este sistema"}`;
  const back = `Vuelven el ${resetsOnText(u.resets_on)}.`;
  if (u.remaining_searches === 0) return `No quedan búsquedas web con los tres grupos este mes (${credits}). ${back}`;
  if (u.remaining_searches === 1) return `Queda 1 búsqueda web este mes (${credits}). ${back}`;
  return `Quedan unas ${thousands(u.remaining_searches)} búsquedas web este mes (${credits}). ${back}`;
}

/** Los grupos web sin cupo no tienen línea propia: el aviso sale una sola vez. */
export function visibleStatuses(statuses: SourceStatus[]): SourceStatus[] {
  return statuses.filter((s) => s.status !== "quota");
}

// --- Español e inglés a la vez (§19) ----------------------------------------------------------------

export const SEARCH_LANGUAGES: SearchLanguage[] = ["es", "en"];
export const SEARCH_LANGUAGE_NAMES: Record<SearchLanguage, string> = { es: "español", en: "inglés" };

/** «encontrado en español y en inglés». */
export function foundWithText(langs: readonly SearchLanguage[]): string {
  const names = SEARCH_LANGUAGES.filter((l) => langs.includes(l)).map((l) => `en ${SEARCH_LANGUAGE_NAMES[l]}`);
  return `encontrado ${names.join(" y ")}`;
}

/** Cuántos resultados salieron con cada versión (uno encontrado con las dos cuenta en las dos). */
export function languageCounts(results: SourceResult[]): Map<SearchLanguage, number> {
  const counts = new Map<SearchLanguage, number>();
  for (const r of results) for (const l of r.found_with) counts.set(l, (counts.get(l) ?? 0) + 1);
  return counts;
}

/** La fuente respondió con todas las versiones buscadas. */
export function sourceIsOk(s: SourceStatus): boolean {
  return s.status === "ok" && (s.languages ?? []).every((l) => l.status === "ok");
}

function languagePart(l: LanguageStatus): string {
  if (l.status !== "ok") return l.message ?? "no respondió.";
  if (l.total === null) return plural(l.returned, "resultado", "resultados");
  if (l.total === 0) return "ningún resultado";
  return plural(l.total, "resultado", "resultados");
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
  languages?: Set<SearchLanguage>,
): SourceResult[] {
  return results.filter(
    (r) =>
      access.has(r.access) &&
      sources.has(r.source) &&
      !(hideDuplicates && r.duplicate) &&
      !(groups && r.doc_group && !groups.has(r.doc_group)) &&
      !(languages && !r.found_with.some((l) => languages.has(l))),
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
  if (isWeb(r.source)) return [r.venue, publishedText(r.published)].filter(Boolean).join(" · "); // plataforma y fecha
  return [authorsText(r), r.year !== null ? String(r.year) : null, r.venue].filter(Boolean).join(" · ");
}

export function statusText(s: SourceStatus, wbScope: WorldBankScope = "all"): string {
  const scope = s.source === "worldbank" ? WB_SCOPES.find((x) => x.id === wbScope)?.status : "";
  const name = scope ? `${s.name} (${scope})` : s.name;
  const langs = s.languages ?? [];
  if (langs.length > 1) {
    const parts = langs.map((l) => `en ${SEARCH_LANGUAGE_NAMES[l.language]}, ${languagePart(l)}`);
    return `${name}: ${parts.join("; ")} · se muestran ${s.returned}`;
  }
  if (s.status !== "ok") return `${name}: ${s.message ?? "no respondió."}`;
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

// Tipos más comunes de OpenAlex, ERIC y LA Referencia; los del Banco Mundial son su propia clasificación y se
// dejan tal cual. Un tipo que no está en la lista se muestra como viene.
const OPENALEX_TYPES: Record<string, string> = {
  article: "artículo", preprint: "preimpresión", book: "libro", "book-chapter": "capítulo de libro",
  dissertation: "tesis", report: "informe", review: "artículo de revisión", dataset: "conjunto de datos", editorial: "editorial",
  letter: "carta", other: "otro",
};
const ERIC_TYPES: Record<string, string> = {
  "Journal Articles": "artículo de revista", "Reports - Research": "informe de investigación",
  "Reports - Descriptive": "informe descriptivo", "Reports - Evaluative": "informe de evaluación",
  "Information Analyses": "análisis de información", "Opinion Papers": "artículo de opinión",
  "Speeches/Meeting Papers": "ponencia", "Books": "libro", "Book/Product Reviews": "reseña",
  "Dissertations/Theses - Doctoral Dissertations": "tesis doctoral", "Numerical/Quantitative Data": "datos numéricos",
  "Guides - Non-Classroom": "guía", "Collected Works - General": "obra colectiva", "Tests/Questionnaires": "pruebas o cuestionarios",
};
const LAREFERENCIA_TYPES: Record<string, string> = {
  article: "artículo", book: "libro", bookPart: "capítulo de libro", masterThesis: "tesis de maestría",
  doctoralThesis: "tesis doctoral", bachelorThesis: "trabajo de grado", report: "informe",
  conferenceObject: "ponencia", workingPaper: "documento de trabajo", review: "reseña", other: "otro",
};

export function languageName(code: string | null): string | null {
  if (!code) return null;
  return LANGUAGES[code.trim().toLowerCase()] ?? code;
}

export function typeName(r: SourceResult): string | null {
  if (!r.doc_type) return null;
  if (r.source === "openalex") return OPENALEX_TYPES[r.doc_type] ?? r.doc_type;
  if (r.source === "lareferencia") return LAREFERENCIA_TYPES[r.doc_type] ?? r.doc_type;
  if (r.source === "eric") return r.doc_type.split("; ").map((t) => ERIC_TYPES[t] ?? t).join("; ");
  return r.doc_type;
}

/** Enlaces de la tarjeta, en orden: la copia gratuita, la página en la fuente, la de la editorial y el DOI (sin repetir). */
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
  add(r.publisher_url, "Ver en la editorial");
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
  if (isWeb(r.source)) return null; // una página web no es un trabajo académico
  return r.title ? `https://scholar.google.com/scholar?q=${encodeURIComponent(`"${r.title}"`)}` : null;
}
