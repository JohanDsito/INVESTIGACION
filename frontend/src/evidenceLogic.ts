// Lógica del formulario de evidencias, sin React (Paso 4, tarea 6).
import type { Evidence, EvidenceFields, EvidenceStatusLabel, FieldName, HistoryEntry, Lists } from "./types";

/** Campos que elige el investigador, en el orden de la hoja 09. */
export const FIELD_ORDER: FieldName[] = [
  "registered_on",
  "evidence_status",
  "primary_source_consulted",
  "claim",
  "theory_code",
  "hypothesis",
  "contrast_doc_id",
  "verification_status",
  "support_strength",
  "epistemic_risk",
  "locator",
  "notes",
];

export const EMPTY_FIELDS: EvidenceFields = {
  registered_on: "",
  evidence_status: "",
  primary_source_consulted: "",
  claim: "",
  theory_code: "",
  hypothesis: "",
  contrast_doc_id: "",
  verification_status: "",
  support_strength: "",
  epistemic_risk: "",
  locator: "",
  notes: "",
};

/** «ED · Evidencia documental directa» con el nombre de la hoja 00; solo el código si no está. */
export function statusLabel(code: string, lists: Lists): string {
  const found = lists.evidence_statuses.find((s) => s.code === code && s.parent_code === null);
  return found ? `${code} · ${found.label}` : code;
}

/** Subtipos de un estatuto (EC-T, EC-X…): información del manual, no valores de la lista. */
export function subtypesOf(code: string, lists: Lists): EvidenceStatusLabel[] {
  return lists.evidence_statuses.filter((s) => s.parent_code === code);
}

/** Lo marcado en el fragmento, sin los espacios de los bordes, con su posición en el texto. */
export function selectedExcerpt(text: string, from: number, to: number): { excerpt: string; start: number } | null {
  const [a, b] = from <= to ? [from, to] : [to, from];
  const raw = text.slice(a, b);
  const excerpt = raw.trim();
  if (!excerpt) return null;
  return { excerpt, start: a + (raw.length - raw.trimStart().length) };
}

/** Al guardar: solo los campos llenos, sin espacios de sobra. */
export function fieldsToSave(values: EvidenceFields): Partial<Record<FieldName, string>> {
  const out: Partial<Record<FieldName, string>> = {};
  for (const name of FIELD_ORDER) {
    const value = values[name].trim();
    if (value) out[name] = value;
  }
  return out;
}

export function fieldsFromEvidence(e: Evidence): EvidenceFields {
  const out = { ...EMPTY_FIELDS };
  for (const name of FIELD_ORDER) out[name] = e[name] ?? "";
  return out;
}

/** Al editar: solo lo que cambió; un campo vaciado se manda como null. */
export function changedFields(original: EvidenceFields, values: EvidenceFields): Partial<Record<FieldName, string | null>> {
  const out: Partial<Record<FieldName, string | null>> = {};
  for (const name of FIELD_ORDER) {
    const before = original[name].trim();
    const after = values[name].trim();
    if (before !== after) out[name] = after === "" ? null : after;
  }
  return out;
}

export function fieldLabel(name: string, lists: Lists | null): string {
  return lists?.fields[name] ?? name;
}

export function historyText(entry: HistoryEntry, lists: Lists | null): string {
  switch (entry.action) {
    case "saved":
      // El servidor solo pone detalle si se guardó desde una página con OCR por verificar.
      return entry.detail ?? "Guardada";
    case "edited": {
      const names = (entry.detail ?? "").split(",").map((n) => n.trim()).filter(Boolean);
      return names.length ? `Editada: ${names.map((n) => fieldLabel(n, lists)).join(", ")}` : "Editada";
    }
    case "discarded":
      return entry.detail ? `Descartada. Motivo: ${entry.detail}` : "Descartada";
    case "restored":
      return entry.detail ? `Restaurada. Nota: ${entry.detail}` : "Restaurada";
  }
}

/** Fecha y hora de Colombia, como en la fecha de registro. */
export function bogotaTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("es-CO", { timeZone: "America/Bogota", dateStyle: "short", timeStyle: "short" });
}
