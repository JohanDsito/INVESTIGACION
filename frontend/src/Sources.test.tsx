import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { Sources } from "./Sources";
import {
  ACCESS_LABELS,
  ACCESS_ORDER,
  accessCounts,
  archiveUrl,
  authorsText,
  copyLabel,
  duplicateOfText,
  filterResults,
  foundWithText,
  groupCounts,
  languageCounts,
  languageName,
  sourceIsOk,
  resultLinks,
  scholarUrl,
  SOURCES,
  sourcesPath,
  statusText,
  summaryText,
  typeName,
} from "./sourcesLogic";
import { fakeApi, json } from "./testing";
import type { EnglishBlock, SourceResult, SourcesResponse, SourceStatus } from "./types";

afterEach(cleanup);

// La pantalla pide también «GET /sources/web» al abrirse (§21): las pruebas miran solo las búsquedas.
const searches = (calls: { url: URL }[]) => calls.filter((c) => c.url.pathname === "/sources/search");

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
    doc_group: null,
    doc_group_label: null,
    other_copies: [],
    publisher_url: null,
    found_with: ["es"],
    ...over,
  };
}

const OA_OK: SourceStatus = { source: "openalex", name: "OpenAlex", status: "ok", total: 361719, returned: 20, message: null };
const WB_OK: SourceStatus = { source: "worldbank", name: "Banco Mundial", status: "ok", total: 76, returned: 20, message: null };
const NOT_SEARCHED: EnglishBlock = {
  query: "",
  origin: "glossary",
  searched: false,
  proposed: [],
  dropped: [],
  kept: [],
  notices: ["No se hizo la búsqueda en inglés: ninguna palabra de la consulta está en el glosario."],
};
const CEPAL_LINK = {
  key: "cepal",
  label: "Buscar en el repositorio de la CEPAL",
  url: "https://repositorio.cepal.org/search?query=calidad",
};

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
        doc_group: "study",
        doc_group_label: "Estudio o informe",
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
    worldbank_scope: "all",
    possible_duplicates: 0,
    manual_links: [CEPAL_LINK],
    english: NOT_SEARCHED,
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
    expect(sourcesPath("calidad educación", ["openalex", "worldbank", "eric", "lareferencia"])).toBe(
      "/sources/search?q=calidad+educaci%C3%B3n&limit=20",
    );
    expect(sourcesPath("x", ["openalex", "worldbank"])).toBe("/sources/search?q=x&limit=20&source=openalex&source=worldbank");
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

  it("el Banco Mundial: qué traer va en la dirección solo si no es «Todo» y se busca en el Banco Mundial", () => {
    expect(sourcesPath("x", ["openalex", "worldbank", "eric", "lareferencia"], 20, "studies")).toBe("/sources/search?q=x&limit=20&wb_scope=studies");
    expect(sourcesPath("x", ["openalex", "worldbank", "eric", "lareferencia"], 20, "all")).toBe("/sources/search?q=x&limit=20");
    expect(sourcesPath("x", ["openalex"], 20, "studies")).toBe("/sources/search?q=x&limit=20&source=openalex");
    expect(statusText(WB_OK, "studies")).toBe("Banco Mundial (solo estudios e informes): 76 resultados; se muestran los 20 primeros");
    expect(statusText(OA_OK, "studies")).toBe("OpenAlex: 361.719 resultados; se muestran los 20 primeros");
  });

  it("cuenta y filtra los tipos del Banco Mundial sin tocar OpenAlex", () => {
    const wb = (n: number, g: "study" | "project_admin") =>
      result({ number: n, source: "worldbank", source_name: "Banco Mundial", source_id: String(n), access: "free", doc_group: g });
    const rs = [result(), wb(2, "study"), wb(3, "project_admin"), wb(4, "project_admin")];
    expect([...groupCounts(rs)]).toEqual([["study", 1], ["project_admin", 2]]);
    const access = new Set(["free", "legal_free_copy"] as const);
    const both = new Set(["openalex", "worldbank"] as const);
    const noAdmin = filterResults(rs, new Set(access), new Set(both), false, new Set(["study", "project_evaluation", "other"] as const));
    expect(noAdmin.map((r) => r.number)).toEqual([1, 2]);
  });

  it("si un enlace no abre: archivo web de la copia (no del DOI) y el título en Google Académico", () => {
    expect(archiveUrl(result())).toBe("https://web.archive.org/web/https://repo.example/a.pdf");
    expect(archiveUrl(result({ free_url: null }))).toBe("https://web.archive.org/web/https://ideas.example/x");
    expect(archiveUrl(result({ free_url: null, url: "https://doi.org/10.1/x" }))).toBeNull();
    expect(scholarUrl(result())).toBe(
      "https://scholar.google.com/scholar?q=%22Determinantes%20de%20la%20calidad%20de%20la%20educaci%C3%B3n%22",
    );
    expect(scholarUrl(result({ title: null }))).toBeNull();
    expect(copyLabel({ url: "u", host: "repo.uni.example", name: "Repositorio Uni", version: "versión aceptada" })).toBe(
      "Repositorio Uni (repo.uni.example) · versión aceptada",
    );
    expect(copyLabel({ url: "u", host: "repo.uni.example", name: null, version: null })).toBe("repo.uni.example");
  });

  it("no repite un enlace igual", () => {
    const same = result({ free_url: "https://a.example/x.pdf", url: "https://a.example/x.pdf" });
    expect(resultLinks(same).map((l) => l.label)).toEqual(["Abrir la copia gratuita"]);
  });
});

describe("lógica de ERIC y LA Referencia (§18)", () => {
  it("las cuatro fuentes están marcadas por defecto", () => {
    expect(SOURCES.map((s) => s.id)).toEqual(["openalex", "worldbank", "eric", "lareferencia"]);
  });

  it("«Acceso no indicado por la fuente» se cuenta y se filtra como los demás", () => {
    const rs = [result({ access: "not_stated", access_label: "Acceso no indicado por la fuente" }), result({ number: 2 })];
    expect(ACCESS_ORDER).toContain("not_stated");
    expect(ACCESS_LABELS.not_stated).toBe("Acceso no indicado por la fuente");
    expect(filterResults(rs, new Set(["legal_free_copy"]), new Set(["openalex"]))).toHaveLength(1);
  });

  it("ERIC sin copia enlaza a su ficha, a la editorial y al DOI", () => {
    const r = result({
      source: "eric",
      source_name: "ERIC",
      access: "not_stated",
      free_url: null,
      url: "https://eric.ed.gov/?id=EJ1",
      publisher_url: "https://editorial.example/libro",
      doi: "10.1/x",
      doi_url: "https://doi.org/10.1/x",
    });
    expect(resultLinks(r)).toEqual([
      { href: "https://eric.ed.gov/?id=EJ1", label: "Ver en la fuente" },
      { href: "https://editorial.example/libro", label: "Ver en la editorial" },
      { href: "https://doi.org/10.1/x", label: "DOI 10.1/x" },
    ]);
  });

  it("tipos de ERIC y de LA Referencia en español; los que no se conocen, como vienen", () => {
    const eric = (doc_type: string) => typeName(result({ source: "eric", doc_type }));
    const lar = (doc_type: string) => typeName(result({ source: "lareferencia", doc_type }));
    expect(eric("Journal Articles; Reports - Research")).toBe("artículo de revista; informe de investigación");
    expect(eric("Journal Articles; Something New")).toBe("artículo de revista; Something New");
    expect(lar("masterThesis")).toBe("tesis de maestría");
    expect(lar("doctoralThesis")).toBe("tesis doctoral");
    expect(lar("bookPart")).toBe("capítulo de libro");
    expect(lar("otroTipo")).toBe("otroTipo");
  });

  it("una fuente bloqueada o desactivada dice por qué", () => {
    const blocked: SourceStatus = {
      source: "lareferencia",
      name: "LA Referencia",
      status: "blocked",
      total: null,
      returned: 0,
      message: "LA Referencia rechazó la consulta del sistema (HTTP 403): … no se intenta esquivar.",
    };
    expect(statusText(blocked)).toBe(`LA Referencia: ${blocked.message}`);
    expect(statusText({ ...blocked, status: "disabled", message: "LA Referencia está desactivada." })).toBe(
      "LA Referencia: LA Referencia está desactivada.",
    );
  });
});

describe("Buscar fuentes en internet", () => {
  it("busca en las dos fuentes y muestra cada hallazgo con su acceso en texto", async () => {
    const { api, calls } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    await searchFor("calidad de la educación");
    const cards = await screen.findAllByRole("article");
    expect(searches(calls)[0].url.searchParams.get("q")).toBe("calidad de la educación");
    expect(searches(calls)[0].url.searchParams.getAll("source")).toEqual([]);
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
    const card = (await screen.findAllByRole("article"))[2];
    const links = within(card.querySelector(".actions") as HTMLElement).getAllByRole("link");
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
    expect(searches(calls)[0].url.searchParams.getAll("source")).toEqual(["worldbank", "eric", "lareferencia"]);
  });

  it("no busca sin palabras ni sin fuentes, y lo dice", async () => {
    const { api, calls } = fakeApi({});
    render(<Sources api={api} />);
    await userEvent.click(screen.getByRole("button", { name: "Buscar en internet" }));
    expect(screen.getByRole("alert").textContent).toBe("Escribe qué quieres buscar.");
    for (const name of [/OpenAlex/, /Banco Mundial/, /ERIC/, /LA Referencia/]) {
      await userEvent.click(screen.getByRole("checkbox", { name }));
    }
    await searchFor("calidad");
    expect(screen.getByRole("alert").textContent).toBe("Elige al menos una fuente.");
    expect(searches(calls)).toHaveLength(0);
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

  it("cada resultado del Banco Mundial dice su tipo, y el filtro de tipo lo oculta y lo muestra", async () => {
    const admin = {
      ...response().results[1],
      number: 4,
      source_id: "12",
      title: "Plan de compras",
      in_library: [],
      doc_group: "project_admin" as const,
      doc_group_label: "Documento administrativo de proyecto",
    };
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response({ results: [...response().results, admin] })) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    const cards = await screen.findAllByRole("article");
    expect(within(cards[1]).getByText("Estudio o informe")).toBeTruthy();
    expect(within(cards[3]).getByText("Documento administrativo de proyecto")).toBeTruthy();
    expect(within(cards[0]).queryByText("Estudio o informe")).toBeNull(); // OpenAlex no lo tiene
    const hideAdmin = screen.getByRole("button", { name: "Documento administrativo de proyecto (1)" });
    expect(hideAdmin.getAttribute("aria-pressed")).toBe("true"); // todo se muestra por defecto
    await userEvent.click(hideAdmin);
    expect(hideAdmin.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getAllByRole("article")).toHaveLength(3);
    expect(screen.queryByText("Plan de compras")).toBeNull();
  });

  it("con un solo tipo del Banco Mundial no hay filtro de tipo", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    await screen.findAllByRole("article");
    expect(screen.queryByRole("button", { name: /Estudio o informe \(/ })).toBeNull();
  });

  it("se elige qué traer del Banco Mundial; «Todo» por defecto y solo con el Banco Mundial elegido", async () => {
    const body = response({ worldbank_scope: "studies_evaluations" });
    const { api, calls } = fakeApi({ "GET /sources/search": () => json(200, body) });
    render(<Sources api={api} />);
    expect((screen.getByRole("radio", { name: "Todo" }) as HTMLInputElement).checked).toBe(true);
    await userEvent.click(screen.getByRole("radio", { name: "Estudios y evaluaciones de proyectos" }));
    await searchFor("calidad");
    await screen.findAllByRole("article");
    expect(searches(calls)[0].url.searchParams.get("wb_scope")).toBe("studies_evaluations");
    expect(screen.getByText(/^Banco Mundial \(estudios y evaluaciones de proyectos\): 76 resultados/)).toBeTruthy();
    await userEvent.click(screen.getByRole("checkbox", { name: /Banco Mundial/ }));
    expect(screen.queryByRole("radio", { name: "Todo" })).toBeNull();
  });

  it("cada tarjeta ofrece otras copias, el archivo web y Google Académico, en otra pestaña", async () => {
    const copies = [
      { url: "https://otro.repo.example/1.pdf", host: "otro.repo.example", name: "Repositorio Uno", version: "versión aceptada" },
      { url: "https://arxiv.example/abs/2", host: "arxiv.example", name: null, version: null },
    ];
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response({ results: [result({ other_copies: copies })] })) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    const [card] = await screen.findAllByRole("article");
    expect(screen.getByText(/Si un enlace no abre/)).toBeTruthy();
    await userEvent.click(within(card).getByText("Otras copias (2)"));
    const copy = within(card).getByRole("link", { name: /Repositorio Uno \(otro\.repo\.example\) · versión aceptada/ });
    expect(copy.getAttribute("href")).toBe("https://otro.repo.example/1.pdf");
    const archive = within(card).getByRole("link", { name: /Buscar en el archivo web/ });
    expect(archive.getAttribute("href")).toBe("https://web.archive.org/web/https://repo.example/a.pdf");
    const scholar = within(card).getByRole("link", { name: /Buscar el título en Google Académico/ });
    for (const a of [copy, archive, scholar]) {
      expect(a.getAttribute("target")).toBe("_blank");
      expect(a.getAttribute("rel")).toBe("noopener noreferrer");
    }
  });

  it("sin otras copias no hay lista de copias", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response({ results: [result()] })) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    const [card] = await screen.findAllByRole("article");
    expect(within(card).queryByText(/Otras copias/)).toBeNull();
  });

  it("un hallazgo sin título lo dice", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response({ results: [result({ title: null })] })) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    expect(await screen.findByText("[sin título en la fuente]")).toBeTruthy();
  });

  it("ofrece buscar a mano en la CEPAL, en otra pestaña", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    await screen.findAllByRole("article");
    const box = screen.getByRole("region", { name: "Buscar a mano" });
    const link = within(box).getByRole("link", { name: /Buscar en el repositorio de la CEPAL/ });
    expect(link.getAttribute("href")).toBe("https://repositorio.cepal.org/search?query=calidad");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    expect(within(box).getByText(/no permite consultas automáticas/)).toBeTruthy();
  });

  it("LA Referencia bloqueada se dice, con su enlace para buscar a mano, y lo demás sale igual", async () => {
    const blocked: SourceStatus = {
      source: "lareferencia",
      name: "LA Referencia",
      status: "blocked",
      total: null,
      returned: 0,
      message: "LA Referencia rechazó la consulta del sistema (HTTP 403): no se intenta esquivar.",
    };
    const lar = { key: "lareferencia", label: "Buscar en LA Referencia", url: "https://buscador.lareferencia.info/Search/Results?lookfor=calidad" };
    const body = response({ sources: [OA_OK, WB_OK, blocked], manual_links: [CEPAL_LINK, lar] });
    const { api } = fakeApi({ "GET /sources/search": () => json(200, body) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    const status = await screen.findByText(`LA Referencia: ${blocked.message}`);
    expect(status.className).toContain("notice");
    expect(screen.getAllByRole("article")).toHaveLength(3);
    const link = screen.getByRole("link", { name: /Buscar en LA Referencia/ });
    expect(link.getAttribute("href")).toBe(lar.url);
  });

  it("una tarjeta de ERIC muestra la etiqueta nueva y el enlace de la editorial", async () => {
    const eric = result({
      number: 1,
      source: "eric",
      source_name: "ERIC",
      source_id: "EJ1",
      access: "not_stated",
      access_label: "Acceso no indicado por la fuente",
      doc_type: "Journal Articles",
      language: "English",
      url: "https://eric.ed.gov/?id=EJ1",
      free_url: null,
      publisher_url: "https://editorial.example/libro",
    });
    const ericOk: SourceStatus = { source: "eric", name: "ERIC", status: "ok", total: 149, returned: 1, message: null };
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response({ sources: [OA_OK, ericOk], results: [eric] })) });
    render(<Sources api={api} />);
    await searchFor("quality");
    const [card] = await screen.findAllByRole("article");
    const tag = within(card).getByText("Acceso no indicado por la fuente");
    expect(tag.className).toContain("access-not_stated"); // borde punteado
    expect(within(card).getByRole("link", { name: /Ver en la editorial/ }).getAttribute("href")).toBe("https://editorial.example/libro");
    expect(within(card).getByText(/Fuente: ERIC · artículo de revista · idioma: inglés/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Acceso no indicado por la fuente (1)" })).toBeTruthy();
  });
});

// --- Español e inglés a la vez (CLAUDE.md §19, tarea 5) ---------------------------------------------

const ENGLISH: EnglishBlock = {
  query: "education quality Colombia",
  origin: "glossary",
  searched: true,
  proposed: [{ written: "calidad de la educación", term_es: "calidad de la educación", term_en: "education quality" }],
  dropped: ["gestión"],
  kept: [],
  notices: ["No se incluyó «gestión» en la búsqueda en inglés: no está en el glosario."],
};

function bilingual(over: Partial<SourcesResponse> = {}): SourcesResponse {
  const oa: SourceStatus = {
    ...OA_OK,
    returned: 3,
    languages: [
      { language: "es", query: "gestión calidad de la educación Colombia", status: "ok", total: 361719, returned: 2, message: null },
      { language: "en", query: "education quality Colombia", status: "ok", total: 264763, returned: 2, message: null },
    ],
  };
  return response({
    query: "gestión calidad de la educación Colombia",
    sources: [oa],
    results: [
      result({ number: 1, source_id: "W1", title: "Solo en español", found_with: ["es"] }),
      result({ number: 2, source_id: "W2", title: "Solo en inglés", found_with: ["en"], language: "en" }),
      result({ number: 3, source_id: "W3", title: "En los dos", found_with: ["es", "en"] }),
    ],
    english: ENGLISH,
    ...over,
  });
}

describe("lógica de la búsqueda en dos idiomas", () => {
  it("la dirección: inglés por defecto sin nombrarlo, apagado con english=false, versión corregida en q_en", () => {
    const all: ("openalex" | "worldbank" | "eric" | "lareferencia")[] = ["openalex", "worldbank", "eric", "lareferencia"];
    expect(sourcesPath("calidad", all)).toBe("/sources/search?q=calidad&limit=20");
    expect(sourcesPath("calidad", all, undefined, "all", { search: false })).toBe("/sources/search?q=calidad&limit=20&english=false");
    expect(sourcesPath("calidad", all, undefined, "all", { search: true, query: "school quality" })).toBe(
      "/sources/search?q=calidad&limit=20&q_en=school+quality",
    );
    // apagado, la versión corregida no se envía
    expect(sourcesPath("calidad", all, undefined, "all", { search: false, query: "x" })).toBe("/sources/search?q=calidad&limit=20&english=false");
  });

  it("con qué versión se encontró cada resultado", () => {
    expect(foundWithText(["es"])).toBe("encontrado en español");
    expect(foundWithText(["en"])).toBe("encontrado en inglés");
    expect(foundWithText(["es", "en"])).toBe("encontrado en español y en inglés");
    expect(foundWithText(["en", "es"])).toBe("encontrado en español y en inglés");
  });

  it("cuenta y filtra por idioma de la búsqueda; uno encontrado con las dos sale con cualquiera", () => {
    const rs = bilingual().results;
    expect(languageCounts(rs)).toEqual(new Map([["es", 2], ["en", 2]]));
    const all = new Set(ACCESS_ORDER);
    const sources = new Set(SOURCES.map((s) => s.id));
    const titles = (langs: ("es" | "en")[]) =>
      filterResults(rs, all, sources, false, undefined, new Set(langs)).map((r) => r.title);
    expect(titles(["es"])).toEqual(["Solo en español", "En los dos"]);
    expect(titles(["en"])).toEqual(["Solo en inglés", "En los dos"]);
    expect(titles([])).toEqual([]);
    expect(filterResults(rs, all, sources)).toHaveLength(3); // sin filtro de idioma, todos
  });

  it("la línea de una fuente da los dos totales, o por qué falló cada versión", () => {
    const s = bilingual().sources[0];
    expect(statusText(s)).toBe("OpenAlex: en español, 361.719 resultados; en inglés, 264.763 resultados · se muestran 3");
    expect(sourceIsOk(s)).toBe(true);
    const failed: SourceStatus = {
      ...s,
      languages: [s.languages![0], { ...s.languages![1], status: "error", total: null, returned: 0, message: "OpenAlex no respondió a tiempo." }],
    };
    expect(statusText(failed)).toBe("OpenAlex: en español, 361.719 resultados; en inglés, OpenAlex no respondió a tiempo. · se muestran 3");
    expect(sourceIsOk(failed)).toBe(false);
    // con una sola versión, la línea de siempre
    expect(statusText({ ...OA_OK, languages: [s.languages![0]] })).toBe("OpenAlex: 361.719 resultados; se muestran los 20 primeros");
  });
});

describe("Buscar fuentes en español e inglés", () => {
  it("busca también en inglés por defecto; se puede apagar", async () => {
    const { api, calls } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    const box = screen.getByRole("checkbox", { name: /Buscar también en inglés/ }) as HTMLInputElement;
    expect(box.checked).toBe(true);
    await searchFor("calidad");
    await screen.findAllByRole("article");
    expect(searches(calls)[0].url.searchParams.get("english")).toBeNull();
    await userEvent.click(box);
    await userEvent.click(screen.getByRole("button", { name: "Buscar en internet" }));
    await screen.findAllByRole("article");
    expect(searches(calls)[1].url.searchParams.get("english")).toBe("false");
  });

  it("muestra la versión en inglés, las traducciones propuestas y con qué versión salió cada resultado", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, bilingual()) });
    render(<Sources api={api} />);
    await searchFor("gestión calidad de la educación Colombia");
    const cards = await screen.findAllByRole("article");
    const panel = screen.getByRole("region", { name: "Búsqueda en inglés" });
    expect((within(panel).getByLabelText("Versión en inglés") as HTMLInputElement).value).toBe("education quality Colombia");
    const proposed = within(panel).getByText(/«calidad de la educación» → «education quality»/);
    expect(proposed.closest("li")?.textContent).toContain("traducción propuesta, por revisar");
    expect(within(cards[0]).getByText("encontrado en español")).toBeTruthy();
    expect(within(cards[1]).getByText("encontrado en inglés")).toBeTruthy();
    expect(within(cards[2]).getByText("encontrado en español y en inglés")).toBeTruthy();
    expect(screen.getByText("OpenAlex: en español, 361.719 resultados; en inglés, 264.763 resultados · se muestran 3")).toBeTruthy();
  });

  it("el filtro por idioma de la búsqueda oculta y muestra, con su recuento", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, bilingual()) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    await screen.findAllByRole("article");
    const spanish = screen.getByRole("button", { name: "Encontrados en español (2)" });
    expect(spanish.getAttribute("aria-pressed")).toBe("true");
    await userEvent.click(spanish);
    expect(spanish.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getAllByRole("article").map((a) => within(a).getByRole("heading").textContent)).toEqual(["Solo en inglés", "En los dos"]);
    await userEvent.click(screen.getByRole("button", { name: "Encontrados en inglés (2)" }));
    expect(screen.getByText("Ningún hallazgo cumple los filtros elegidos.")).toBeTruthy();
  });

  it("la versión en inglés se corrige y se vuelve a buscar con ella", async () => {
    const edited = bilingual({ english: { ...ENGLISH, query: "school management quality", origin: "edited", proposed: [], dropped: [], notices: [] } });
    let n = 0;
    const { api, calls } = fakeApi({ "GET /sources/search": () => json(200, n++ === 0 ? bilingual() : edited) });
    render(<Sources api={api} />);
    await searchFor("gestión calidad de la educación Colombia");
    await screen.findAllByRole("article");
    const field = screen.getByLabelText("Versión en inglés");
    await userEvent.clear(field);
    await userEvent.type(field, "school management quality");
    await userEvent.click(screen.getByRole("button", { name: "Buscar con esta versión" }));
    await screen.findByText(/corregida por ti/);
    expect(searches(calls)[1].url.searchParams.get("q")).toBe("gestión calidad de la educación Colombia");
    expect(searches(calls)[1].url.searchParams.get("q_en")).toBe("school management quality");
    // la búsqueda normal vuelve a usar el glosario
    await userEvent.click(screen.getByRole("button", { name: "Buscar en internet" }));
    await screen.findAllByRole("article");
    expect(searches(calls)[2].url.searchParams.get("q_en")).toBeNull();
  });

  it("una palabra fuera del glosario se dice y se puede agregar desde ahí", async () => {
    let posted: unknown = null;
    const entry = { id: 90, term_es: "gestión", term_en: "management", note: null, status: "confirmed" };
    const { api, calls } = fakeApi({
      "GET /sources/search": () => json(200, bilingual()),
      "POST /glossary": (_url, init) => {
        posted = JSON.parse(String(init.body));
        return json(200, entry);
      },
    });
    render(<Sources api={api} />);
    await searchFor("gestión calidad de la educación Colombia");
    await screen.findAllByRole("article");
    expect(screen.getByText("No se incluyó «gestión» en la búsqueda en inglés: no está en el glosario.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Agregar «gestión» al glosario" }));
    const form = screen.getByRole("form", { name: "Agregar «gestión» al glosario" });
    expect(document.activeElement).toBe(within(form).getByLabelText("En inglés"));
    await userEvent.click(within(form).getByRole("button", { name: "Guardar en el glosario" }));
    expect(within(form).getByRole("alert").textContent).toBe("Escribe la traducción al inglés.");
    await userEvent.type(within(form).getByLabelText("En inglés"), "management");
    await userEvent.click(within(form).getByRole("button", { name: "Guardar en el glosario" }));
    expect(await screen.findByText("Se agregó «gestión» → «management» al glosario.", { exact: false })).toBeTruthy();
    expect(posted).toEqual({ term_es: "gestión", term_en: "management", note: null });
    await userEvent.click(screen.getByRole("button", { name: "Buscar de nuevo" }));
    await screen.findAllByRole("article");
    const searches = calls.filter((c) => c.url.pathname === "/sources/search");
    expect(searches).toHaveLength(2);
    expect(searches[1].url.searchParams.get("q")).toBe("gestión calidad de la educación Colombia");
    expect(searches[1].url.searchParams.get("q_en")).toBeNull();
    // la búsqueda nueva empieza con el recuadro limpio
    expect(screen.queryByText(/Se agregó «gestión»/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Buscar de nuevo" })).toBeNull();
  });

  it("sin búsqueda en inglés se dice por qué, sin filtro de idioma ni marca en las tarjetas", async () => {
    const { api } = fakeApi({ "GET /sources/search": () => json(200, response()) });
    render(<Sources api={api} />);
    await searchFor("calidad");
    const cards = await screen.findAllByRole("article");
    expect(screen.getByText("No se hizo la búsqueda en inglés: ninguna palabra de la consulta está en el glosario.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Encontrados en español/ })).toBeNull();
    expect(within(cards[0]).queryByText(/encontrado en/)).toBeNull();
    // se puede escribir la versión en inglés aunque el glosario no dé ninguna
    expect((screen.getByLabelText("Versión en inglés") as HTMLInputElement).value).toBe("");
  });
});
