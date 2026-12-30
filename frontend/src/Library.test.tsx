import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { documentDetail, documentSummary } from "./fixtures";
import { Library } from "./Library";
import type { OpenWindow } from "./openPdf";
import { fakeApi, json } from "./testing";

const LINK = { doc_id: "DOC-901", filename: "respuestas.pdf", url: "https://b2.example/a.pdf?sig=1", expires_in: 300, expires_at: "x" };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Simula una pantalla estrecha (celular): la lista y la ficha se ven una a la vez. */
function narrowScreen() {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("max-width"), media: query, addEventListener() {}, removeEventListener() {} }));
}

function tab() {
  return { opener: window as unknown, closed: false, location: { href: "about:blank" }, close: vi.fn() };
}

describe("Mi biblioteca", () => {
  it("lista los documentos con su DOC_ID, título, autores, año, páginas y las páginas por verificar", () => {
    const { api } = fakeApi({});
    render(<Library api={api} documents={[documentSummary(), documentSummary({ doc_id: "DOC-902", title: null, source_file: "oficio.pdf", printed_page_summary: { needs_review: 0 } })]} />);
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(2);
    const first = within(items[0]);
    expect(first.getByText("DOC-901")).toBeTruthy();
    expect(first.getByText("Respuestas. Por una antropología reflexiva")).toBeTruthy();
    expect(items[0].textContent).toContain("Bourdieu y Wacquant");
    expect(items[0].textContent).toContain("1995");
    expect(items[0].textContent).toContain("176 páginas");
    expect(items[0].textContent).toContain("9 páginas impresas por verificar");
    // sin título: se muestra el nombre del archivo
    expect(within(items[1]).getByText("oficio.pdf")).toBeTruthy();
    expect(items[1].textContent).not.toContain("por verificar");
  });

  it("sin documentos explica cómo se agregan", () => {
    const { api } = fakeApi({});
    render(<Library api={api} documents={[]} />);
    expect(screen.getByText(/Todavía no hay documentos/).textContent).toContain("«Enviar a mi biblioteca»");
  });

  it("mientras cargan lo dice, y un error de la lista se muestra en español", () => {
    const { api } = fakeApi({});
    const { rerender } = render(<Library api={api} documents={null} />);
    expect(screen.getByText("Cargando los documentos…")).toBeTruthy();
    rerender(<Library api={api} documents={null} documentsError="No se pudo conectar con el servidor." />);
    expect(screen.getByRole("alert").textContent).toBe("No se pudo conectar con el servidor.");
  });

  it("al abrir un documento muestra su ficha y las páginas impresas por verificar, con su confianza en texto", async () => {
    const { api, calls } = fakeApi({ "GET /documents/DOC-901": () => json(200, documentDetail()) });
    render(<Library api={api} documents={[documentSummary()]} />);
    await userEvent.click(screen.getByRole("button", { name: /Respuestas/ }));
    const card = await screen.findByRole("region", { name: /Respuestas/ });
    expect(calls.map((c) => c.url.pathname)).toEqual(["/documents/DOC-901"]);
    expect(card.textContent).toContain("769 fragmentos");
    const rows = within(card).getAllByRole("row").slice(1);
    expect(rows.map((r) => r.textContent)).toEqual([
      "PDF 12sin númeroSin lectura",
      "PDF 41p. 45inferida«4 5»",
    ]);
  });

  it("«Abrir PDF» abre el documento al principio, en otra pestaña sin vínculo con el sistema", async () => {
    const t = tab();
    const open = vi.fn(() => t) as unknown as OpenWindow;
    const { api } = fakeApi({
      "GET /documents/DOC-901": () => json(200, documentDetail()),
      "GET /documents/DOC-901/pdf": () => json(200, LINK),
    });
    render(<Library api={api} documents={[documentSummary()]} openWindow={open} />);
    await userEvent.click(screen.getByRole("button", { name: /Respuestas/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Abrir PDF" }));
    expect(open).toHaveBeenCalledWith("", "_blank");
    expect(t.opener).toBeNull();
    await vi.waitFor(() => expect(t.location.href).toBe(LINK.url));
  });

  it("si el navegador bloquea la pestaña, ofrece el enlace", async () => {
    const { api } = fakeApi({
      "GET /documents/DOC-901": () => json(200, documentDetail()),
      "GET /documents/DOC-901/pdf": () => json(200, LINK),
    });
    render(<Library api={api} documents={[documentSummary()]} openWindow={(() => null) as unknown as OpenWindow} />);
    await userEvent.click(screen.getByRole("button", { name: /Respuestas/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Abrir PDF" }));
    const link = await screen.findByRole("link", { name: /Abrir el PDF/ });
    expect(link.getAttribute("href")).toBe(LINK.url);
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    expect(link.getAttribute("target")).toBe("_blank");
  });

  it("sin PDF guardado el botón está desactivado y dice por qué", async () => {
    const { api } = fakeApi({ "GET /documents/DOC-901": () => json(200, documentDetail({ has_pdf: false })) });
    render(<Library api={api} documents={[documentSummary({ has_pdf: false })]} />);
    await userEvent.click(screen.getByRole("button", { name: /Respuestas/ }));
    const button = await screen.findByRole("button", { name: "Abrir PDF" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/El PDF de este documento no está guardado/)).toBeTruthy();
  });

  it("un error al pedir el enlace se muestra en español", async () => {
    const t = tab();
    const { api } = fakeApi({
      "GET /documents/DOC-901": () => json(200, documentDetail()),
      "GET /documents/DOC-901/pdf": () => json(503, { error: "El almacenamiento de archivos no está configurado." }),
    });
    render(<Library api={api} documents={[documentSummary()]} openWindow={(() => t) as unknown as OpenWindow} />);
    await userEvent.click(screen.getByRole("button", { name: /Respuestas/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Abrir PDF" }));
    expect((await screen.findByRole("alert")).textContent).toBe("El almacenamiento de archivos no está configurado.");
    expect(t.close).toHaveBeenCalled();
  });

  describe("editar la ficha", () => {
    async function openCard(routes: Parameters<typeof fakeApi>[0], onDocumentChanged = vi.fn()) {
      const fake = fakeApi({ "GET /documents/DOC-901": () => json(200, documentDetail()), ...routes });
      render(<Library api={fake.api} documents={[documentSummary()]} onDocumentChanged={onDocumentChanged} />);
      await userEvent.click(screen.getByRole("button", { name: /Respuestas/ }));
      await userEvent.click(await screen.findByRole("button", { name: "Editar ficha" }));
      return { ...fake, onDocumentChanged };
    }

    it("abre el formulario con los datos actuales y el foco en el título; «Cancelar» vuelve sin guardar", async () => {
      const { calls } = await openCard({});
      const title = screen.getByLabelText("Título") as HTMLInputElement;
      expect(document.activeElement).toBe(title);
      expect(title.value).toBe("Respuestas. Por una antropología reflexiva");
      expect((screen.getByLabelText("Autor(es) / institución") as HTMLInputElement).value).toBe("Bourdieu y Wacquant");
      expect((screen.getByLabelText("Año / período") as HTMLInputElement).value).toBe("1995");
      expect(title.maxLength).toBe(1000);
      expect(screen.getByText(/tu matriz de Excel no cambia/)).toBeTruthy();
      await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
      expect(screen.queryByLabelText("Título")).toBeNull();
      expect(document.activeElement).toBe(screen.getByRole("heading", { name: /Respuestas/ }));
      expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(0);
    });

    it("guarda solo los campos cambiados, muestra la ficha nueva y avisa a la lista", async () => {
      let sent: unknown = null;
      const updated = documentDetail({ title: "Respuestas (edición de 1995)", institution: null });
      const { onDocumentChanged } = await openCard({
        "PATCH /documents/DOC-901": (_url, init) => {
          sent = JSON.parse(String(init.body));
          return json(200, { document: updated, changed: ["title"] });
        },
      });
      const title = screen.getByLabelText("Título");
      await userEvent.clear(title);
      await userEvent.type(title, "Respuestas (edición de 1995)");
      await userEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
      expect(sent).toEqual({ title: "Respuestas (edición de 1995)" });
      expect((await screen.findByRole("status")).textContent).toContain("Ficha guardada: título.");
      expect(screen.getByRole("heading", { name: /edición de 1995/ })).toBeTruthy();
      expect(document.activeElement).toBe(screen.getByRole("heading", { name: /edición de 1995/ }));
      expect(onDocumentChanged).toHaveBeenCalledWith(updated);
    });

    it("vaciar un campo lo envía vacío (el servidor lo borra)", async () => {
      let sent: unknown = null;
      await openCard({
        "PATCH /documents/DOC-901": (_url, init) => {
          sent = JSON.parse(String(init.body));
          return json(200, { document: documentDetail({ year_period: null }), changed: ["year_period"] });
        },
      });
      await userEvent.clear(screen.getByLabelText("Año / período"));
      await userEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
      await screen.findByRole("status");
      expect(sent).toEqual({ year_period: "" });
    });

    it("sin cambios no llama al servidor y lo dice", async () => {
      const { calls } = await openCard({});
      await userEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
      expect(screen.getByRole("alert").textContent).toBe("No cambiaste nada.");
      expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(0);
    });

    it("un error del servidor se muestra en español y el formulario sigue abierto", async () => {
      await openCard({ "PATCH /documents/DOC-901": () => json(400, { error: "Indica al menos un campo de la ficha para cambiar." }) });
      await userEvent.type(screen.getByLabelText("Año / período"), "-1996");
      await userEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
      expect((await screen.findByRole("alert")).textContent).toBe("Indica al menos un campo de la ficha para cambiar.");
      expect(screen.getByLabelText("Título")).toBeTruthy();
    });
  });
});

describe("Mi biblioteca: filtro", () => {
  const DOCS = [
    documentSummary(),
    documentSummary({ doc_id: "DOC-902", title: "El oficio de sociólogo", authors: "Bourdieu, Chamboredon y Passeron", year_period: "1975" }),
    documentSummary({ doc_id: "DOC-016", title: "Decreto 2343 de 1980", authors: "Ministerio de Educación Nacional", year_period: "1980" }),
  ];

  it("filtra por título, autor o DOC_ID sin tildes ni mayúsculas, y dice cuántos se muestran", async () => {
    const { api } = fakeApi({});
    render(<Library api={api} documents={DOCS} />);
    const box = screen.getByLabelText("Filtrar por título, autor o DOC_ID");
    expect(screen.queryByText(/Se muestran/)).toBeNull();
    await userEvent.type(box, "antropologia");
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByText("Se muestran 1 de 3 documentos.")).toBeTruthy();
    await userEvent.clear(box);
    await userEvent.type(box, "doc-016");
    expect(screen.getByRole("button", { name: /Decreto 2343/ })).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    await userEvent.clear(box);
    await userEvent.type(box, "EDUCACION nacional");
    expect(screen.getByRole("button", { name: /Decreto 2343/ })).toBeTruthy();
  });

  it("sin coincidencias lo dice, con el texto escrito", async () => {
    const { api } = fakeApi({});
    render(<Library api={api} documents={DOCS} />);
    await userEvent.type(screen.getByLabelText("Filtrar por título, autor o DOC_ID"), "zzz");
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
    expect(screen.getByText("Ningún documento coincide con «zzz».")).toBeTruthy();
  });

  it("sin documentos no se muestra el filtro", () => {
    const { api } = fakeApi({});
    render(<Library api={api} documents={[]} />);
    expect(screen.queryByLabelText("Filtrar por título, autor o DOC_ID")).toBeNull();
  });
});

describe("Mi biblioteca en pantalla estrecha", () => {
  it("al elegir un documento la lista se oculta y el foco va a «Volver a la lista», que la devuelve con el foco en ese documento", async () => {
    narrowScreen();
    const { api } = fakeApi({ "GET /documents/DOC-901": () => json(200, documentDetail()) });
    const { container } = render(<Library api={api} documents={[documentSummary()]} />);
    const item = screen.getByRole("button", { name: /Respuestas/ });
    await userEvent.click(item);
    await screen.findByRole("region", { name: /Respuestas/ });
    expect(container.querySelector(".library")!.className).toContain("has-selection");
    const back = screen.getByRole("button", { name: "Volver a la lista" });
    expect(document.activeElement).toBe(back);
    await userEvent.click(back);
    expect(screen.queryByRole("region", { name: /Respuestas/ })).toBeNull();
    expect(container.querySelector(".library")!.className).not.toContain("has-selection");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /Respuestas/ }));
  });

  it("en pantalla ancha el foco no se mueve: la lista y la ficha se ven juntas", async () => {
    const { api } = fakeApi({ "GET /documents/DOC-901": () => json(200, documentDetail()) });
    render(<Library api={api} documents={[documentSummary()]} />);
    const item = screen.getByRole("button", { name: /Respuestas/ });
    await userEvent.click(item);
    await screen.findByRole("region", { name: /Respuestas/ });
    expect(document.activeElement).toBe(item);
  });
});
