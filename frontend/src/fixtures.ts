// Datos de prueba con la forma exacta de la API. Textos inventados: el repositorio no guarda
// texto de los libros. Las páginas imitan el caso verificado de Respuestas (PDF 40 = p. 44).
import type {
  DocumentDetail,
  DocumentSummary,
  Evidence,
  EvidenceResult,
  Hit,
  Lists,
  Located,
  PageInfo,
  QuoteMatch,
  SearchResponse,
  VerifyResponse,
} from "./types";

export function page(overrides: Partial<PageInfo> = {}): PageInfo {
  return {
    pdf_page: 40,
    printed_page: "44",
    confidence: "high",
    needs_review: false,
    raw: "44",
    is_sure: true,
    label: "p. 44",
    ...overrides,
  };
}

export const INFERRED_PAGE = page({
  pdf_page: 41,
  printed_page: "45",
  confidence: "inferred",
  needs_review: true,
  raw: "4 5",
  is_sure: false,
  label: "p. 45 (inferida; se leyó «4 5») · por verificar",
});

export const NO_PAGE = page({
  pdf_page: 12,
  printed_page: null,
  confidence: "none",
  needs_review: true,
  raw: null,
  is_sure: false,
  label: "sin página impresa (PDF 12) · por verificar",
});

export function hit(overrides: Partial<Hit> = {}): Hit {
  return {
    ref: "DOC-901-00120",
    doc_id: "DOC-901",
    title: "Respuestas",
    source_file: "respuestas.pdf",
    chunk_index: 120,
    source: "exact",
    source_label: "coincidencia exacta",
    score: 3.21,
    similarity: null,
    page_label: "p. 44",
    match_pages: [page()],
    pages: [page(), INFERRED_PAGE],
    text: "El campo es un espacio de posiciones y el capital define cada posición.",
    highlights: [
      [3, 8],
      [63, 71],
    ],
    ...overrides,
  };
}

export function searchResponse(overrides: Partial<SearchResponse> = {}): SearchResponse {
  return {
    query: "campo",
    doc_ids: null,
    warnings: [],
    notes: [],
    synonyms: true,
    approximate: true,
    ranked: true,
    order: "relevance",
    order_label: "por relevancia",
    total: 1,
    total_is_upper_bound: false,
    approximate_status: "not_needed",
    approximate_total: null,
    doc_counts: [],
    hits: [hit()],
    ...overrides,
  };
}

export function documentSummary(overrides: Partial<DocumentSummary> = {}): DocumentSummary {
  return {
    doc_id: "DOC-901",
    title: "Respuestas. Por una antropología reflexiva",
    authors: "Bourdieu y Wacquant",
    year_period: "1995",
    source_type: "Libro",
    institution: null,
    corpus_category: null,
    referenced_period: null,
    source_file: "respuestas.pdf",
    page_count: 176,
    printed_page_summary: { high: 150, inferred: 20, manual: 0, none: 6, needs_review: 9 },
    has_pdf: true,
    created_at: "2026-12-20T10:00:00+00:00",
    updated_at: "2026-12-20T10:00:00+00:00",
    ...overrides,
  };
}

export function documentDetail(overrides: Partial<DocumentDetail> = {}): DocumentDetail {
  return {
    ...documentSummary(),
    chunk_count: 769,
    pages_to_review: [
      { pdf_page: 12, printed_page: null, confidence: "none", raw: null },
      { pdf_page: 41, printed_page: "45", confidence: "inferred", raw: "4 5" },
    ],
    ...overrides,
  };
}

export function quoteMatch(overrides: Partial<QuoteMatch> = {}): QuoteMatch {
  return {
    doc_id: "DOC-901",
    title: "Respuestas",
    source_file: "respuestas.pdf",
    similarity: 99.6,
    verdict: "coincide",
    verdict_code: "match",
    page_label: "p. 44",
    pages: [page()],
    passage: "el campo es un espacio de posiciones",
    ...overrides,
  };
}

export function verifyResponse(overrides: Partial<VerifyResponse> = {}): VerifyResponse {
  return {
    doc_ids: null,
    similarity: 99.6,
    verdict: "coincide",
    verdict_code: "match",
    pieces: 1,
    uses_synonyms: false,
    matches: [quoteMatch()],
    closest: null,
    ...overrides,
  };
}

// Listas con la forma de GET /lists. Códigos, nombres y riesgos inventados: los reales son
// material del cliente y no están en el repositorio.
export function lists(overrides: Partial<Lists> = {}): Lists {
  return {
    evidence_status: ["ED", "ES", "EC", "IR", "HP", "EN", "NA"],
    primary_source_consulted: ["No", "Parcial", "Sí"],
    verification_status: ["Pendiente", "Verificada", "Contrastada", "Refutada", "Requiere fuente primaria"],
    support_strength: ["E1 — Directa", "E2 — Convergente", "E3 — Inferencia relacional", "E4 — Hipótesis abierta"],
    hypotheses: ["HP-G", "HP-01", "HP-02"].map((code) => ({ code, label: null })),
    epistemic_risks: ["Riesgo de prueba A", "Riesgo de prueba B"],
    theory_codes: [
      {
        code: "TST",
        category: "Categoría de prueba",
        operational_definition: "Definición de prueba",
        minimum_evidence: "Evidencia mínima de prueba",
        code_when: "Codificar TST cuando…",
        do_not_code_when: "No codificar TST cuando…",
        error_prohibition: null,
        allowed_statuses: "ED, ES",
      },
      {
        code: "PRB",
        category: "Otra categoría",
        operational_definition: null,
        minimum_evidence: "Mínimo de PRB",
        code_when: "Codificar PRB cuando…",
        do_not_code_when: "No codificar PRB cuando…",
        error_prohibition: null,
        allowed_statuses: null,
      },
    ],
    evidence_statuses: [
      { code: "ED", label: "Estatuto de prueba ED", parent_code: null },
      { code: "ES", label: "Estatuto de prueba ES", parent_code: null },
      { code: "EC", label: "Estatuto de prueba EC", parent_code: null },
      { code: "EC-T", label: "Subtipo de prueba", parent_code: "EC" },
    ],
    fields: {
      registered_on: "Fecha de registro",
      evidence_status: "Estatuto de evidencia",
      primary_source_consulted: "Fuente primaria consultada",
      claim: "Afirmación que sustenta u objeta",
      theory_code: "Código teórico relacionado",
      hypothesis: "Hipótesis relacionada",
      contrast_doc_id: "DOC_ID de contraste",
      verification_status: "Estatus de verificación",
      support_strength: "Fuerza de sustentación",
      epistemic_risk: "Riesgo epistemológico",
      locator: "Localizador / URL / archivo",
      notes: "Observaciones",
    },
    ...overrides,
  };
}

export function located(overrides: Partial<Located> = {}): Located {
  return {
    doc_id: "DOC-901",
    chunk_index: 120,
    excerpt: "un espacio de posiciones",
    start: 12,
    end: 36,
    page_label: "p. 44",
    pages: [page()],
    pages_are_sure: true,
    exact_pages: true,
    warnings: [],
    ...overrides,
  };
}

export function evidence(overrides: Partial<Evidence> = {}): Evidence {
  return {
    evid_id: "EVID-001",
    doc_id: "DOC-901",
    title: "Respuestas",
    source_file: "respuestas.pdf",
    registered_on: "2026-12-26",
    evidence_status: "ED",
    primary_source_consulted: "Sí",
    quote: "un espacio de posiciones",
    page_locator: "p. 44",
    claim: "El campo se define por relaciones.",
    theory_code: "TST",
    hypothesis: "HP-01",
    contrast_doc_id: null,
    verification_status: "Pendiente",
    support_strength: "E1 — Directa",
    epistemic_risk: null,
    locator: "respuestas.pdf, PDF p. 40",
    notes: null,
    pdf_page_start: 40,
    pdf_page_end: 40,
    pages: [page()],
    pages_are_sure: true,
    has_chunk: true,
    exported_at: null,
    discarded: false,
    discarded_at: null,
    discard_reason: null,
    created_at: "2026-12-26T15:30:00+00:00",
    updated_at: "2026-12-26T15:30:00+00:00",
    verifier_passage: null,
    verifier_similarity: null,
    ...overrides,
  };
}

export function evidenceResult(overrides: Partial<EvidenceResult> = {}): EvidenceResult {
  return { evidence: evidence(), warnings: [], changed: [], similarity: null, ...overrides };
}
