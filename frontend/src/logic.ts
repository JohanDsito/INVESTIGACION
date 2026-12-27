// Funciones puras de la interfaz: resaltado, página para abrir el PDF, confianza, parámetros de
// la búsqueda y "mostrar más". Sin React, para probarlas por separado.
import type { Confidence, DocumentSummary, Hit, PageInfo, VerdictCode } from "./types";

export const PAGE_SIZE = 20;
export const MAX_RESULTS = 200; // el máximo que acepta la API (MAX_LIMIT)

export interface Part {
  text: string;
  mark: boolean;
}

/** Parte ``text`` en tramos marcados y sin marcar. Los tramos se recortan al texto, se ordenan
 * y se unen si se solapan o se tocan; los vacíos se ignoran. Nunca se pierde ni repite una letra. */
export function splitHighlights(text: string, spans: ReadonlyArray<readonly [number, number]>): Part[] {
  if (!text) return [];
  const clean = spans
    .map(([a, b]) => [Math.max(0, a), Math.min(text.length, b)] as [number, number])
    .filter(([a, b]) => b > a)
    .sort((x, y) => x[0] - y[0]);
  const merged: Array<[number, number]> = [];
  for (const [a, b] of clean) {
    const last = merged[merged.length - 1];
    if (last && a <= last[1]) last[1] = Math.max(last[1], b);
    else merged.push([a, b]);
  }
  const parts: Part[] = [];
  let at = 0;
  for (const [a, b] of merged) {
    if (a > at) parts.push({ text: text.slice(at, a), mark: false });
    parts.push({ text: text.slice(a, b), mark: true });
    at = b;
  }
  if (at < text.length) parts.push({ text: text.slice(at), mark: false });
  return parts;
}

/** Verdadero solo si hay páginas y todas son seguras (``is_sure`` de la API). */
export function pagesAreSure(pages: readonly PageInfo[]): boolean {
  return pages.length > 0 && pages.every((p) => p.is_sure);
}

const CONFIDENCE_TEXT: Record<Confidence, string> = {
  high: "alta",
  inferred: "inferida",
  manual: "ajuste manual",
  none: "sin número",
};

export function confidenceText(confidence: Confidence): string {
  return CONFIDENCE_TEXT[confidence] ?? confidence;
}

const DOUBT_WORDS = /inferida|por verificar|sin página|no segura/i;

/** Texto de la marca de página: la etiqueta de la API y la página del PDF. Si la página no es
 * segura y la etiqueta no lo dice, se añade «no segura»: nunca una página dudosa sin decirlo. */
export function pageBadgeText(label: string, pages: readonly PageInfo[], pdfPage: number | null): string {
  let text = label;
  if (!pagesAreSure(pages) && !DOUBT_WORDS.test(text)) text += " · no segura";
  if (pdfPage !== null && !/PDF/.test(text)) text += ` · PDF ${pdfPage}`;
  return text;
}

/** Páginas del PDF cuyo OCR dejó líneas con tinta sin leer. */
export function ocrReviewPages(pages: readonly PageInfo[]): number[] {
  return pages.filter((p) => p.ocr_review === true).map((p) => p.pdf_page);
}

/** Página **del PDF** en la que abrir un resultado: la de la coincidencia, o la primera del
 * fragmento. Nunca la impresa (en Respuestas, la p. 44 impresa es la PDF 40). */
export function pdfPageFor(hit: Pick<Hit, "match_pages" | "pages">): number | null {
  return hit.match_pages[0]?.pdf_page ?? hit.pages[0]?.pdf_page ?? null;
}

/** El enlace firmado con ``#page=N`` (el visor del navegador abre en esa página). El fragmento no
 * viaja al servidor, así que no toca la firma. Sin página válida, el documento al principio. */
export function withPdfPage(url: string, pdfPage: number | null): string {
  const base = url.split("#")[0];
  if (pdfPage === null || !Number.isInteger(pdfPage) || pdfPage < 1) return base;
  return `${base}#page=${pdfPage}`;
}

export interface SearchOptions {
  q: string;
  docs: readonly string[];
  limit: number;
  synonyms: boolean;
  approximate: boolean;
  approximateFull?: boolean;
}

export function searchPath(o: SearchOptions): string {
  const params = new URLSearchParams();
  params.set("q", o.q);
  params.set("limit", String(o.limit));
  params.set("synonyms", String(o.synonyms));
  params.set("approximate", String(o.approximate));
  if (o.approximateFull) params.set("approximate_full", "true");
  for (const doc of o.docs) params.append("doc", doc);
  return `/search?${params.toString()}`;
}

/** Límite para "mostrar más": 20 más, hasta 200; ``null`` si ya se pidió el máximo. */
export function nextLimit(limit: number): number | null {
  if (limit >= MAX_RESULTS) return null;
  return Math.min(limit + PAGE_SIZE, MAX_RESULTS);
}

/** Los mostrados se quedan donde están (los mismos objetos); de la respuesta nueva solo se
 * agregan, debajo y en su orden, los que no se mostraban. */
export function appendHits(shown: readonly Hit[], incoming: readonly Hit[]): Hit[] {
  const seen = new Set(shown.map((h) => h.ref));
  return [...shown, ...incoming.filter((h) => !seen.has(h.ref))];
}

/** 8869 → «8.869», como en los mensajes de la API (Intl en español no agrupa cuatro cifras). */
export function thousands(n: number): string {
  return String(Math.trunc(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

export function plural(n: number, one: string, many: string): string {
  return `${thousands(n)} ${n === 1 ? one : many}`;
}

/** Parecido 0–100 con un decimal y coma: 93 → «93,0 %». */
export function percent(value: number): string {
  return `${value.toFixed(1).replace(".", ",")} %`;
}

const VERDICT_TEXT: Record<VerdictCode, string> = {
  match: "Coincide",
  partial: "Coincide en parte: revisar",
  not_found: "No encontrada: no verificada",
};

/** Los veredictos del verificador (``api.search.verify``), con mayúscula inicial. */
export function verdictText(code: VerdictCode): string {
  return VERDICT_TEXT[code];
}

/** Nombre que se muestra de un documento: su título, o el nombre del archivo si no lo tiene. */
export function documentName(doc: Pick<DocumentSummary, "title" | "source_file">): string {
  return doc.title?.trim() || doc.source_file;
}
