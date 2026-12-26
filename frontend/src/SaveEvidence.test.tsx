import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { documentSummary, evidence, evidenceResult, hit, INFERRED_PAGE, lists, located, page, quoteMatch } from "./fixtures";
import { SaveEvidence } from "./SaveEvidence";
import { fakeApi, json } from "./testing";
import type { EvidenceSource } from "./types";

afterEach(cleanup);

const DOCS = [documentSummary()];
const TEXT = "El campo es un espacio de posiciones y el capital define cada posición.";
const CHUNK: EvidenceSource = { kind: "chunk", hit: hit({ text: TEXT }) };

function bodyOf(init: RequestInit | undefined) {
  return JSON.parse(String(init?.body));
}

function renderSave(api: Parameters<typeof SaveEvidence>[0]["api"], source: EvidenceSource = CHUNK) {
  const onBack = vi.fn();
  const onOpenEvidence = vi.fn();
  render(
    <SaveEvidence api={api} lists={lists()} listsError={null} documents={DOCS} source={source} onBack={onBack} onOpenEvidence={onOpenEvidence} />,
  );
  return { onBack, onOpenEvidence };
}

function mark(start: number, end: number) {
  const area = screen.getByLabelText("Fragmento (marca el trozo que citas)") as HTMLTextAreaElement;
  area.focus();
  area.setSelectionRange(start, end);
}

describe("Guardar evidencia desde un fragmento", () => {
  it("muestra el fragmento solo para leer y pide marcar el trozo antes de guardar", async () => {
    const { api, calls } = fakeApi({});
    renderSave(api);
    const area = screen.getByLabelText("Fragmento (marca el trozo que citas)") as HTMLTextAreaElement;
    expect(area.readOnly).toBe(true);
    expect(area.value).toBe(TEXT);
    await userEvent.click(screen.getByRole("button", { name: "Usar lo marcado" }));
    expect(screen.getByRole("alert").textContent).toContain("Marca en el fragmento el trozo que citas");
    expect(calls).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "Guardar evidencia" })).toBeNull();
  });

  it("ubica lo marcado y muestra su página exacta antes de guardar", async () => {
    let sent: unknown = null;
    const { api } = fakeApi({
      "POST /evidences/locate": (_u, init) => {
        sent = bodyOf(init);
        return json(200, located());
      },
    });
    renderSave(api);
    mark(12, 36);
    await userEvent.click(screen.getByRole("button", { name: "Usar lo marcado" }));
    expect(sent).toEqual({ doc_id: "DOC-901", chunk_index: 120, excerpt: "un espacio de posiciones", start: 12 });
    const quote = await screen.findByRole("region", { name: "Cita / extracto probatorio" });
    expect(within(quote).getByText("un espacio de posiciones")).toBeTruthy();
    const badge = within(quote).getByText("p. 44 · PDF 40");
    expect(badge.className).toContain("page-sure");
  });

  it("«Usar todo el fragmento» toma el fragmento entero", async () => {
    let sent: { excerpt?: string; start?: number } = {};
    const { api } = fakeApi({
      "POST /evidences/locate": (_u, init) => {
        sent = bodyOf(init);
        return json(200, located({ excerpt: TEXT, start: 0, end: TEXT.length }));
      },
    });
    renderSave(api);
    await userEvent.click(screen.getByRole("button", { name: "Usar todo el fragmento" }));
    expect(sent.excerpt).toBe(TEXT);
    expect(sent.start).toBe(0);
  });

  it("avisa si la página del trozo es dudosa, sin mostrarla como segura", async () => {
    const { api } = fakeApi({
      "POST /evidences/locate": () =>
        json(200, located({ page_label: INFERRED_PAGE.label, pages: [INFERRED_PAGE], pages_are_sure: false,
          warnings: ["Página dudosa (p. 45 (inferida; se leyó «4 5»)): compruébala en el PDF antes de citarla."] })),
    });
    renderSave(api);
    mark(12, 36);
    await userEvent.click(screen.getByRole("button", { name: "Usar lo marcado" }));
    const quote = await screen.findByRole("region", { name: "Cita / extracto probatorio" });
    expect(within(quote).getByText(/inferida/, { selector: ".page-badge" }).className).toContain("page-unsure");
    expect(screen.getByText(/Página dudosa/)).toBeTruthy();
  });

  it("si el servidor no encuentra el trozo, lo dice y no deja guardar", async () => {
    const { api } = fakeApi({
      "POST /evidences/locate": () => json(400, { error: "El extracto no está en el fragmento." }),
    });
    renderSave(api);
    mark(12, 36);
    await userEvent.click(screen.getByRole("button", { name: "Usar lo marcado" }));
    expect((await screen.findByRole("alert")).textContent).toContain("El extracto no está en el fragmento.");
    expect(screen.queryByRole("button", { name: "Guardar evidencia" })).toBeNull();
  });

  it("guarda con los campos elegidos (solo los llenos) y confirma con el EVID_ID y la página", async () => {
    let sent: Record<string, unknown> = {};
    const { api } = fakeApi({
      "POST /evidences/locate": () => json(200, located()),
      "POST /evidences": (_u, init) => {
        sent = bodyOf(init);
        return json(201, evidenceResult({ warnings: ["Aviso del servidor."] }));
      },
    });
    const { onBack, onOpenEvidence } = renderSave(api);
    mark(12, 36);
    await userEvent.click(screen.getByRole("button", { name: "Usar lo marcado" }));
    await screen.findByRole("region", { name: "Cita / extracto probatorio" });
    await userEvent.selectOptions(screen.getByLabelText("Estatuto de evidencia"), "ED");
    await userEvent.type(screen.getByLabelText("Afirmación que sustenta u objeta"), "El campo es relacional.");
    await userEvent.selectOptions(screen.getByLabelText("Código teórico relacionado"), "TST");
    await userEvent.click(screen.getByRole("button", { name: "Guardar evidencia" }));

    expect(sent).toEqual({
      doc_id: "DOC-901",
      chunk_index: 120,
      excerpt: "un espacio de posiciones",
      start: 12,
      fields: { evidence_status: "ED", claim: "El campo es relacional.", theory_code: "TST" },
    });
    const done = await screen.findByRole("status");
    expect(done.textContent).toContain("Guardada como EVID-001 · p. 44");
    expect(done.textContent).toContain("Aviso del servidor.");
    // el botón «Guardar evidencia» desaparece: el foco pasa al siguiente paso, sin perderse
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Ver en Mis evidencias" }));
    // ya guardada, el trozo no se puede cambiar
    expect(screen.queryByRole("button", { name: "Usar lo marcado" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Usar todo el fragmento" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Ver en Mis evidencias" }));
    expect(onOpenEvidence).toHaveBeenCalledWith("EVID-001");
    await userEvent.click(screen.getByRole("button", { name: "Volver a los resultados" }));
    expect(onBack).toHaveBeenCalled();
  });

  it("un error al guardar se muestra y no confirma nada", async () => {
    const { api } = fakeApi({
      "POST /evidences/locate": () => json(200, located()),
      "POST /evidences": () => json(400, { error: "«DOC_ID de contraste»: «x» no tiene el formato DOC-NNN." }),
    });
    renderSave(api);
    mark(12, 36);
    await userEvent.click(screen.getByRole("button", { name: "Usar lo marcado" }));
    await screen.findByRole("region", { name: "Cita / extracto probatorio" });
    await userEvent.click(screen.getByRole("button", { name: "Guardar evidencia" }));
    expect((await screen.findByRole("alert")).textContent).toContain("no tiene el formato DOC-NNN");
    expect(screen.queryByText(/Guardada como/)).toBeNull();
  });
});

describe("listas y textos del código", () => {
  it("los estatutos se ven con su nombre y los subtipos de EC solo como información", async () => {
    const { api } = fakeApi({});
    renderSave(api);
    const select = screen.getByLabelText("Estatuto de evidencia") as HTMLSelectElement;
    const options = [...select.options].map((o) => o.textContent);
    expect(options).toContain("ED · Estatuto de prueba ED");
    expect(options).toContain("NA");
    expect(options.some((o) => o?.startsWith("EC-T"))).toBe(false); // no es un valor de la lista
    await userEvent.selectOptions(select, "EC");
    expect(screen.getByText(/Subtipos de EC en el manual: EC-T · Subtipo de prueba/)).toBeTruthy();
  });

  it("al elegir un código muestra sus textos solo para leer, sin sugerencias", async () => {
    const { api } = fakeApi({});
    renderSave(api);
    expect(screen.queryByText("Evidencia mínima de prueba")).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Código teórico relacionado"), "TST");
    const panel = screen.getByRole("complementary", { name: /TST/ });
    expect(within(panel).getByText("Evidencia mínima de prueba")).toBeTruthy();
    expect(within(panel).getByText("Codificar TST cuando…")).toBeTruthy();
    expect(within(panel).getByText("No codificar TST cuando…")).toBeTruthy();
    expect(within(panel).getByText(/no sugiere ni comprueba/)).toBeTruthy();
    expect(within(panel).queryByRole("button")).toBeNull();
  });

  it("la fecha, la verificación y el localizador se llenan solos si no se tocan", async () => {
    const { api } = fakeApi({});
    renderSave(api);
    expect(screen.getByText(/si la dejas vacía, la de hoy en Colombia/)).toBeTruthy();
    expect((screen.getByLabelText("Estatus de verificación") as HTMLSelectElement).value).toBe("");
    expect(screen.getByText(/se llena solo al guardar/)).toBeTruthy();
  });

  it("sin las listas de la matriz no deja guardar y lo explica", () => {
    const { api } = fakeApi({});
    render(
      <SaveEvidence api={api} lists={null} listsError="No se pudo conectar con el servidor." documents={DOCS}
        source={CHUNK} onBack={() => {}} onOpenEvidence={() => {}} />,
    );
    expect(screen.getByRole("alert").textContent).toContain("No se pudieron cargar las listas de la matriz");
    expect(screen.queryByLabelText("Estatuto de evidencia")).toBeNull();
  });
});

describe("Guardar evidencia desde el verificador", () => {
  const QUOTE = "El campo es un espacio de posiciones";
  const partial = quoteMatch({ similarity: 93, verdict: "coincide en parte: revisar", verdict_code: "partial",
    passage: "El campo es un espacio de posicioncs", pages: [INFERRED_PAGE], page_label: INFERRED_PAGE.label });

  it("muestra la cita escrita, el pasaje encontrado, su página y el aviso de revisar", () => {
    const { api } = fakeApi({});
    renderSave(api, { kind: "quote", quote: QUOTE, match: partial });
    expect(screen.queryByLabelText("Fragmento (marca el trozo que citas)")).toBeNull();
    const quote = screen.getByRole("region", { name: "Cita / extracto probatorio" });
    expect(within(quote).getByText(QUOTE)).toBeTruthy();
    expect(within(quote).getByText("El campo es un espacio de posicioncs")).toBeTruthy();
    expect(within(quote).getByText(/inferida/).className).toContain("page-unsure");
    expect(screen.getByText(/Coincide en parte: revisar · 93,0 %/)).toBeTruthy();
    expect(screen.getByText(/compruébala en el PDF/)).toBeTruthy();
  });

  it("guarda la cita escrita con la página del PDF donde empieza la aparición", async () => {
    let sent: Record<string, unknown> = {};
    const { api } = fakeApi({
      "POST /evidences": (_u, init) => {
        sent = bodyOf(init);
        return json(201, evidenceResult({ similarity: 93, evidence: evidence({ quote: QUOTE }) }));
      },
    });
    renderSave(api, { kind: "quote", quote: QUOTE, match: quoteMatch({ pages: [page({ pdf_page: 40 })] }) });
    await userEvent.click(screen.getByRole("button", { name: "Guardar evidencia" }));
    expect(sent).toEqual({ doc_id: "DOC-901", quote: QUOTE, pdf_page: 40, fields: {} });
    expect((await screen.findByRole("status")).textContent).toContain("Guardada como EVID-001");
  });
});
