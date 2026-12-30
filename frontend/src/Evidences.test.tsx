import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Evidences } from "./Evidences";
import { documentSummary, evidence, evidenceResult, INFERRED_PAGE, lists } from "./fixtures";
import type { OpenWindow } from "./openPdf";
import { fakeApi, json } from "./testing";
import type { Evidence } from "./types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const DOCS = [documentSummary(), documentSummary({ doc_id: "DOC-902", title: "El oficio de sociólogo" })];
const HISTORY = [
  { action: "saved", username: "investigador", at: "2026-12-26T15:30:00+00:00", detail: null },
  { action: "edited", username: "desarrollador", at: "2026-12-26T16:00:00+00:00", detail: "notes" },
];

function bodyOf(init: RequestInit | undefined) {
  return JSON.parse(String(init?.body ?? "{}"));
}

function listOf(...items: Evidence[]) {
  return json(200, { count: items.length, include_discarded: false, evidences: items });
}

function renderEvidences(api: Parameters<typeof Evidences>[0]["api"], extra: Partial<Parameters<typeof Evidences>[0]> = {}) {
  render(<Evidences api={api} lists={lists()} documents={DOCS} focus={null} reloadKey={0} {...extra} />);
}

describe("Mis evidencias: lista", () => {
  it("muestra las activas por defecto, cada una con su página y sus campos principales", async () => {
    const { api, calls } = fakeApi({
      "GET /evidences": () => listOf(evidence(), evidence({ evid_id: "EVID-002", pages: [INFERRED_PAGE], page_locator: INFERRED_PAGE.label, pages_are_sure: false })),
    });
    renderEvidences(api);
    const first = await screen.findByRole("button", { name: /EVID-001/ });
    expect(calls[0].url.searchParams.get("include_discarded")).toBeNull();
    expect(first.textContent).toContain("un espacio de posiciones");
    expect(first.textContent).toContain("ED · Estatuto de prueba ED");
    expect(first.textContent).toContain("TST");
    expect(first.textContent).toContain("Pendiente");
    expect(within(first).getByText("p. 44 · PDF 40").className).toContain("page-sure");
    const second = screen.getByRole("button", { name: /EVID-002/ });
    expect(within(second).getByText(/inferida/).className).toContain("page-unsure");
  });

  it("con la casilla pide también las descartadas, que lo dicen con su motivo", async () => {
    const { api, calls } = fakeApi({
      "GET /evidences": (url) =>
        url.searchParams.get("include_discarded") === "true"
          ? listOf(evidence(), evidence({ evid_id: "EVID-002", discarded: true, discard_reason: "duplicada" }))
          : listOf(evidence()),
    });
    renderEvidences(api);
    await screen.findByRole("button", { name: /EVID-001/ });
    await userEvent.click(screen.getByLabelText("Mostrar también las descartadas"));
    const discarded = await screen.findByRole("button", { name: /EVID-002/ });
    expect(discarded.textContent).toContain("Descartada: duplicada");
    expect(calls.at(-1)!.url.searchParams.get("include_discarded")).toBe("true");
  });

  it("filtra por documento", async () => {
    const { api, calls } = fakeApi({ "GET /evidences": () => listOf() });
    renderEvidences(api);
    await screen.findByText("Todavía no hay evidencias activas.");
    await userEvent.selectOptions(screen.getByLabelText("Documento"), "DOC-902");
    await vi.waitFor(() => expect(calls.at(-1)!.url.searchParams.get("doc")).toBe("DOC-902"));
    expect(await screen.findByText("No hay evidencias activas de este documento.")).toBeTruthy();
  });

  it("una lista vacía no dice que no hay evidencias si solo se ven las activas", async () => {
    const { api } = fakeApi({ "GET /evidences": () => listOf() });
    renderEvidences(api);
    await screen.findByText("Todavía no hay evidencias activas.");
    expect(screen.getByText(/Las descartadas no se muestran/)).toBeTruthy();
    await userEvent.click(screen.getByLabelText("Mostrar también las descartadas"));
    expect(await screen.findByText("Todavía no hay evidencias guardadas.")).toBeTruthy();
    expect(screen.queryByText(/Las descartadas no se muestran/)).toBeNull();
  });
});

describe("Mis evidencias: detalle", () => {
  it("muestra todos los campos de la hoja 09, el historial y abre el PDF en su página", async () => {
    const open = vi.fn<OpenWindow>(() => ({ opener: {}, closed: false, location: { href: "" }, close() {} }) as unknown as Window);
    const { api } = fakeApi({
      "GET /evidences": () => listOf(evidence()),
      "GET /evidences/EVID-001": () => json(200, { ...evidence(), history: HISTORY }),
      "GET /documents/DOC-901/pdf": () => json(200, { url: "https://almacen/doc.pdf?firma=1", expires_in: 300 }),
    });
    renderEvidences(api, { openWindow: open });
    await userEvent.click(await screen.findByRole("button", { name: /EVID-001/ }));
    const detail = await screen.findByRole("region", { name: "EVID-001" });
    for (const label of ["DOC_ID", "Fecha de registro", "Estatuto de evidencia", "Cita / extracto probatorio",
      "Página / párrafo", "Afirmación que sustenta u objeta", "Código teórico relacionado", "Estatus de verificación",
      "Localizador / URL / archivo", "Observaciones"]) {
      expect(within(detail).getByText(label)).toBeTruthy();
    }
    expect(within(detail).getByText("respuestas.pdf, PDF p. 40")).toBeTruthy();
    const history = within(detail).getByRole("list", { name: "Historial" });
    expect(history.textContent).toContain("Guardada");
    expect(history.textContent).toContain("investigador");
    expect(history.textContent).toContain("Editada: Observaciones");
    expect(history.textContent).toContain("desarrollador");
    await userEvent.click(within(detail).getByRole("button", { name: "Abrir PDF en esa página" }));
    await vi.waitFor(() => expect(open.mock.results[0].value.location.href).toMatch(/#page=40$/));
  });

  it("de una cita del verificador muestra la cita escrita y el pasaje real con su parecido", async () => {
    const fromQuote = evidence({ has_chunk: false, quote: "la cita que escribí", verifier_passage: "la cita que encontró", verifier_similarity: 93 });
    const { api } = fakeApi({
      "GET /evidences": () => listOf(fromQuote),
      "GET /evidences/EVID-001": () => json(200, { ...fromQuote, history: [] }),
    });
    renderEvidences(api);
    await userEvent.click(await screen.findByRole("button", { name: /EVID-001/ }));
    const detail = await screen.findByRole("region", { name: "EVID-001" });
    expect(within(detail).getByText("la cita que escribí")).toBeTruthy();
    expect(within(detail).getByText("la cita que encontró")).toBeTruthy();
    expect(within(detail).getByText(/Pasaje encontrado por el verificador · parecido 93,0 %/)).toBeTruthy();
  });

  it("abre directamente la evidencia recién guardada", async () => {
    const { api } = fakeApi({
      "GET /evidences": () => listOf(evidence()),
      "GET /evidences/EVID-001": () => json(200, { ...evidence(), history: [] }),
    });
    renderEvidences(api, { focus: "EVID-001" });
    expect(await screen.findByRole("region", { name: "EVID-001" })).toBeTruthy();
  });
});

describe("Mis evidencias: editar, descartar y restaurar", () => {
  function setup(extra: Record<string, Parameters<typeof fakeApi>[0][string]> = {}, item = evidence()) {
    return fakeApi({
      "GET /evidences": () => listOf(item),
      "GET /evidences/EVID-001": () => json(200, { ...item, history: [] }),
      ...extra,
    });
  }

  async function openDetail() {
    await userEvent.click(await screen.findByRole("button", { name: /EVID-001/ }));
    return screen.findByRole("region", { name: "EVID-001" });
  }

  it("editar no deja tocar cita, DOC_ID ni páginas y manda solo lo que cambió", async () => {
    let sent: unknown = null;
    const { api } = setup({
      "PATCH /evidences/EVID-001": (_u, init) => {
        sent = bodyOf(init);
        return json(200, evidenceResult({ evidence: evidence({ notes: "Nota nueva" }), changed: ["notes"],
          warnings: ["EVID-001 cambió después de exportarse: actualiza esa fila en tu matriz."] }));
      },
    });
    renderEvidences(api);
    const detail = await openDetail();
    await userEvent.click(within(detail).getByRole("button", { name: "Editar" }));
    const form = screen.getByRole("form", { name: "Editar EVID-001" });
    expect(within(form).queryByLabelText("Cita / extracto probatorio")).toBeNull(); // no es un campo editable
    expect(within(form).getByText("un espacio de posiciones")).toBeTruthy(); // se ve, solo para leer
    expect(within(form).getByText(/no se editan/)).toBeTruthy();
    await userEvent.type(within(form).getByLabelText("Observaciones"), "Nota nueva");
    await userEvent.click(within(form).getByRole("button", { name: "Guardar cambios" }));
    expect(sent).toEqual({ notes: "Nota nueva" });
    expect((await screen.findByRole("status")).textContent).toContain("cambió después de exportarse");
  });

  it("con el teclado, el foco no se pierde al abrir y cerrar los formularios", async () => {
    const { api } = setup({
      "PATCH /evidences/EVID-001": () => json(200, evidenceResult({ evidence: evidence({ notes: "x" }), changed: ["notes"] })),
    });
    renderEvidences(api);
    const detail = await openDetail();
    await userEvent.click(within(detail).getByRole("button", { name: "Editar" }));
    const form = screen.getByRole("form", { name: "Editar EVID-001" });
    expect(form.contains(document.activeElement)).toBe(true);
    await userEvent.click(within(form).getByRole("button", { name: "Cancelar" }));
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "EVID-001", level: 2 }));
    await userEvent.click(within(detail).getByRole("button", { name: "Editar" }));
    await userEvent.type(screen.getByLabelText("Observaciones"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await screen.findByRole("status");
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "EVID-001", level: 2 }));
    await userEvent.click(within(detail).getByRole("button", { name: "Descartar" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Motivo del descarte"));
  });

  it("en la edición, la verificación no puede quedar vacía", async () => {
    const { api } = setup();
    renderEvidences(api);
    const detail = await openDetail();
    await userEvent.click(within(detail).getByRole("button", { name: "Editar" }));
    const select = screen.getByLabelText("Estatus de verificación") as HTMLSelectElement;
    expect([...select.options].some((o) => o.value === "")).toBe(false);
  });

  it("descartar exige el motivo", async () => {
    let sent: unknown = null;
    const { api, calls } = setup({
      "POST /evidences/EVID-001/discard": (_u, init) => {
        sent = bodyOf(init);
        return json(200, evidenceResult({ evidence: evidence({ discarded: true, discard_reason: "duplicada" }) }));
      },
    });
    renderEvidences(api);
    const detail = await openDetail();
    await userEvent.click(within(detail).getByRole("button", { name: "Descartar" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirmar descarte" }));
    expect(screen.getByRole("alert").textContent).toContain("Escribe el motivo del descarte.");
    expect(calls.some((c) => c.url.pathname.endsWith("/discard"))).toBe(false);
    await userEvent.type(screen.getByLabelText("Motivo del descarte"), "duplicada");
    await userEvent.click(screen.getByRole("button", { name: "Confirmar descarte" }));
    expect(sent).toEqual({ reason: "duplicada" });
    expect(await screen.findByText(/Descartada: duplicada/)).toBeTruthy();
  });

  it("una descartada se restaura (nota opcional) y no se edita mientras esté descartada", async () => {
    let sent: unknown = null;
    const item = evidence({ discarded: true, discard_reason: "duplicada" });
    const { api } = setup({
      "POST /evidences/EVID-001/restore": (_u, init) => {
        sent = bodyOf(init);
        return json(200, evidenceResult({ evidence: evidence() }));
      },
    }, item);
    renderEvidences(api, {});
    await userEvent.click(screen.getByLabelText("Mostrar también las descartadas"));
    const detail = await openDetail();
    expect(within(detail).queryByRole("button", { name: "Editar" })).toBeNull();
    expect(within(detail).getByText(/Restáurala para editarla/)).toBeTruthy();
    await userEvent.click(within(detail).getByRole("button", { name: "Restaurar" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirmar restauración" }));
    expect(sent).toEqual({});
  });
});

describe("Mis evidencias: OCR por verificar", () => {
  const NOTE = "Guardada desde una página con OCR por verificar (PDF 96)";

  it("el detalle avisa si se guardó desde una página con OCR por verificar, también en el historial", async () => {
    const saved = { ...HISTORY[0], detail: NOTE };
    const { api } = fakeApi({
      "GET /evidences": () => listOf(evidence()),
      "GET /evidences/EVID-001": () => json(200, { ...evidence(), ocr_review_pages: [96], history: [saved] }),
    });
    renderEvidences(api);
    await userEvent.click(await screen.findByRole("button", { name: /EVID-001/ }));
    const detail = await screen.findByRole("region", { name: "EVID-001" });
    const note = within(detail).getByRole("note");
    expect(note.textContent).toContain(NOTE);
    expect(note.textContent).toContain("imagen");
    expect(note.className).toContain("ocr-review");
    expect(within(detail).getByRole("list", { name: "Historial" }).textContent).toContain(NOTE);
  });

  it("sin la marca, el detalle no dice nada de OCR", async () => {
    const { api } = fakeApi({
      "GET /evidences": () => listOf(evidence()),
      "GET /evidences/EVID-001": () => json(200, { ...evidence(), history: HISTORY }),
    });
    renderEvidences(api);
    await userEvent.click(await screen.findByRole("button", { name: /EVID-001/ }));
    const detail = await screen.findByRole("region", { name: "EVID-001" });
    expect(within(detail).queryByRole("note")).toBeNull();
    expect(detail.textContent).not.toContain("OCR");
  });
});

describe("Mis evidencias en pantalla estrecha", () => {
  it("al abrir una evidencia la lista y los filtros se ocultan; «Volver a la lista» los devuelve con el foco en ella", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("max-width"), media: query, addEventListener() {}, removeEventListener() {} }));
    const { api } = fakeApi({
      "GET /evidences": () => listOf(evidence()),
      "GET /evidences/EVID-001": () => json(200, { ...evidence(), history: HISTORY }),
    });
    const { container } = render(<Evidences api={api} lists={lists()} documents={DOCS} focus={null} reloadKey={0} />);
    await userEvent.click(await screen.findByRole("button", { name: /EVID-001/ }));
    await screen.findByRole("region", { name: "EVID-001" });
    expect(container.querySelector(".evidences")!.className).toContain("has-selection");
    const back = screen.getByRole("button", { name: "Volver a la lista" });
    expect(document.activeElement).toBe(back);
    await userEvent.click(back);
    expect(screen.queryByRole("region", { name: "EVID-001" })).toBeNull();
    expect(container.querySelector(".evidences")!.className).not.toContain("has-selection");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /EVID-001/ }));
  });
});
