import { describe, expect, it } from "vitest";
import { hit, INFERRED_PAGE, NO_PAGE, page } from "./fixtures";
import {
  appendHits,
  confidenceText,
  MAX_RESULTS,
  nextLimit,
  ocrReviewPages,
  pagesAreSure,
  pdfPageFor,
  searchPath,
  splitHighlights,
  withPdfPage,
} from "./logic";

describe("resaltado", () => {
  it("parte el texto en tramos marcados y sin marcar", () => {
    expect(splitHighlights("el campo y el capital", [[3, 8], [14, 21]])).toEqual([
      { text: "el ", mark: false },
      { text: "campo", mark: true },
      { text: " y el ", mark: false },
      { text: "capital", mark: true },
    ]);
  });

  it("une tramos solapados o seguidos y acepta tramos desordenados", () => {
    expect(splitHighlights("abcdefgh", [[4, 6], [1, 3], [2, 5]])).toEqual([
      { text: "a", mark: false },
      { text: "bcdef", mark: true },
      { text: "gh", mark: false },
    ]);
  });

  it("ignora tramos vacíos o fuera del texto, sin perder letras", () => {
    const parts = splitHighlights("hola", [[2, 2], [-3, 1], [3, 99], [7, 9]]);
    expect(parts).toEqual([
      { text: "h", mark: true },
      { text: "ol", mark: false },
      { text: "a", mark: true },
    ]);
    expect(parts.map((p) => p.text).join("")).toBe("hola");
  });

  it("sin tramos devuelve el texto entero", () => {
    expect(splitHighlights("texto", [])).toEqual([{ text: "texto", mark: false }]);
    expect(splitHighlights("", [[0, 1]])).toEqual([]);
  });
});

describe("confianza de la página", () => {
  it("solo es segura si todas las páginas lo son", () => {
    expect(pagesAreSure([page()])).toBe(true);
    expect(pagesAreSure([page(), INFERRED_PAGE])).toBe(false);
    expect(pagesAreSure([NO_PAGE])).toBe(false);
  });

  it("una lista vacía nunca es segura", () => {
    expect(pagesAreSure([])).toBe(false);
  });

  it("una página inferida o manual con is_sure falso no se vuelve segura por su confianza", () => {
    expect(pagesAreSure([page({ confidence: "high", is_sure: false })])).toBe(false);
  });

  it("nombra cada confianza en español", () => {
    expect(confidenceText("high")).toBe("alta");
    expect(confidenceText("inferred")).toBe("inferida");
    expect(confidenceText("manual")).toBe("ajuste manual");
    expect(confidenceText("none")).toBe("sin número");
  });
});

describe("abrir el PDF en la página", () => {
  it("el fragmento con «p. 44» de Respuestas abre en #page=40 (la página del PDF, no la impresa)", () => {
    const h = hit();
    expect(h.page_label).toBe("p. 44");
    expect(pdfPageFor(h)).toBe(40);
    expect(withPdfPage("https://b2.example/docs/abc/original.pdf?X-Amz-Signature=f1", pdfPageFor(h))).toBe(
      "https://b2.example/docs/abc/original.pdf?X-Amz-Signature=f1#page=40",
    );
  });

  it("usa la página de la coincidencia antes que la primera del fragmento", () => {
    const h = hit({ match_pages: [INFERRED_PAGE], pages: [page(), INFERRED_PAGE] });
    expect(pdfPageFor(h)).toBe(41);
  });

  it("sin páginas de la coincidencia, la primera del fragmento", () => {
    expect(pdfPageFor(hit({ match_pages: [], pages: [NO_PAGE] }))).toBe(12);
    expect(pdfPageFor(hit({ match_pages: [], pages: [] }))).toBeNull();
  });

  it("cambia un #page que ya tuviera el enlace y no toca la firma", () => {
    expect(withPdfPage("https://x/a.pdf?sig=1#page=3", 7)).toBe("https://x/a.pdf?sig=1#page=7");
  });

  it("sin página válida abre el documento al principio", () => {
    expect(withPdfPage("https://x/a.pdf?sig=1", null)).toBe("https://x/a.pdf?sig=1");
    expect(withPdfPage("https://x/a.pdf?sig=1#z", 0)).toBe("https://x/a.pdf?sig=1");
    expect(withPdfPage("https://x/a.pdf", 2.5)).toBe("https://x/a.pdf");
  });
});

describe("parámetros de la búsqueda", () => {
  it("lleva la consulta codificada y las opciones por defecto", () => {
    expect(searchPath({ q: '"capital cultural" -habitus', docs: [], limit: 20, synonyms: true, approximate: true })).toBe(
      "/search?q=%22capital+cultural%22+-habitus&limit=20&synonyms=true&approximate=true",
    );
  });

  it("repite doc por cada documento y apaga sinónimos y aproximada", () => {
    expect(searchPath({ q: "campo", docs: ["DOC-001", "DOC-064"], limit: 40, synonyms: false, approximate: false })).toBe(
      "/search?q=campo&limit=40&synonyms=false&approximate=false&doc=DOC-001&doc=DOC-064",
    );
  });

  it("pide la aproximada completa solo cuando se indica", () => {
    expect(
      searchPath({ q: "campo", docs: ["DOC-901"], limit: 20, synonyms: true, approximate: true, approximateFull: true }),
    ).toBe("/search?q=campo&limit=20&synonyms=true&approximate=true&approximate_full=true&doc=DOC-901");
  });
});

describe("mostrar más", () => {
  it("pide 20 más cada vez, hasta 200", () => {
    expect(nextLimit(20)).toBe(40);
    expect(nextLimit(180)).toBe(200);
    expect(nextLimit(190)).toBe(MAX_RESULTS);
    expect(nextLimit(200)).toBeNull();
  });

  it("agrega los nuevos debajo sin mover ni cambiar los anteriores", () => {
    const a = hit({ ref: "A" });
    const b = hit({ ref: "B" });
    const c = hit({ ref: "C" });
    const d = hit({ ref: "D" });
    const shown = [a, b];
    const merged = appendHits(shown, [a, b, c, d]);
    expect(merged.map((h) => h.ref)).toEqual(["A", "B", "C", "D"]);
    expect(merged[0]).toBe(a);
    expect(merged[1]).toBe(b);
  });

  it("si la respuesta nueva cambió el orden, los mostrados siguen en su sitio y no se repiten", () => {
    const shown = [hit({ ref: "A" }), hit({ ref: "B" })];
    const merged = appendHits(shown, [hit({ ref: "B" }), hit({ ref: "C" }), hit({ ref: "A" })]);
    expect(merged.map((h) => h.ref)).toEqual(["A", "B", "C"]);
  });
});

describe("OCR por verificar", () => {
  it("da las páginas del PDF cuyo OCR dejó líneas sin leer", () => {
    expect(ocrReviewPages([page(), page({ pdf_page: 41, ocr_review: true }), page({ pdf_page: 42, ocr_review: true })])).toEqual([41, 42]);
  });

  it("sin la marca (o sin el campo, como en las evidencias guardadas) no da ninguna", () => {
    expect(ocrReviewPages([page(), page({ ocr_review: false })])).toEqual([]);
  });
});
