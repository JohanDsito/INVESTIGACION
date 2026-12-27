import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { Sources } from "./Sources";
import {
  accessCounts,
  authorsText,
  duplicateOfText,
  filterResults,
  languageName,
  resultLinks,
  sourcesPath,
  statusText,
  summaryText,
  typeName,
} from "./sourcesLogic";
import { fakeApi, json } from "./testing";
import type { SourceResult, SourcesResponse, SourceStatus } from "./types";

afterEach(cleanup);

function result(over: Partial<SourceResult> = {}): SourceResult {
  return {
    number: 1,
    source: "openalex",
    source_name: "OpenAlex",
    source_id: "W1",
    title: "Determinantes de la calidad de la educación",
    authors: ["Ana Pérez"],
    more_authors: 0,
    year: 2001,
    venue: "Revista Inventada",
    doc_type: "article",
    language: "es",
    doi: null,
    doi_url: null,
    access: "legal_free_copy",
    access_label: "Versión gratuita legal",
    url: "https://ideas.example/x",
    free_url: "https://repo.example/a.pdf",
    in_library: [],
    duplicate: null,
    ...over,
  };
}

const OA_OK: SourceStatus = { source: "openalex", name: "OpenAlex", status: "ok", total: 361719, returned: 20, message: null };
const WB_OK: SourceStatus = { source: "worldbank", name: "Banco Mundial", status: "ok", total: 76, returned: 20, message: null };

function response(over: Partial<SourcesResponse> = {}): SourcesResponse {
  return {
    query: "calidad",
    sources: [OA_OK, WB_OK],
    results: [
      result(),
      result({
        number: 2,
        source: "worldbank",
        source_name: "Banco Mundial",
        source_id: "11",
        title: "La calidad de la educación en Colombia",
        access: "free",
        access_label: "Gratis",
        venue: "Banco Mundial",
        url: "http://documents.worldbank.org/curated/en/11",
        free_url: "http://documents.worldbank.org/11.pdf",
        in_library: ["DOC-900"],
      }),
      result({
        number: 3,
        source_id: "W3",
        title: "Un trabajo cerrado",
        access: "no_known_free_copy",
        access_label: "Sin copia gratuita conocida",
        doi: "10.1234/z",
        doi_url: "https://doi.org/10.1234/z",
        url: "https://editorial.example/z",
        free_url: null,
      }),
    ],
    possible_duplicates: 0,
    notes: [],
    attribution: "Datos de OpenAlex (openalex.org), CC0, y del Banco Mundial (Documents & Reports).",
    ...over,
  };
}

async function searchFor(text: string) {
  await userEvent.type(screen.getByLabelText("Tema de búsqueda"), text);
  await userEvent.click(screen.getByRole("button", { name: "Buscar en internet" }));
}

describe("lógica de Buscar fuentes", () => {
  it("con todas las fuentes no las nombra; con una, sí", () => {
    expect(sourcesPath("calidad educación", ["openalex", "worldbank"])).toBe("/sources/search?q=calidad+educaci%C3%B3n&limit=20");
    expect(sourcesPath("x", ["worldbank"])).toBe("/sources/search?q=x&limit=20&source=worldbank");
  });

  it("cuenta y filtra por acceso y por fuente", () => {
    const rs = response().results;
    expect([...accessCounts(rs)]).toEqual([["legal_free_copy", 1], ["free", 1], ["no_known_free_copy", 1]]);
    const onlyFree = filterResults(rs, new Set(["free"]), new Set(["openalex", "worldbank"]));
    expect(onlyFree.map((r) => r.title)).toEqual(["La calidad de la educación en Colombia"]);
    const onlyOa = filterResults(rs, new Set(["free", "legal_free_copy", "no_known_free_copy"]), new Set(["openalex"]));
    expect(onlyOa).toHaveLength(2);
  });

  it("abrevia la lista de autores", () => {
    expect(authorsText(result({ authors: ["A", "B", "C", "D"], more_authors: 6 }))).toBe("A; B; C y 7 más");
    expect(authorsText(result({ authors: [] }))).toBeNull();
  });

  it("explica cada fuente: total, cuántos se muestran o por qué falló", () => {
    expect(statusText(OA_OK)).toBe("OpenAlex: 361.719 resultados; se muestran los 20 primeros");
    expect(statusText({ ...WB_OK, total: 3, returned: 3 })).toBe("Banco Mundial: 3 resultados");
    expect(statusText({ ...WB_OK, total: 0, returned: 0 })).toBe("Banco Mundial: ningún resultado");
    expect(statusText({ ...WB_OK, status: "error", message: "El Banco Mundial no respondió a tiempo." })).toBe(
      "Banco Mundial: El Banco Mundial no respondió a tiempo.",
    );
  });

  it("un trabajo sin copia gratuita enlaza a dónde conseguirlo, y el DOI aparte", () => {
    const closed = response().results[2];
    expect(resultLinks(closed)).toEqual([
      { href: "https://editorial.example/z", label: "Ver dónde conseguirlo" },
      { href: "https://doi.org/10.1234/z", label: "DOI 10.1234/z" },
    ]);
  });

  it("idioma y tipo en español; los tipos del Banco Mundial se dejan como vienen", () => {
    expect(languageName("es")).toBe("español");
    expect(languageName("Spanish")).toBe("español");
    expect(languageName("Klingon")).toBe("Klingon");
    expect(languageName(null)).toBeNull();
    expect(typeName(result({ doc_type: "preprint" }))).toBe("preimpresión");
    const wb = result({ doc_type: "Report", source: "worldbank", source_name: "Banco Mundial" });
    expect(typeName(wb)).toBe("Report");
  });

  it("los posibles duplicados se pueden ocultar, y se dice con cuál se parecen", () => {
    const dup = result({ number: 2, source_id: "W2", duplicate: { of: 1, reason: "same_title_year", label: "mismo título y año" } });
    const rs = [result(), dup];
    const all = new Set(["free", "legal_free_copy", "no_known_free_copy"] as const);
    const both = new Set(["openalex", "worldbank"] as const);
    expect(filterResults(rs, new Set(all), new Set(both))).toHaveLength(2);
    expect(filterResults(rs, new Set(all), new Set(both), true).map((r) => r.number)).toEqual([1]);
    expect(duplicateOfText(dup, rs)).toBe("n.º 1 (OpenAlex)");
    expect(duplicateOfText(result(), rs)).toBeNull();
    expect(summaryText(rs, 1)).toBe("2 resultados · 1 marcado como posible duplicado");
    expect(summaryText(rs, 0)).toBe("2 resultados · ninguno marcado como posible duplicado");
  });

  it("no repite un enlace igual", () => {
    const same = result({ free_url: "https://a.example/x.pdf", url: "https://a.example/x.pdf" });
    expect(resultLinks(same).map((l) => l.label)).toEqual(["Abrir la copia gratuita"]);
  });
});

describe("Buscar fuentes en internet", () => {
  it("busca en las dos fuentes y muestra cada hallazgo con su acceso en texto", async () => {
    const { api, calls } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    await searchFor("calidad de la educación");
    const cards = await screen.findAllByRole("article");
    expect(calls[0].url.searchParams.get("q")).toBe("calidad de la educación");
    expect(calls[0].url.searchParams.getAll("source")).toEqual([]);
    expect(cards).toHaveLength(3);
    expect(within(cards[0]).getByText("Versión gratuita legal")).toBeTruthy();
    expect(within(cards[1]).getByText("Gratis")).toBeTruthy();
    expect(within(cards[1]).getByText("Ya está en tu biblioteca · DOC-900")).toBeTruthy();
    const closed = within(cards[2]).getByText("Sin copia gratuita conocida");
    expect(closed.className).toContain("access-no_known_free_copy"); // borde discontinuo
    expect(screen.getByText("OpenAlex: 361.719 resultados; se muestran los 20 primeros")).toBeTruthy();
  });

  it("los enlaces abren en otra pestaña sin vínculo con la aplicación", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    const links = within((await screen.findAllByRole("article"))[2]).getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual([
      "Ver dónde conseguirlo (se abre en otra pestaña)",
      "DOI 10.1234/z (se abre en otra pestaña)",
    ]);
    for (const a of links) {
      expect(a.getAttribute("target")).toBe("_blank");
      expect(a.getAttribute("rel")).toBe("noopener noreferrer");
    }
  });

  it("los filtros de acceso ocultan y muestran, con el estado en el botón", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    await screen.findAllByRole("article");
    const closed = screen.getByRole("button", { name: "Sin copia gratuita conocida (1)" });
    expect(closed.getAttribute("aria-pressed")).toBe("true");
    await userEvent.click(closed);
    expect(closed.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(screen.getByText("Se muestran 2 de 3 resultados (filtros activos).")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Banco Mundial" }));
    expect(screen.getAllByRole("article")).toHaveLength(1);
  });

  it("una fuente que falla se dice, y los hallazgos de la otra salen igual", async () => {
    const failed: SourceStatus = { ...WB_OK, status: "error", total: null, returned: 0, message: "El Banco Mundial no respondió a tiempo." };
    const body = response({ sources: [OA_OK, failed], results: [result()] });
    const { api } = fakeApi({ "GET /sources/search": () => json(200, body) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    expect(await screen.findByText("Banco Mundial: El Banco Mundial no respondió a tiempo.")).toBeTruthy();
    expect(screen.getAllByRole("article")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "OpenAlex" })).toBeNull(); // con una sola fuente no hay filtro de fuente
  });

  it("se puede buscar en una sola fuente", async () => {
    const { api, calls } = fakeApi({ "GET /sources/search": () => json(200, response({ sources: [WB_OK], results: [] })) });
    render(<Sources api={api} />);
    await userEvent.click(screen.getByRole("checkbox", { name: /OpenAlex/ }));
    await searchFor("calidad");
    await screen.findByText(/No se encontró nada/);
    expect(calls[0].url.searchParams.getAll("source")).toEqual(["worldbank"]);
  });

  it("no busca sin palabras ni sin fuentes, y lo dice", async () => {
    const { api, calls } = fakeApi({});
    render(<Sources api={api} />);
    await userEvent.click(screen.getByRole("button", { name: "Buscar en internet" }));
    expect(screen.getByRole("alert").textContent).toBe("Escribe qué quieres buscar.");
    await userEvent.click(screen.getByRole("checkbox", { name: /OpenAlex/ }));
    await userEvent.click(screen.getByRole("checkbox", { name: /Banco Mundial/ }));
    await searchFor("calidad");
    expect(screen.getByRole("alert").textContent).toBe("Elige al menos una fuente.");
    expect(calls).toHaveLength(0);
  });

  it("muestra el aviso de la API y la atribución de los datos", async () => {
    const note = "OpenAlex se consulta sin clave: comparte un límite diario con otros usuarios de este servidor.";
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response({ notes: [note] })) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    expect(await screen.findByText(note)).toBeTruthy();
    expect(screen.getByText(/Datos de OpenAlex \(openalex\.org\), CC0/)).toBeTruthy();
  });

  it("un error de la API se muestra en español", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(400, { error: "Escribe qué quieres buscar." }) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    expect((await screen.findByRole("alert")).textContent).toBe("Escribe qué quieres buscar.");
  });

  it("un posible duplicado se muestra con su motivo, lleva al parecido y se puede ocultar", async () => {
    const dup = result({
      number: 2,
      source_id: "W2",
      access: "free",
      access_label: "Gratis",
      duplicate: { of: 1, reason: "same_title_year", label: "mismo título y año" },
    });
    const body = response({ results: [result(), dup, { ...response().results[1], number: 3 }], possible_duplicates: 1 });
    const { api } = fakeApi({ "GET /sources/search": () => json(200, body) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    const cards = await screen.findAllByRole("article");
    expect(cards).toHaveLength(3);
    expect(screen.getByText("3 resultados · 1 marcado como posible duplicado", { exact: false })).toBeTruthy();
    const note = within(cards[1]).getByText(/Posible duplicado/);
    expect(note.textContent).toBe("Posible duplicado del n.º 1 (OpenAlex): mismo título y año");
    expect(within(cards[0]).getByText("Fuente: OpenAlex", { exact: false })).toBeTruthy();
    await userEvent.click(within(cards[1]).getByRole("button", { name: "Ir al n.º 1" }));
    expect(document.activeElement).toBe(cards[0]);
    const hide = screen.getByRole("button", { name: "Ocultar posibles duplicados (1)" });
    expect(hide.getAttribute("aria-pressed")).toBe("false");
    await userEvent.click(hide);
    expect(hide.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(screen.getByText("Se muestran 2 de 3 resultados (filtros activos).")).toBeTruthy();
  });

  it("sin posibles duplicados no hay botón para ocultarlos", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    await screen.findAllByRole("article");
    expect(screen.queryByRole("button", { name: /Ocultar posibles duplicados/ })).toBeNull();
  });

  it("un hallazgo sin título lo dice", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response({ results: [result({ title: null })] })) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    expect(await screen.findByText("[sin título en la fuente]")).toBeTruthy();
  });
});
