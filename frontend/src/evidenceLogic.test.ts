import { describe, expect, it } from "vitest";
import { evidence, lists } from "./fixtures";
import {
  EMPTY_FIELDS,
  changedFields,
  fieldsFromEvidence,
  fieldsToSave,
  historyText,
  selectedExcerpt,
  statusLabel,
  subtypesOf,
} from "./evidenceLogic";

describe("nombres de los estatutos", () => {
  it("muestra el código y el nombre de la hoja 00, o solo el código si no está cargado", () => {
    const l = lists();
    expect(statusLabel("ED", l)).toBe("ED · Estatuto de prueba ED");
    expect(statusLabel("NA", l)).toBe("NA");
    expect(statusLabel("ED", lists({ evidence_statuses: [] }))).toBe("ED");
  });

  it("da los subtipos de un estatuto, que no son valores de la lista", () => {
    expect(subtypesOf("EC", lists())).toEqual([{ code: "EC-T", label: "Subtipo de prueba", parent_code: "EC" }]);
    expect(subtypesOf("ED", lists())).toEqual([]);
  });
});

describe("trozo marcado en el fragmento", () => {
  const text = "El campo es un espacio de posiciones.";

  it("toma lo marcado sin los espacios de los bordes y con su posición", () => {
    expect(selectedExcerpt(text, 11, 37)).toEqual({ excerpt: "un espacio de posiciones.", start: 12 });
    expect(selectedExcerpt(text, 12, 36)).toEqual({ excerpt: "un espacio de posiciones", start: 12 });
  });

  it("no da nada si no hay marca o solo hay espacios", () => {
    expect(selectedExcerpt(text, 5, 5)).toBeNull();
    expect(selectedExcerpt(text, 8, 9)).toBeNull();
  });

  it("acepta la marca hecha al revés", () => {
    expect(selectedExcerpt(text, 36, 12)).toEqual({ excerpt: "un espacio de posiciones", start: 12 });
  });
});

describe("campos que se envían", () => {
  it("al guardar, solo los llenos y sin espacios de sobra", () => {
    expect(fieldsToSave({ ...EMPTY_FIELDS, claim: "  Afirmación ", theory_code: "TST", notes: "   " })).toEqual({
      claim: "Afirmación",
      theory_code: "TST",
    });
    expect(fieldsToSave(EMPTY_FIELDS)).toEqual({});
  });

  it("al editar, solo los que cambiaron; vaciar uno manda null", () => {
    const original = fieldsFromEvidence(evidence());
    expect(original.claim).toBe("El campo se define por relaciones.");
    expect(original.contrast_doc_id).toBe("");
    expect(changedFields(original, { ...original })).toEqual({});
    expect(changedFields(original, { ...original, claim: "", notes: "Nota", hypothesis: "HP-02" })).toEqual({
      claim: null,
      notes: "Nota",
      hypothesis: "HP-02",
    });
    expect(changedFields(original, { ...original, claim: " El campo se define por relaciones. " })).toEqual({});
  });
});

describe("historial", () => {
  it("dice qué pasó con el nombre de los campos de la hoja 09", () => {
    const l = lists();
    expect(historyText({ action: "saved", username: "inv", at: "", detail: null }, l)).toBe("Guardada");
    const ocrNote = "Guardada desde una página con OCR por verificar (PDF 96)";
    expect(historyText({ action: "saved", username: "inv", at: "", detail: ocrNote }, l)).toBe(ocrNote);
    expect(historyText({ action: "edited", username: "inv", at: "", detail: "notes, claim" }, l)).toBe(
      "Editada: Observaciones, Afirmación que sustenta u objeta",
    );
    expect(historyText({ action: "discarded", username: "inv", at: "", detail: "duplicada" }, l)).toBe(
      "Descartada. Motivo: duplicada",
    );
    expect(historyText({ action: "restored", username: "inv", at: "", detail: null }, l)).toBe("Restaurada");
    expect(historyText({ action: "restored", username: "inv", at: "", detail: "era válida" }, l)).toBe(
      "Restaurada. Nota: era válida",
    );
  });
});
