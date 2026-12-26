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
  hits: Hit[];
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
