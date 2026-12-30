import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { documentSummary, hit, INFERRED_PAGE, NO_PAGE, page, searchResponse } from "./fixtures";
import type { OpenWindow } from "./openPdf";
import { Search } from "./Search";
import { fakeApi, json } from "./testing";
import type { Hit } from "./types";

const DOCS = [documentSummary(), documentSummary({ doc_id: "DOC-902", title: "El oficio de sociólogo", source_file: "oficio.pdf" })];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function searchFor(text: string) {
  await userEvent.type(screen.getByLabelText("Buscar en los documentos"), text);
  await userEvent.click(screen.getByRole("button", { name: "Buscar" }));
}

function many(n: number, from = 1): Hit[] {
  return Array.from({ length: n }, (_, i) => hit({ ref: `DOC-901-${String(from + i).padStart(5, "0")}`, chunk_index: from + i }));
}

function results() {
  return screen.getAllByRole("article");
}

describe("Buscar en mi biblioteca", () => {
  it("envía la consulta con las opciones por defecto y muestra el resultado con su página, resaltado y origen", async () => {
    const { api, calls } = fakeApi({ "GET /search": () => json(200, searchResponse()) });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("campo");
    const [article] = await screen.findAllByRole("article");
    const sent = calls[0].url.searchParams;
    expect(sent.get("q")).toBe("campo");
    expect(sent.get("limit")).toBe("20");
    expect(sent.get("synonyms")).toBe("true");
    expect(sent.get("approximate")).toBe("true");
    expect(sent.getAll("doc")).toEqual([]);
    const badge = within(article).getByText(/p\. 44/);
    expect(badge.textContent).toBe("p. 44 · PDF 40");
    expect(badge.className).toContain("page-sure");
    expect(within(article).getByText("Coincidencia exacta")).toBeTruthy();
    expect(article.querySelectorAll("mark")[0].textContent).toBe("campo");
    expect(article.textContent).toContain("Respuestas");
    expect(article.textContent).toContain("DOC-901");
  });

  it("una página inferida o sin número nunca se ve como segura: lo dice con texto", async () => {
    const hits = [
      hit({ ref: "A", match_pages: [INFERRED_PAGE], page_label: INFERRED_PAGE.label }),
      hit({ ref: "B", match_pages: [NO_PAGE], page_label: NO_PAGE.label }),
      hit({ ref: "C", match_pages: [page({ is_sure: false, needs_review: true })], page_label: "p. 44" }),
    ];
    const { api } = fakeApi({ "GET /search": () => json(200, searchResponse({ hits, total: 3 })) });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("campo");
    const badges = (await screen.findAllByRole("article")).map((a) => a.querySelector(".page-badge")!);
    expect(badges.map((b) => b.textContent)).toEqual([
      "p. 45 (inferida; se leyó «4 5») · por verificar · PDF 41",
      "sin página impresa (PDF 12) · por verificar",
      "p. 44 · no segura · PDF 40",
    ]);
    for (const b of badges) {
      expect(b.className).toContain("page-unsure");
      expect(b.className).not.toContain("page-sure");
    }
  });

  it("dice el origen de las aproximadas, con su parecido", async () => {
    const approx = hit({ ref: "X", source: "approximate", source_label: "aproximada", score: null, similarity: 0.823 });
    const { api } = fakeApi({
      "GET /search": () => json(200, searchResponse({ hits: [approx], total: 0, approximate_status: "done", approximate_total: 1 })),
    });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("cultral");
    expect(await screen.findByText("Aproximada · parecido 82 %")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("0 coincidencias exactas · 1 aproximada");
  });

  it("apaga sinónimos y aproximada, y busca solo en los documentos elegidos", async () => {
    const { api, calls } = fakeApi({ "GET /search": () => json(200, searchResponse()) });
    render(<Search api={api} documents={DOCS} />);
    await userEvent.click(screen.getByLabelText(/sinónimos/));
    await userEvent.click(screen.getByLabelText(/aproximada/));
    await userEvent.click(screen.getByText(/Buscar solo en algunos documentos/));
    await userEvent.click(screen.getByLabelText(/El oficio de sociólogo/));
    await searchFor("campo");
    await screen.findAllByRole("article");
    const sent = calls[0].url.searchParams;
    expect(sent.get("synonyms")).toBe("false");
    expect(sent.get("approximate")).toBe("false");
    expect(sent.getAll("doc")).toEqual(["DOC-902"]);
  });

  it("muestra los avisos, las notas de sinónimos y el orden tal como los da la API", async () => {
    const { api } = fakeApi({
      "GET /search": () =>
        json(
          200,
          searchResponse({
            ranked: false,
            order: "library",
            order_label: "sin ordenar por relevancia (alternando documentos)",
            total: 8869,
            warnings: ["«campo» aparece en 8.869 fragmentos: demasiados para ordenarlos por relevancia."],
            notes: ["«calidad»: también se buscó «eficiencia interna»"],
          }),
        ),
    });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("campo");
    await screen.findAllByRole("article");
    expect(screen.getByText(/demasiados para ordenarlos/)).toBeTruthy();
    expect(screen.getByText("«calidad»: también se buscó «eficiencia interna»")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("8.869 coincidencias exactas");
    expect(screen.getByRole("status").textContent).toContain("sin ordenar por relevancia (alternando documentos)");
  });

  it("sin ordenar, dice cuántas hay en cada documento y deja buscar solo en uno (Paso 4, tarea 7)", async () => {
    const unranked = searchResponse({
      ranked: false,
      order: "library",
      order_label: "sin ordenar por relevancia (alternando documentos)",
      total: 1379,
      doc_counts: [
        { doc_id: "DOC-901", title: "Respuestas. Por una antropología reflexiva", source_file: "respuestas.pdf", count: 1000 },
        { doc_id: "DOC-902", title: null, source_file: "oficio.pdf", count: 379 },
      ],
    });
    const { api, calls } = fakeApi({
      "GET /search": (url) => json(200, url.searchParams.getAll("doc").length ? searchResponse() : unranked),
    });
    render(<Search api={api} documents={DOCS} />);
    await userEvent.click(screen.getByLabelText(/sinónimos/));
    await searchFor("educación");
    const list = await screen.findByRole("list", { name: "Coincidencias por documento" });
    const items = within(list).getAllByRole("listitem");
    expect(items.map((li) => li.textContent?.replace(/Buscar solo aquí$/, ""))).toEqual([
      "Respuestas. Por una antropología reflexiva DOC-901: 1.000 fragmentos",
      "oficio.pdf DOC-902: 379 fragmentos",
    ]);
    const only = within(items[1]).getByRole("button", { name: "Buscar solo aquí: oficio.pdf (DOC-902)" });
    await userEvent.click(only);
    await screen.findByText("por relevancia", { exact: false });
    const sent = calls[1].url.searchParams;
    expect(sent.get("q")).toBe("educación");
    expect(sent.getAll("doc")).toEqual(["DOC-902"]);
    expect(sent.get("synonyms")).toBe("false"); // conserva las demás opciones
    expect(screen.queryByRole("list", { name: "Coincidencias por documento" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("status")); // el foco no se pierde
    await userEvent.click(screen.getByText(/Buscar solo en algunos documentos/));
    expect((screen.getByLabelText(/oficio\.pdf|El oficio de sociólogo/) as HTMLInputElement).checked).toBe(true);
  });

  it("con frases, el recuento por documento también es un máximo", async () => {
    const { api } = fakeApi({
      "GET /search": () =>
        json(
          200,
          searchResponse({
            ranked: false,
            total: 1200,
            total_is_upper_bound: true,
            doc_counts: [{ doc_id: "DOC-901", title: null, source_file: "respuestas.pdf", count: 1200 }],
          }),
        ),
    });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("«campo científico»");
    const list = await screen.findByRole("list", { name: "Coincidencias por documento" });
    expect(list.textContent).toContain("hasta 1.200 fragmentos");
  });

  it("con frases el total es un máximo", async () => {
    const { api } = fakeApi({ "GET /search": () => json(200, searchResponse({ total: 1200, total_is_upper_bound: true })) });
    render(<Search api={api} documents={DOCS} />);
    await searchFor('"campo"');
    await screen.findAllByRole("article");
    expect(screen.getByRole("status").textContent).toContain("hasta 1.200 coincidencias exactas");
  });

  it("si la aproximada se cortó, ofrece hacerla completa en un documento elegido", async () => {
    const { api, calls } = fakeApi({
      "GET /search": (url) =>
        json(
          200,
          url.searchParams.get("approximate_full") === "true"
            ? searchResponse({ approximate_status: "done", approximate_total: 4, doc_ids: ["DOC-902"] })
            : searchResponse({ approximate_status: "cut", warnings: ["La búsqueda aproximada se cortó a los 2 s."] }),
        ),
    });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("nunliiative");
    await screen.findAllByRole("article");
    expect(screen.getByRole("status").textContent).toContain("aproximada cortada");
    await userEvent.selectOptions(screen.getByLabelText("Documento para la búsqueda aproximada completa"), "DOC-902");
    await userEvent.click(screen.getByRole("button", { name: "Buscar aproximada completa en un documento" }));
    await vi.waitFor(() => expect(calls).toHaveLength(2));
    const sent = calls[1].url.searchParams;
    expect(sent.get("approximate_full")).toBe("true");
    expect(sent.get("approximate")).toBe("true");
    expect(sent.getAll("doc")).toEqual(["DOC-902"]);
    expect(sent.get("q")).toBe("nunliiative");
    await vi.waitFor(() => expect(screen.getByRole("status").textContent).toContain("4 aproximadas"));
  });

  it("«Mostrar más» pide 20 más y agrega los nuevos debajo sin mover los anteriores", async () => {
    const { api, calls } = fakeApi({
      "GET /search": (url) => {
        const limit = Number(url.searchParams.get("limit"));
        return json(200, searchResponse({ total: 500, hits: many(limit) }));
      },
    });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("campo");
    await vi.waitFor(() => expect(results()).toHaveLength(20));
    const before = results();
    await userEvent.click(screen.getByRole("button", { name: /Mostrar más/ }));
    await vi.waitFor(() => expect(results()).toHaveLength(40));
    expect(calls[1].url.searchParams.get("limit")).toBe("40");
    expect(calls[1].url.searchParams.get("q")).toBe("campo");
    const after = results();
    before.forEach((node, i) => expect(after[i]).toBe(node)); // los mismos nodos, en el mismo sitio
    expect(after.map((a) => a.dataset.ref)).toEqual(many(40).map((h) => h.ref));
  });

  it("«Mostrar más» repite la búsqueda hecha, aunque luego se cambie el formulario", async () => {
    const { api, calls } = fakeApi({
      "GET /search": (url) => json(200, searchResponse({ total: 500, hits: many(Number(url.searchParams.get("limit"))) })),
    });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("campo");
    await vi.waitFor(() => expect(results()).toHaveLength(20));
    await userEvent.type(screen.getByLabelText("Buscar en los documentos"), " escolar");
    await userEvent.click(screen.getByLabelText(/sinónimos/));
    await userEvent.click(screen.getByRole("button", { name: /Mostrar más/ }));
    await vi.waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[1].url.searchParams.get("q")).toBe("campo");
    expect(calls[1].url.searchParams.get("synonyms")).toBe("true");
  });

  it("no ofrece más cuando ya están todos o se llegó a 200", async () => {
    const { api } = fakeApi({ "GET /search": () => json(200, searchResponse({ total: 3, hits: many(3) })) });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("campo");
    await vi.waitFor(() => expect(results()).toHaveLength(3));
    expect(screen.queryByRole("button", { name: /Mostrar más/ })).toBeNull();
  });

  it("«Abrir PDF en esa página» abre el fragmento de «p. 44» en #page=40", async () => {
    const t = { opener: window as unknown, closed: false, location: { href: "about:blank" }, close: vi.fn() };
    const open = vi.fn(() => t) as unknown as OpenWindow;
    const { api, calls } = fakeApi({
      "GET /search": () => json(200, searchResponse()),
      "GET /documents/DOC-901/pdf": () =>
        json(200, { doc_id: "DOC-901", filename: "respuestas.pdf", url: "https://b2.example/a.pdf?sig=1", expires_in: 300, expires_at: "x" }),
    });
    render(<Search api={api} documents={DOCS} openWindow={open} />);
    await searchFor("campo");
    await userEvent.click(await screen.findByRole("button", { name: "Abrir PDF en esa página" }));
    expect(t.opener).toBeNull();
    await vi.waitFor(() => expect(t.location.href).toBe("https://b2.example/a.pdf?sig=1#page=40"));
    expect(calls[1].url.pathname).toBe("/documents/DOC-901/pdf");
  });

  it("sin resultados lo dice y sugiere qué probar", async () => {
    const { api } = fakeApi({ "GET /search": () => json(200, searchResponse({ total: 0, hits: [], approximate_status: "done", approximate_total: 0 })) });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("xqzw");
    expect((await screen.findByText(/No se encontró nada/)).textContent).toContain("sinónimos");
  });

  it("un error de la consulta se muestra en español y no deja resultados viejos", async () => {
    let fail = false;
    const { api } = fakeApi({
      "GET /search": () =>
        fail ? json(400, { error: "La consulta solo tiene exclusiones: escribe al menos una palabra para buscar." }) : json(200, searchResponse()),
    });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("campo");
    await screen.findAllByRole("article");
    fail = true;
    await userEvent.clear(screen.getByLabelText("Buscar en los documentos"));
    await searchFor("-habitus");
    expect((await screen.findByRole("alert")).textContent).toContain("solo tiene exclusiones");
    expect(screen.queryAllByRole("article")).toHaveLength(0);
  });

  it("no busca con la consulta vacía", async () => {
    const { api, calls } = fakeApi({});
    render(<Search api={api} documents={DOCS} />);
    await userEvent.click(screen.getByRole("button", { name: "Buscar" }));
    expect(calls).toHaveLength(0);
    expect(screen.getByRole("alert").textContent).toBe("Escribe qué quieres buscar.");
  });
});

describe("teclado mientras busca", () => {
  it("«Buscar» y «Mostrar más» conservan el foco y no repiten la petición mientras cargan", async () => {
    const pending: ((r: Response) => void)[] = [];
    const { api, calls } = fakeApi({ "GET /search": () => new Promise<Response>((r) => pending.push(r)) });
    render(<Search api={api} documents={DOCS} />);
    await userEvent.type(screen.getByLabelText("Buscar en los documentos"), "campo");
    const search = screen.getByRole("button", { name: "Buscar" });
    search.focus();
    await userEvent.keyboard("{Enter}");
    await screen.findByText("Buscando…");
    expect(document.activeElement).toBe(search);
    await userEvent.keyboard("{Enter}");
    expect(calls).toHaveLength(1);
    pending[0](json(200, searchResponse({ total: 500, hits: many(20) })));
    const more = await screen.findByRole("button", { name: /Mostrar más/ });
    more.focus();
    await userEvent.keyboard("{Enter}");
    await screen.findByRole("button", { name: "Cargando…" });
    expect(document.activeElement).toBe(more);
    expect(more.getAttribute("aria-disabled")).toBe("true");
    await userEvent.keyboard("{Enter}");
    expect(calls).toHaveLength(2);
    pending[1](json(200, searchResponse({ total: 500, hits: many(40) })));
    await vi.waitFor(() => expect(results()).toHaveLength(40));
    expect(document.activeElement).toBe(more);
  });
});

describe("Guardar como evidencia desde un resultado", () => {
  it("cada resultado tiene el botón y entrega su fragmento", async () => {
    const onSave = vi.fn();
    const { api } = fakeApi({ "GET /search": () => json(200, searchResponse()) });
    render(<Search api={api} documents={DOCS} onSaveEvidence={onSave} />);
    await searchFor("campo");
    const card = (await screen.findAllByRole("article"))[0];
    await userEvent.click(within(card).getByRole("button", { name: "Guardar como evidencia" }));
    expect(onSave).toHaveBeenCalledWith({ kind: "chunk", hit: searchResponse().hits[0] });
  });

  it("marca con texto un resultado en una página con OCR por verificar, sin volver dudosa la página", async () => {
    const scanned = hit({ ref: "S", match_pages: [page({ ocr_review: true })] });
    const { api } = fakeApi({ "GET /search": () => json(200, searchResponse({ hits: [scanned, hit({ ref: "N" })], total: 2 })) });
    render(<Search api={api} documents={DOCS} />);
    await searchFor("campo");
    const [first, second] = await screen.findAllByRole("article");
    const note = within(first).getByRole("note");
    expect(note.textContent).toContain("OCR por verificar (PDF 40)");
    expect(note.textContent).toContain("puede faltar texto");
    expect(note.className).toContain("ocr-review");
    expect(first.querySelector(".page-badge")!.className).toContain("page-sure");
    expect(within(second).queryByRole("note")).toBeNull();
  });
});

describe("opciones de búsqueda", () => {
  it("van en un recuadro abierto en pantalla ancha, con un resumen que cambia con lo elegido", async () => {
    const { api } = fakeApi({});
    render(<Search api={api} documents={DOCS} />);
    const box = screen.getByText(/^Opciones de búsqueda/).closest("details")!;
    expect(box.open).toBe(true);
    const summary = box.querySelector("summary")!;
    expect(summary.textContent).toBe("Opciones de búsqueda: con sinónimos · con aproximada · en todos los documentos");
    await userEvent.click(screen.getByLabelText("Buscar también los sinónimos de la lista"));
    await userEvent.click(screen.getByLabelText("Incluir la búsqueda aproximada (tolera errores de OCR)"));
    await userEvent.click(screen.getByLabelText(/Respuestas/));
    expect(summary.textContent).toBe("Opciones de búsqueda: sin sinónimos · sin aproximada · en 1 documento");
  });

  it("en pantalla estrecha el recuadro empieza cerrado: la consulta y el botón quedan a la vista", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("max-width"), media: query, addEventListener() {}, removeEventListener() {} }));
    const { api } = fakeApi({});
    render(<Search api={api} documents={DOCS} />);
    expect(screen.getByText(/^Opciones de búsqueda/).closest("details")!.open).toBe(false);
    expect(screen.getByLabelText("Buscar en los documentos")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Buscar" })).toBeTruthy();
  });
});
