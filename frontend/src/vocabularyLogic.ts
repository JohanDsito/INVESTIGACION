// Pestaña «Vocabulario» (CLAUDE.md §19): filtro del glosario, términos de un grupo y campos cambiados.
import type { GlossaryEntry } from "./types";

/** Sin tildes, en minúsculas y con espacios simples, como `f_norm_term` en la base. */
export function normText(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().split(/\s+/).filter(Boolean).join(" ");
}

/** El par contiene el filtro en español, en inglés o en la nota (sin tildes ni mayúsculas). */
export function entryMatches(e: Pick<GlossaryEntry, "term_es" | "term_en" | "note">, filter: string): boolean {
  const f = normText(filter);
  if (!f) return true;
  return [e.term_es, e.term_en, e.note ?? ""].some((s) => normText(s).includes(f));
}

/** «calidad de la educación» → «education quality», con comillas latinas. */
export function pairText(e: Pick<GlossaryEntry, "term_es" | "term_en">): string {
  return `«${e.term_es}» → «${e.term_en}»`;
}

/** Un término por línea; sin vacíos ni repetidos (sin tildes ni mayúsculas, como la base). */
export function parseTerms(text: string): string[] {
  const seen = new Set<string>();
  const terms: string[] = [];
  for (const line of text.split(/\r?\n/)) {
    const term = line.split(/\s+/).filter(Boolean).join(" ");
    const key = normText(term);
    if (term && !seen.has(key)) {
      seen.add(key);
      terms.push(term);
    }
  }
  return terms;
}

/** Los campos que cambiaron, ya recortados; un campo vacío vale nulo. */
export function changedFields(before: Record<string, string | null>, after: Record<string, string>): Record<string, string | null> {
  const changes: Record<string, string | null> = {};
  for (const [key, raw] of Object.entries(after)) {
    const value = raw.trim() || null;
    if (value !== (before[key] ?? null)) changes[key] = value;
  }
  return changes;
}
