// Datos de prueba con la forma exacta de la API. Textos inventados: el repositorio no guarda
// texto de los libros. Las páginas imitan el caso verificado de Respuestas (PDF 40 = p. 44).
import type { DocumentDetail, DocumentSummary, Hit, PageInfo, QuoteMatch, SearchResponse, VerifyResponse } from "./types";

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
