// Búsqueda web en «Buscar fuentes» (CLAUDE.md §21, tarea 1): grupos de sitios, contador del mes y cupo agotado.
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Sources } from "./Sources";
import {
  ALL_SOURCE_IDS,
  metaText,
  publishedText,
  resetsOnText,
  scholarUrl,
  SOURCES,
  sourcesPath,
  usageText,
  visibleStatuses,
  WEB_GROUPS,
  webCredits,
} from "./sourcesLogic";
import { fakeApi, json } from "./testing";
import type { SourceResult, SourcesResponse, SourceStatus, WebInfo, WebUsage } from "./types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ACADEMIC = SOURCES.map((s) => s.id);
const USAGE: WebUsage = {
  provider: "tavily",
  origin: "system",
  used: 3,
  limit: 1000,
  remaining_credits: 997,
  credits_per_search: 3,
  remaining_searches: 332,
  month: "2026-12",
  resets_on: "2027-01-01",
};
const PRIVACY = "Las búsquedas web se envían a Tavily (o, si se acaba su cupo, a Brave), que puede guardarlas y usarlas para entrenar sus modelos.";
const INFO: WebInfo = {
  configured: true,
  brave: false,
  groups: [
    { key: "web_gov", label: "Gobierno de Colombia", sites: [{ domain: "mineducacion.gov.co", name: "Ministerio de Educación Nacional (MEN)", priority: true }, { domain: "dane.gov.co", name: "DANE", priority: false }] },
    { key: "web_org", label: "Organismos y fundaciones", sites: [{ domain: "iadb.org", name: "BID", priority: true }] },
    { key: "web_press", label: "Prensa y revistas", sites: [{ domain: "eltiempo.com", name: "El Tiempo", priority: true }] },
  ],
  usage: USAGE,
  privacy: PRIVACY,
};

function webResult(over: Partial<SourceResult> = {}): SourceResult {
  return {
    number: 1,
    source: "web_gov",
    source_name: "Web · Gobierno de Colombia",
    source_id: "https://www.mineducacion.gov.co/p1",
    title: "Página del MEN sobre calidad",
    authors: [],
    more_authors: 0,
    year: 2019,
    venue: "Ministerio de Educación Nacional (MEN)",
    doc_type: null,
    language: null,
    doi: null,
    doi_url: null,
    access: "not_stated",
    access_label: "Acceso no indicado por la fuente",
    url: "https://www.mineducacion.gov.co/p1",
    free_url: null,
    in_library: [],
    duplicate: null,
    doc_group: null,
    doc_group_label: null,
    other_copies: [],
    publisher_url: null,
    found_with: ["es"],
    snippet: "Un fragmento corto.",
    published: "2019-08-20",
    ...over,
  };
}

const GOV_OK: SourceStatus = { source: "web_gov", name: "Web · Gobierno de Colombia", status: "ok", total: null, returned: 1, message: null, provider: "tavily" };

function response(over: Partial<SourcesResponse> = {}): SourcesResponse {
  return {
    query: "calidad",
    sources: [GOV_OK],
    results: [webResult()],
    worldbank_scope: "all",
    possible_duplicates: 0,
    manual_links: [],
    english: { query: "", origin: "glossary", searched: false, proposed: [], dropped: [], kept: [], notices: [] },
    notes: [],
    attribution: "Datos de OpenAlex. Búsqueda web: Tavily (tavily.com).",
    web: { configured: true, asked: true, english: false, provider: "tavily", quota_exhausted: false, notice: null, usage: { ...USAGE, used: 6, remaining_credits: 994, remaining_searches: 331 }, privacy: PRIVACY },
    ...over,
  };
}

describe("lógica de la búsqueda web", () => {
  it("tres grupos de sitios, aparte de las cuatro fuentes académicas", () => {
    expect(WEB_GROUPS.map((g) => g.id)).toEqual(["web_gov", "web_org", "web_press"]);
    expect(ALL_SOURCE_IDS).toEqual([...ACADEMIC, "web_gov", "web_org", "web_press"]);
  });

  it("la dirección nombra las fuentes salvo si son las cuatro académicas, y la web en inglés solo si se pide", () => {
    const all = [...ALL_SOURCE_IDS];
    expect(sourcesPath("x", ACADEMIC)).toBe("/sources/search?q=x&limit=20");
    expect(sourcesPath("x", all)).toBe(
      "/sources/search?q=x&limit=20&source=openalex&source=worldbank&source=eric&source=lareferencia&source=web_gov&source=web_org&source=web_press",
    );
    expect(sourcesPath("x", ["openalex", "web_press"], 20, "all", { search: true }, { webEnglish: true })).toBe(
      "/sources/search?q=x&limit=20&source=openalex&source=web_press&web_english=true",
    );
    // sin grupos web, la casilla de la web en inglés no cuenta; sin inglés, tampoco
    expect(sourcesPath("x", ACADEMIC, 20, "all", { search: true }, { webEnglish: true })).toBe("/sources/search?q=x&limit=20");
    expect(sourcesPath("x", ["web_gov"], 20, "all", { search: false }, { webEnglish: true })).toBe(
      "/sources/search?q=x&limit=20&source=web_gov&english=false",
    );
  });

  it("créditos de una búsqueda: uno por grupo, el doble con el inglés", () => {
    expect(webCredits(3, false)).toBe(3);
    expect(webCredits(2, true)).toBe(4);
    expect(webCredits(0, true)).toBe(0);
  });

  it("cuántas búsquedas quedan, según Tavily o contadas por el sistema, y cuándo vuelven", () => {
    expect(resetsOnText("2027-01-01")).toBe("1 de enero");
    expect(resetsOnText("2027-03-01")).toBe("1 de marzo");
    expect(usageText(USAGE)).toBe(
      "Quedan unas 332 búsquedas web este mes (997 de 1.000 créditos, contados por este sistema). Vuelven el 1 de enero.",
    );
    expect(usageText({ ...USAGE, origin: "tavily", remaining_searches: 1, remaining_credits: 3 })).toBe(
      "Queda 1 búsqueda web este mes (3 de 1.000 créditos, según Tavily). Vuelven el 1 de enero.",
    );
    expect(usageText({ ...USAGE, remaining_searches: 0, remaining_credits: 2 })).toBe(
      "No quedan búsquedas web con los tres grupos este mes (2 de 1.000 créditos, contados por este sistema). Vuelven el 1 de enero.",
    );
  });

  it("la fecha de una página en español, y la plataforma con la fecha en la tarjeta", () => {
    expect(publishedText("2019-08-20")).toBe("20 de agosto de 2019");
    expect(publishedText("2019-13-01")).toBeNull();
    expect(publishedText(null)).toBeNull();
    expect(metaText(webResult())).toBe("Ministerio de Educación Nacional (MEN) · 20 de agosto de 2019");
    expect(metaText(webResult({ published: null, year: null }))).toBe("Ministerio de Educación Nacional (MEN)");
  });

  it("sin Google Académico para una página web; los grupos sin cupo no repiten su aviso", () => {
    expect(scholarUrl(webResult())).toBeNull();
    const quota: SourceStatus = { ...GOV_OK, status: "quota", message: "Se acabaron…", provider: null };
    expect(visibleStatuses([GOV_OK, quota])).toEqual([GOV_OK]);
  });
});

function setup(info: WebInfo | null = INFO, body: SourcesResponse = response()) {
  const { api, calls } = fakeApi({
    "GET /sources/web": () => (info ? json(200, info) : json(503, { error: "No disponible." })),
    "GET /sources/search": () => json(200, body),
  });
  render(<Sources api={api} />);
  return { calls };
}

async function search(text = "calidad") {
  await userEvent.type(screen.getByRole("searchbox", { name: "Tema de búsqueda" }), text);
  await userEvent.click(screen.getByRole("button", { name: "Buscar en internet" }));
}

describe("pantalla con la búsqueda web", () => {
  it("muestra los tres grupos marcados, el inglés de la web apagado, lo que queda y la privacidad", async () => {
    setup();
    const group = await screen.findByRole("group", { name: "Web: sitios institucionales y prensa" });
    for (const label of ["Gobierno de Colombia", "Organismos y fundaciones", "Prensa y revistas"]) {
      expect((within(group).getByRole("checkbox", { name: new RegExp(label) }) as HTMLInputElement).checked).toBe(true);
    }
    expect((within(group).getByRole("checkbox", { name: /Buscar también en inglés en la web/ }) as HTMLInputElement).checked).toBe(false);
    expect(within(group).getByText(/Cada búsqueda gasta 3 créditos/)).toBeTruthy();
    expect(within(group).getByText(/Quedan unas 332 búsquedas web este mes/)).toBeTruthy();
    expect(within(group).getByText(/entrenar sus modelos/)).toBeTruthy();
    await userEvent.click(within(group).getByText("Ver los sitios incluidos"));
    expect(within(group).getByText(/Ministerio de Educación Nacional \(MEN\)/)).toBeTruthy();
    expect(within(group).getAllByText("prioridad").length).toBeGreaterThan(0);
  });

  it("los créditos cambian con los grupos y con el inglés", async () => {
    setup();
    const group = await screen.findByRole("group", { name: "Web: sitios institucionales y prensa" });
    await userEvent.click(within(group).getByRole("checkbox", { name: /Prensa y revistas/ }));
    expect(within(group).getByText(/Cada búsqueda gasta 2 créditos/)).toBeTruthy();
    await userEvent.click(within(group).getByRole("checkbox", { name: /Buscar también en inglés en la web/ }));
    expect(within(group).getByText(/Cada búsqueda gasta 4 créditos/)).toBeTruthy();
  });

  it("la búsqueda pide todas las fuentes y no pide la web en inglés por defecto", async () => {
    const { calls } = setup();
    await screen.findByRole("group", { name: "Web: sitios institucionales y prensa" });
    await search();
    const call = calls.find((c) => c.url.pathname === "/sources/search");
    expect(call?.url.searchParams.getAll("source")).toEqual(ALL_SOURCE_IDS);
    expect(call?.url.searchParams.get("web_english")).toBeNull();
  });

  it("sin grupos web elegidos, la búsqueda nombra solo las académicas", async () => {
    const { calls } = setup();
    const group = await screen.findByRole("group", { name: "Web: sitios institucionales y prensa" });
    for (const g of WEB_GROUPS) await userEvent.click(within(group).getByRole("checkbox", { name: new RegExp(g.label) }));
    expect(within(group).getByText(/No se buscará en la web/)).toBeTruthy();
    await search();
    const call = calls.find((c) => c.url.pathname === "/sources/search");
    expect(call?.url.searchParams.getAll("source")).toEqual([]); // las cuatro académicas: sin nombrarlas
  });

  it("cada resultado web muestra título, enlace, fragmento, fecha y plataforma, y el contador se actualiza", async () => {
    setup();
    await screen.findByRole("group", { name: "Web: sitios institucionales y prensa" });
    await search();
    const card = await screen.findByRole("article", { name: /Página del MEN sobre calidad/ });
    expect(within(card).getByText("Un fragmento corto.")).toBeTruthy();
    expect(within(card).getByText("Ministerio de Educación Nacional (MEN) · 20 de agosto de 2019")).toBeTruthy();
    expect(within(card).getByText("Acceso no indicado por la fuente")).toBeTruthy();
    expect(within(card).getByRole("link", { name: /Ver en la fuente/ }).getAttribute("href")).toBe("https://www.mineducacion.gov.co/p1");
    expect(within(card).queryByRole("link", { name: /Google Académico/ })).toBeNull();
    expect(screen.getByText(/Quedan unas 331 búsquedas web este mes/)).toBeTruthy();
  });

  it("sin cupo: un solo aviso y las demás fuentes siguen", async () => {
    const quota = (source: SourceStatus["source"], name: string): SourceStatus => ({ source, name, status: "quota", total: null, returned: 0, message: "Se acabaron las búsquedas web de este mes; vuelven el 1.º", provider: null });
    const OA: SourceStatus = { source: "openalex", name: "OpenAlex", status: "ok", total: 10, returned: 0, message: null };
    setup(INFO, response({
      sources: [OA, quota("web_gov", "Web · Gobierno de Colombia"), quota("web_org", "Web · Organismos y fundaciones"), quota("web_press", "Web · Prensa y revistas")],
      results: [],
      web: { configured: true, asked: true, english: false, provider: null, quota_exhausted: true, notice: "Se acabaron las búsquedas web de este mes; vuelven el 1.º", usage: { ...USAGE, remaining_searches: 0 }, privacy: PRIVACY },
    }));
    await screen.findByRole("group", { name: "Web: sitios institucionales y prensa" });
    await search();
    expect(await screen.findAllByText("Se acabaron las búsquedas web de este mes; vuelven el 1.º")).toHaveLength(1);
    expect(screen.getByText(/OpenAlex: 10 resultados/)).toBeTruthy();
  });

  it("si respondió Brave, lo dice", async () => {
    setup(INFO, response({ web: { ...response().web!, provider: "brave" } }));
    await screen.findByRole("group", { name: "Web: sitios institucionales y prensa" });
    await search();
    expect(await screen.findByText(/Tavily se quedó sin cupo este mes: la búsqueda web la hizo Brave/)).toBeTruthy();
  });

  it("sin la web configurada en el servidor no se ofrece", async () => {
    setup({ ...INFO, configured: false, usage: null });
    expect(await screen.findByText(/La búsqueda web no está configurada en este servidor/)).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Web: sitios institucionales y prensa" })).toBeNull();
  });

  it("si no se pudo saber, tampoco se ofrece ni se piden grupos web", async () => {
    const { calls } = setup(null);
    await search();
    const call = calls.find((c) => c.url.pathname === "/sources/search");
    expect(call?.url.searchParams.getAll("source")).toEqual([]);
    expect(screen.queryByRole("group", { name: "Web: sitios institucionales y prensa" })).toBeNull();
  });
});

describe("opciones de «Buscar fuentes»", () => {
  it("van en un recuadro con un resumen: fuentes, grupos de la web e idioma", async () => {
    setup();
    await screen.findByRole("group", { name: "Web: sitios institucionales y prensa" });
    const box = screen.getByText(/^Opciones de búsqueda/).closest("details")!;
    expect(box.open).toBe(true);
    const summary = box.querySelector("summary")!;
    expect(summary.textContent).toBe("Opciones de búsqueda: 4 fuentes · web: 3 grupos · también en inglés");
    await userEvent.click(screen.getByRole("checkbox", { name: /ERIC/ }));
    await userEvent.click(screen.getByRole("checkbox", { name: /Prensa y revistas/ }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Buscar también en inglés" }));
    expect(summary.textContent).toBe("Opciones de búsqueda: 3 fuentes · web: 2 grupos · solo en español");
  });

  it("sin búsqueda web configurada el resumen no la nombra; en pantalla estrecha empieza cerrado", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("max-width"), media: query, addEventListener() {}, removeEventListener() {} }));
    setup(null);
    const box = screen.getByText(/^Opciones de búsqueda/).closest("details")!;
    expect(box.open).toBe(false);
    expect(box.querySelector("summary")!.textContent).toBe("Opciones de búsqueda: 4 fuentes · también en inglés");
    expect(screen.getByRole("searchbox", { name: "Tema de búsqueda" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Buscar en internet" })).toBeTruthy();
  });
});
