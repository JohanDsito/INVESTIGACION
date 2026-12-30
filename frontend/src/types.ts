// Formas de las respuestas de la API (backend/src/api/web/library.py). Claves en inglés, textos en español.

export type Confidence = "high" | "inferred" | "manual" | "none";

export interface PageInfo {
  pdf_page: number;
  printed_page: string | null;
  confidence: Confidence;
  needs_review: boolean;
  raw: string | null;
  /** Solo verdadero si la página impresa es segura: nunca se muestra como segura si es falso. */
  is_sure: boolean;
  label: string;
  /** El OCR dejó líneas con tinta sin leer (migración 0017): puede faltar texto en la página.
   * Es del texto, no del número: no cambia is_sure. Las evidencias guardadas no lo traen. */
  ocr_review?: boolean;
}

export interface Hit {
  ref: string;
  doc_id: string;
  title: string | null;
  source_file: string;
  chunk_index: number;
  source: "exact" | "approximate";
  source_label: string;
  score: number | null;
  similarity: number | null;
  page_label: string;
  match_pages: PageInfo[];
  pages: PageInfo[];
  text: string;
  highlights: Array<[number, number]>;
}

export interface SearchResponse {
  query: string;
  doc_ids: string[] | null;
  warnings: string[];
  notes: string[];
  synonyms: boolean;
  approximate: boolean;
  ranked: boolean;
  order: "relevance" | "library";
  order_label: string;
  total: number;
  total_is_upper_bound: boolean;
  approximate_status: "off" | "not_needed" | "done" | "cut";
  approximate_total: number | null;
  // Solo sin ordenar: cuántas coincidencias hay en cada documento, de más a menos (máximos si
  // total_is_upper_bound). Opcional: una API anterior al Paso 4, tarea 7, no lo envía.
  doc_counts?: DocCount[];
  hits: Hit[];
}

export interface DocCount {
  doc_id: string;
  title: string | null;
  source_file: string;
  count: number;
}

export interface PrintedSummary {
  high?: number;
  inferred?: number;
  manual?: number;
  none?: number;
  needs_review?: number;
}

export interface DocumentSummary {
  doc_id: string;
  title: string | null;
  authors: string | null;
  year_period: string | null;
  source_type: string | null;
  institution: string | null;
  corpus_category: string | null;
  referenced_period: string | null;
  source_file: string;
  page_count: number;
  printed_page_summary: PrintedSummary | null;
  has_pdf: boolean;
  created_at: string;
  updated_at: string;
}

export interface PageToReview {
  pdf_page: number;
  printed_page: string | null;
  confidence: Confidence;
  raw: string | null;
}

export interface DocumentDetail extends DocumentSummary {
  chunk_count: number;
  pages_to_review: PageToReview[];
}

export interface DocumentsResponse {
  count: number;
  documents: DocumentSummary[];
}

export interface PdfLink {
  doc_id: string;
  filename: string;
  url: string;
  expires_in: number;
  expires_at: string;
}

export type VerdictCode = "match" | "partial" | "not_found";

export interface QuoteMatch {
  doc_id: string;
  title: string | null;
  source_file: string;
  /** 0–100, con un decimal. */
  similarity: number;
  verdict: string;
  verdict_code: VerdictCode;
  page_label: string;
  pages: PageInfo[];
  passage: string;
}

export interface VerifyResponse {
  doc_ids: string[] | null;
  similarity: number;
  verdict: string;
  verdict_code: VerdictCode;
  pieces: number;
  uses_synonyms: false;
  matches: QuoteMatch[];
  closest: QuoteMatch | null;
}

// --- Evidencias (Paso 4, tarea 6) -----------------------------------------------------------

export interface TheoryCode {
  code: string;
  category: string | null;
  operational_definition: string | null;
  minimum_evidence: string | null;
  code_when: string | null;
  do_not_code_when: string | null;
  error_prohibition: string | null;
  allowed_statuses: string | null;
}

export interface EvidenceStatusLabel {
  code: string;
  label: string;
  parent_code: string | null;
}

export interface Lists {
  evidence_status: string[];
  primary_source_consulted: string[];
  verification_status: string[];
  support_strength: string[];
  hypotheses: { code: string; label: string | null }[];
  epistemic_risks: string[];
  theory_codes: TheoryCode[];
  evidence_statuses: EvidenceStatusLabel[];
  fields: Record<string, string>;
}

/** Campos que elige el investigador (al guardar y al editar), con el nombre de la API. */
export interface EvidenceFields {
  registered_on: string;
  evidence_status: string;
  primary_source_consulted: string;
  claim: string;
  theory_code: string;
  hypothesis: string;
  contrast_doc_id: string;
  verification_status: string;
  support_strength: string;
  epistemic_risk: string;
  locator: string;
  notes: string;
}

export type FieldName = keyof EvidenceFields;

export interface HistoryEntry {
  action: "saved" | "edited" | "discarded" | "restored";
  username: string | null;
  at: string;
  detail: string | null;
}

export interface Evidence {
  evid_id: string;
  doc_id: string;
  title: string | null;
  source_file: string;
  registered_on: string;
  evidence_status: string | null;
  primary_source_consulted: string | null;
  quote: string;
  page_locator: string | null;
  claim: string | null;
  theory_code: string | null;
  hypothesis: string | null;
  contrast_doc_id: string | null;
  verification_status: string;
  support_strength: string | null;
  epistemic_risk: string | null;
  locator: string | null;
  notes: string | null;
  pdf_page_start: number | null;
  pdf_page_end: number | null;
  pages: PageInfo[];
  pages_are_sure: boolean;
  has_chunk: boolean;
  exported_at: string | null;
  discarded: boolean;
  discarded_at: string | null;
  discard_reason: string | null;
  created_at: string;
  updated_at: string;
  verifier_passage: string | null;
  verifier_similarity: number | null;
  /** Solo si al guardarla alguna página tenía «OCR por verificar» (viene con el detalle). */
  ocr_review_pages?: number[];
  history?: HistoryEntry[];
}

export interface EvidenceResult {
  evidence: Evidence;
  warnings: string[];
  changed: string[];
  similarity: number | null;
}

export interface EvidencesResponse {
  count: number;
  include_discarded: boolean;
  evidences: Evidence[];
}

export interface Located {
  doc_id: string;
  chunk_index: number;
  excerpt: string;
  start: number;
  end: number;
  page_label: string;
  pages: PageInfo[];
  pages_are_sure: boolean;
  exact_pages: boolean;
  warnings: string[];
}

/** De dónde sale la evidencia: un fragmento de la búsqueda o una aparición del verificador. */
export type EvidenceSource = { kind: "chunk"; hit: Hit } | { kind: "quote"; quote: string; match: QuoteMatch };

// --- Buscar fuentes en internet (CLAUDE.md §17) ---------------------------------------------------

export type AcademicSourceId = "openalex" | "worldbank" | "eric" | "lareferencia";
// Búsqueda web (§21): un grupo de sitios por consulta a Tavily (o a Brave si se acaba su cupo).
export type WebGroupId = "web_gov" | "web_org" | "web_press";
export type SourceId = AcademicSourceId | WebGroupId;
// «not_stated»: la fuente no dice nada del acceso (§18); nunca se muestra como «Gratis».
export type AccessCode = "free" | "legal_free_copy" | "no_known_free_copy" | "not_stated" | "paid";
// Banco Mundial: grupo de tipo de documento de cada resultado y qué tipos se piden (propuesta aprobada el 27 dic. 2026).
export type DocGroup = "study" | "project_evaluation" | "project_admin" | "other";
export type WorldBankScope = "all" | "studies" | "studies_evaluations";

export interface SourceStatus {
  source: SourceId;
  name: string;
  // blocked: rechazó al programa (no se esquiva); disabled: apagada o sin configurar; quota: sin búsquedas web este mes
  status: "ok" | "error" | "blocked" | "disabled" | "quota";
  total: number | null;
  returned: number;
  message: string | null;
  languages?: LanguageStatus[]; // estado de cada versión buscada (español e inglés, §19)
  provider?: "tavily" | "brave" | null; // búsqueda web: buscador que respondió
}

// Español e inglés a la vez (CLAUDE.md §19).
export type SearchLanguage = "es" | "en";

export interface LanguageStatus {
  language: SearchLanguage;
  query: string;
  status: "ok" | "error" | "blocked" | "quota";
  total: number | null;
  returned: number;
  message: string | null;
}

/** La versión en inglés: del glosario o corregida por el investigador. */
export interface EnglishBlock {
  query: string;
  origin: "glossary" | "edited";
  searched: boolean;
  proposed: { written: string; term_es: string; term_en: string }[]; // traducciones propuestas, por revisar
  dropped: string[]; // palabras que no están en el glosario
  kept: string[]; // nombres propios y siglas que se dejaron igual
  notices: string[];
}

// Posible duplicado (CLAUDE.md §17): nada se une ni se esconde; el investigador decide.
export interface DuplicateMark {
  of: number;
  reason: "same_doi" | "same_title_year" | "same_title" | "other_version" | "similar_title" | "title_prefix";
  label: string;
}

/** Otra copia abierta del mismo trabajo, por si el enlace principal no abre. */
export interface SourceCopy {
  url: string;
  host: string;
  name: string | null;
  version: string | null;
}

export interface SourceResult {
  number: number;
  source: SourceId;
  source_name: string;
  source_id: string;
  title: string | null;
  authors: string[];
  more_authors: number;
  year: number | null;
  venue: string | null;
  doc_type: string | null;
  language: string | null;
  doi: string | null;
  doi_url: string | null;
  access: AccessCode;
  access_label: string;
  url: string | null;
  free_url: string | null;
  in_library: string[];
  duplicate: DuplicateMark | null;
  doc_group: DocGroup | null; // solo el Banco Mundial
  doc_group_label: string | null;
  other_copies: SourceCopy[];
  publisher_url: string | null; // página de la editorial, si la fuente la da aparte (ERIC)
  found_with: SearchLanguage[]; // con qué versión de la búsqueda se encontró
  snippet?: string | null; // búsqueda web: fragmento corto de la página (nunca el texto completo)
  published?: string | null; // búsqueda web: fecha «AAAA-MM-DD», si el buscador la da
}

/** Buscar a mano en el navegador: la CEPAL siempre, LA Referencia si está bloqueada o desactivada (§18). */
export interface ManualLink {
  key: string;
  label: string;
  url: string;
}

export interface SourcesResponse {
  query: string;
  sources: SourceStatus[];
  results: SourceResult[];
  worldbank_scope: WorldBankScope;
  possible_duplicates: number;
  manual_links: ManualLink[];
  english: EnglishBlock;
  notes: string[];
  attribution: string;
  web?: WebBlock;
}

/** Cuántas búsquedas web quedan en el mes: según Tavily o contadas por el sistema (§21). */
export interface WebUsage {
  provider: "tavily";
  origin: "tavily" | "system";
  used: number;
  limit: number;
  remaining_credits: number;
  credits_per_search: number;
  remaining_searches: number;
  month: string; // «AAAA-MM»
  resets_on: string; // «AAAA-MM-01»
}

export interface WebBlock {
  configured: boolean;
  asked: boolean;
  english: boolean;
  provider: "tavily" | "brave" | null;
  quota_exhausted: boolean;
  notice: string | null;
  usage: WebUsage | null;
  privacy: string;
}

export interface WebSite {
  domain: string;
  name: string;
  priority: boolean; // en la lista prioritaria del cliente
}

export interface WebInfo {
  configured: boolean;
  brave: boolean;
  groups: { key: WebGroupId; label: string; sites: WebSite[] }[];
  usage: WebUsage | null;
  privacy: string;
}

// --- Vocabulario: glosario español–inglés y sinónimos históricos (CLAUDE.md §19) ----------------------

export type VocabularyStatus = "proposed" | "confirmed";

export interface GlossaryEntry {
  id: number;
  term_es: string;
  term_en: string;
  note: string | null;
  status: VocabularyStatus;
  origin: "seed" | "user";
  confirmed_at: string | null;
  confirmed_by: string | null;
  edited_at: string | null;
  deleted_at: string | null;
  deleted_by: string | null;
  created_at: string;
}

export interface GlossaryResponse {
  count: number;
  proposed: number;
  include_deleted: boolean;
  entries: GlossaryEntry[];
}

export interface SynonymTerm {
  id: number;
  group_id: number;
  term: string;
  period: string | null;
  note: string | null;
  status: VocabularyStatus;
  created_at: string;
  deleted_at: string | null;
  deleted_by: string | null;
}

export interface SynonymGroup {
  id: number;
  label: string;
  note: string | null;
  terms: SynonymTerm[];
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  deleted_by: string | null;
}

export interface SynonymsResponse {
  count: number;
  include_deleted: boolean;
  groups: SynonymGroup[];
}

// --- Exportar a mi matriz (Paso 5) ---------------------------------------------------------

export interface ExportSnapshot {
  evidences: { evid_id: string; updated_at: string }[];
  documents: { doc_id: string; updated_at: string }[];
}

export interface ExportDocument {
  doc_id: string;
  title: string | null;
  source_file: string;
  authors: string | null;
  year_period: string | null;
  updated_at: string;
}

export interface ExportDiscarded {
  evid_id: string;
  doc_id: string;
  discarded_at: string;
  discard_reason: string | null;
  exported_at: string;
}

export interface ExportSummary {
  documents: ExportDocument[];
  new: Evidence[];
  changed: Evidence[];
  discarded: ExportDiscarded[];
  warnings: string[];
  rows: { sheet09_last: number; sheet09_limit: number; sheet01_last: number; sheet01_limit: number };
  snapshot: ExportSnapshot;
}

export interface ExportConfirmResult {
  evidences: string[];
  documents: string[];
  skipped: string[];
  warnings: string[];
}

export interface ExportAckResult {
  acknowledged: string[];
  skipped: string[];
  warnings: string[];
}
