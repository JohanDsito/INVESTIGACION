import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { SESSION_KEY } from "./session";

const USER = { username: "investigador", display_name: "Investigador Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

type Handler = (init: RequestInit) => Response | Promise<Response>;

function fakeFetch(routes: Record<string, Handler>) {
  const calls: Array<{ key: string; init: RequestInit }> = [];
  const fn = vi.fn(async (path: string, init: RequestInit) => {
    const key = `${init.method} ${path}`;
    calls.push({ key, init });
    const handler = routes[key];
    if (!handler) return json(404, { error: "No existe esa dirección." });
    return handler(init);
  });
  return { fetch: fn as unknown as typeof fetch, calls };
}

function storageWith(token?: string): Storage {
  const s = window.sessionStorage;
  s.clear();
  if (token) s.setItem(SESSION_KEY, JSON.stringify({ token, user: USER }));
  return s;
}

afterEach(() => {
  cleanup();
  window.sessionStorage.clear();
  vi.useRealTimers();
});

describe("inicio de sesión", () => {
  it("sin sesión muestra solo el formulario", () => {
    const { fetch } = fakeFetch({});
    render(<App fetchImpl={fetch} storage={storageWith()} />);
    expect(screen.getByRole("heading", { name: /iniciar sesión/i })).toBeTruthy();
    expect(screen.getByLabelText("Usuario")).toBeTruthy();
    expect(screen.getByLabelText("Contraseña")).toBeTruthy();
    expect(screen.queryByRole("navigation")).toBeNull();
  });

  it("al entrar guarda la sesión y muestra la aplicación", async () => {
    const { fetch, calls } = fakeFetch({
      "POST /auth/login": () => json(200, { token: "t1", user: USER, expires_at: "2027-01-25T00:00:00+00:00" }),
    });
    const storage = storageWith();
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.type(screen.getByLabelText("Usuario"), "investigador");
    await userEvent.type(screen.getByLabelText("Contraseña"), "una clave larga");
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    await screen.findByText("Investigador Pérez");
    expect(screen.getByRole("navigation")).toBeTruthy();
    expect(JSON.parse(calls[0].init.body as string)).toEqual({ username: "investigador", password: "una clave larga" });
    expect(JSON.parse(storage.getItem(SESSION_KEY)!).token).toBe("t1");
  });

  it("con una contraseña incorrecta muestra el error y no entra", async () => {
    const { fetch } = fakeFetch({ "POST /auth/login": () => json(401, { error: "Usuario o contraseña incorrectos." }) });
    const storage = storageWith();
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.type(screen.getByLabelText("Usuario"), "investigador");
    await userEvent.type(screen.getByLabelText("Contraseña"), "mala");
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Usuario o contraseña incorrectos.");
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });

  it("no envía el formulario vacío", async () => {
    const { fetch, calls } = fakeFetch({});
    render(<App fetchImpl={fetch} storage={storageWith()} />);
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect(calls).toHaveLength(0);
    expect(screen.getByRole("alert").textContent).toMatch(/usuario y la contraseña/);
  });
});

describe("sesión guardada", () => {
  it("si sigue valida, entra directamente", async () => {
    const { fetch } = fakeFetch({ "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }) });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    await screen.findByText("Investigador Pérez");
    expect(screen.getByRole("navigation")).toBeTruthy();
  });

  it("si venció, vuelve al inicio de sesión con el aviso y la borra", async () => {
    const { fetch } = fakeFetch({
      "GET /auth/me": () => json(401, { error: "La sesión venció o no es válida. Inicia sesión de nuevo." }),
    });
    const storage = storageWith("viejo");
    render(<App fetchImpl={fetch} storage={storage} />);
    expect((await screen.findByRole("alert")).textContent).toMatch(/venció/);
    expect(screen.getByLabelText("Usuario")).toBeTruthy();
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });

  it("cerrar sesión avisa a la API y vuelve al inicio", async () => {
    const { fetch, calls } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "POST /auth/logout": () => new Response(null, { status: 204 }),
    });
    const storage = storageWith("t1");
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    await screen.findByLabelText("Usuario");
    expect(calls.map((c) => c.key)).toContain("POST /auth/logout");
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });

  it("si la red falla al cerrar sesión, igual sale y borra la sesión", async () => {
    const { fetch } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "POST /auth/logout": () => Promise.reject(new TypeError("Failed to fetch")),
    });
    const storage = storageWith("t1");
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    await screen.findByLabelText("Usuario");
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });

  it("una sesión guardada dañada se descarta", () => {
    const storage = storageWith();
    storage.setItem(SESSION_KEY, "{no es json");
    const { fetch } = fakeFetch({});
    render(<App fetchImpl={fetch} storage={storage} />);
    expect(screen.getByLabelText("Usuario")).toBeTruthy();
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });
});

describe("servidor dormido", () => {
  it("si la respuesta tarda, avisa que está despertando, y el aviso se va al responder", async () => {
    vi.useFakeTimers();
    let answer!: (r: Response) => void;
    const { fetch } = fakeFetch({ "GET /auth/me": () => new Promise<Response>((r) => (answer = r)) });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    expect(screen.queryByText(/Despertando el servidor/)).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    expect(screen.getByRole("status").textContent).toMatch(/Despertando el servidor.*hasta un minuto/);
    await act(async () => {
      answer(json(200, { user: USER, session: { kind: "web" } }));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.queryByText(/Despertando el servidor/)).toBeNull();
    expect(screen.getByText("Investigador Pérez")).toBeTruthy();
  });
});

describe("secciones", () => {
  const DOC = {
    doc_id: "DOC-901", title: "Respuestas", authors: "Bourdieu y Wacquant", year_period: "1995", source_type: null,
    institution: null, corpus_category: null, referenced_period: null, source_file: "respuestas.pdf", page_count: 176,
    printed_page_summary: { needs_review: 9 }, has_pdf: true, created_at: "x", updated_at: "x",
  };

  it("al entrar muestra Mi biblioteca con los documentos, pedidos una sola vez", async () => {
    const { fetch, calls } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 1, documents: [DOC] }),
    });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    expect(await screen.findByRole("heading", { name: "Mi biblioteca" })).toBeTruthy();
    expect(await screen.findByText("Respuestas")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Buscar" }));
    expect(screen.getByRole("heading", { name: "Buscar en mi biblioteca" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Mi biblioteca" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Mi biblioteca" }));
    expect(calls.filter((c) => c.key === "GET /documents")).toHaveLength(1);
  });

  it("al volver a Buscar siguen la consulta y los resultados", async () => {
    const hit = {
      ref: "DOC-901-00001", doc_id: "DOC-901", title: "Respuestas", source_file: "respuestas.pdf", chunk_index: 1,
      source: "exact", source_label: "coincidencia exacta", score: 1, similarity: null, page_label: "p. 44",
      match_pages: [{ pdf_page: 40, printed_page: "44", confidence: "high", needs_review: false, raw: "44", is_sure: true, label: "p. 44" }],
      pages: [], text: "El campo.", highlights: [[3, 8]],
    };
    const { fetch } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 1, documents: [DOC] }),
    });
    const withSearch = vi.fn(async (path: string, init: RequestInit) =>
      path.startsWith("/search?")
        ? json(200, { query: "campo", doc_ids: null, warnings: [], notes: [], synonyms: true, approximate: true, ranked: true,
            order: "relevance", order_label: "por relevancia", total: 1, total_is_upper_bound: false,
            approximate_status: "not_needed", approximate_total: null, hits: [hit] })
        : (fetch as unknown as (p: string, i: RequestInit) => Promise<Response>)(path, init),
    ) as unknown as typeof window.fetch;
    render(<App fetchImpl={withSearch} storage={storageWith("t1")} />);
    await userEvent.click(await screen.findByRole("button", { name: "Buscar" }));
    await userEvent.type(screen.getByLabelText("Buscar en los documentos"), "campo");
    await userEvent.click(screen.getAllByRole("button", { name: "Buscar" }).find((b) => b.getAttribute("type") === "submit")!);
    await screen.findByRole("article");
    await userEvent.click(screen.getByRole("button", { name: "Mi biblioteca" }));
    expect(screen.queryByRole("article")).toBeNull();
    await userEvent.click(screen.getAllByRole("button", { name: "Buscar" })[0]);
    expect(screen.getByRole("article")).toBeTruthy();
    expect((screen.getByLabelText("Buscar en los documentos") as HTMLInputElement).value).toBe("campo");
  });

  it("sin sesión no queda texto de documentos en la página: ni al cerrarla ni si vence (criterio 5)", async () => {
    const hit = {
      ref: "DOC-901-00001", doc_id: "DOC-901", title: "Respuestas", source_file: "respuestas.pdf", chunk_index: 1,
      source: "exact", source_label: "coincidencia exacta", score: 1, similarity: null, page_label: "p. 44",
      match_pages: [], pages: [], text: "Texto del documento que no debe quedar.", highlights: [],
    };
    const searchBody = { query: "campo", doc_ids: null, warnings: [], notes: [], synonyms: true, approximate: true, ranked: true,
      order: "relevance", order_label: "por relevancia", total: 1, total_is_upper_bound: false,
      approximate_status: "not_needed", approximate_total: null, hits: [hit] };
    let expired = false;
    const { fetch } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 1, documents: [DOC] }),
      "POST /auth/logout": () => new Response(null, { status: 204 }),
    });
    const routes = vi.fn(async (path: string, init: RequestInit) =>
      path.startsWith("/search?")
        ? expired ? json(401, { error: "La sesión venció. Vuelve a entrar." }) : json(200, searchBody)
        : (fetch as unknown as (p: string, i: RequestInit) => Promise<Response>)(path, init),
    ) as unknown as typeof window.fetch;

    async function searchOnce() {
      await userEvent.click((await screen.findAllByRole("button", { name: "Buscar" }))[0]);
      const box = screen.getByLabelText("Buscar en los documentos");
      await userEvent.clear(box);
      await userEvent.type(box, "campo");
      await userEvent.click(screen.getAllByRole("button", { name: "Buscar" }).find((b) => b.getAttribute("type") === "submit")!);
    }

    // 1) cerrar sesión
    const first = render(<App fetchImpl={routes} storage={storageWith("t1")} />);
    await searchOnce();
    await screen.findByText("Texto del documento que no debe quedar.");
    await userEvent.click(screen.getByRole("button", { name: "Cerrar sesión" }));
    await screen.findByRole("heading", { name: /iniciar sesión/i });
    expect(document.body.textContent).not.toContain("Texto del documento");
    expect(document.body.textContent).not.toContain("Respuestas");
    first.unmount();

    // 2) la sesión vence en plena consulta: vuelve al inicio y la página tampoco guarda el texto anterior
    render(<App fetchImpl={routes} storage={storageWith("t1")} />);
    await searchOnce();
    await screen.findByText("Texto del documento que no debe quedar.");
    expired = true;
    await searchOnce();
    await screen.findByRole("heading", { name: /iniciar sesión/i });
    expect(document.body.textContent).not.toContain("Texto del documento");
    expect(document.body.textContent).not.toContain("Respuestas");
    expect(window.sessionStorage.getItem(SESSION_KEY)).toBeNull();
  });

  it("«Guardar como evidencia» abre su pantalla, vuelve a los resultados y lleva a Mis evidencias", async () => {
    const hit = {
      ref: "DOC-901-00001", doc_id: "DOC-901", title: "Respuestas", source_file: "respuestas.pdf", chunk_index: 1,
      source: "exact", source_label: "coincidencia exacta", score: 1, similarity: null, page_label: "p. 44",
      match_pages: [{ pdf_page: 40, printed_page: "44", confidence: "high", needs_review: false, raw: "44", is_sure: true, label: "p. 44" }],
      pages: [], text: "El campo es un espacio.", highlights: [[3, 8]],
    };
    const page44 = hit.match_pages[0];
    const saved = {
      evid_id: "EVID-001", doc_id: "DOC-901", title: "Respuestas", source_file: "respuestas.pdf", registered_on: "2026-12-26",
      evidence_status: null, primary_source_consulted: null, quote: "El campo es un espacio.", page_locator: "p. 44",
      claim: null, theory_code: null, hypothesis: null, contrast_doc_id: null, verification_status: "Pendiente",
      support_strength: null, epistemic_risk: null, locator: "respuestas.pdf, PDF p. 40", notes: null, pdf_page_start: 40,
      pdf_page_end: 40, pages: [page44], pages_are_sure: true, has_chunk: true, exported_at: null, discarded: false,
      discarded_at: null, discard_reason: null, created_at: "x", updated_at: "x", verifier_passage: null, verifier_similarity: null,
    };
    const LISTS = {
      evidence_status: ["ED"], primary_source_consulted: [], verification_status: ["Pendiente"], support_strength: [],
      hypotheses: [], epistemic_risks: [], theory_codes: [], evidence_statuses: [], fields: {},
    };
    const routes: Record<string, () => Response> = {
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 1, documents: [DOC] }),
      "GET /lists": () => json(200, LISTS),
      "POST /evidences/locate": () =>
        json(200, { doc_id: "DOC-901", chunk_index: 1, excerpt: "El campo es un espacio.", start: 0, end: 23,
          page_label: "p. 44", pages: [page44], pages_are_sure: true, exact_pages: true, warnings: [] }),
      "POST /evidences": () => json(201, { evidence: saved, warnings: [], changed: [], similarity: null }),
      "GET /evidences": () => json(200, { count: 1, include_discarded: false, evidences: [saved] }),
      "GET /evidences/EVID-001": () => json(200, { ...saved, history: [] }),
    };
    const fetchImpl = vi.fn(async (path: string, init: RequestInit) => {
      if (path.startsWith("/search?"))
        return json(200, { query: "campo", doc_ids: null, warnings: [], notes: [], synonyms: true, approximate: true,
          ranked: true, order: "relevance", order_label: "por relevancia", total: 1, total_is_upper_bound: false,
          approximate_status: "not_needed", approximate_total: null, hits: [hit] });
      const handler = routes[`${init.method} ${path}`];
      return handler ? handler() : json(404, { error: "No existe esa dirección." });
    }) as unknown as typeof window.fetch;
    render(<App fetchImpl={fetchImpl} storage={storageWith("t1")} />);
    await userEvent.click(await screen.findByRole("button", { name: "Buscar" }));
    await userEvent.type(screen.getByLabelText("Buscar en los documentos"), "campo");
    await userEvent.click(screen.getAllByRole("button", { name: "Buscar" }).find((b) => b.getAttribute("type") === "submit")!);
    await userEvent.click(await screen.findByRole("button", { name: "Guardar como evidencia" }));

    expect(screen.getByRole("heading", { name: "Guardar evidencia" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Buscar en mi biblioteca" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Volver a los resultados" }));
    expect(screen.getByRole("heading", { name: "Buscar en mi biblioteca" })).toBeTruthy();
    expect(screen.getByRole("article")).toBeTruthy(); // los resultados siguen

    await userEvent.click(screen.getByRole("button", { name: "Guardar como evidencia" }));
    await userEvent.click(screen.getByRole("button", { name: "Usar todo el fragmento" }));
    await userEvent.click(await screen.findByRole("button", { name: "Guardar evidencia" }));
    await userEvent.click(await screen.findByRole("button", { name: "Ver en Mis evidencias" }));
    expect(await screen.findByRole("region", { name: "EVID-001" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Mis evidencias" }).getAttribute("aria-current")).toBe("page");
  });
});

describe("verificar cita en la aplicación", () => {
  it("la sección muestra el verificador y conserva el resultado al cambiar de pestaña", async () => {
    const { fetch } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 0, documents: [] }),
      "POST /verify": () =>
        json(200, { doc_ids: null, similarity: 0, verdict: "no encontrada: no verificada", verdict_code: "not_found",
          pieces: 1, uses_synonyms: false, matches: [], closest: null }),
    });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    await userEvent.click(await screen.findByRole("button", { name: "Verificar cita" }));
    await userEvent.click(screen.getByLabelText("Cita que quieres verificar"));
    await userEvent.paste("una cita");
    await userEvent.click(screen.getByRole("button", { name: "Verificar" }));
    expect((await screen.findByRole("status")).textContent).toContain("No encontrada: no verificada");
    await userEvent.click(screen.getByRole("button", { name: "Mi biblioteca" }));
    await userEvent.click(screen.getByRole("button", { name: "Verificar cita" }));
    expect(screen.getByRole("status").textContent).toContain("No encontrada: no verificada");
  });

  it("la pestaña «Buscar fuentes» abre la búsqueda en internet y conserva los hallazgos", async () => {
    const { fetch } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 0, documents: [] }),
      "GET /sources/search?q=calidad&limit=20": () =>
        json(200, { query: "calidad", sources: [], results: [], manual_links: [], notes: [], attribution: "Datos de OpenAlex." }),
    });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    await userEvent.click(await screen.findByRole("button", { name: "Buscar fuentes" }));
    expect(screen.getByRole("heading", { name: "Buscar fuentes en internet" })).toBeTruthy();
    await userEvent.type(screen.getByLabelText("Tema de búsqueda"), "calidad");
    await userEvent.click(screen.getByRole("button", { name: "Buscar en internet" }));
    expect(await screen.findByText(/No se encontró nada/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Mi biblioteca" }));
    await userEvent.click(screen.getByRole("button", { name: "Buscar fuentes" }));
    expect(screen.getByText(/No se encontró nada/)).toBeTruthy();
  });

  it("la pestaña «Vocabulario» muestra el glosario y los sinónimos, pedidos al abrirla", async () => {
    const { fetch, calls } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 0, documents: [] }),
      "GET /glossary": () => json(200, { count: 0, proposed: 0, include_deleted: false, entries: [] }),
      "GET /synonyms": () => json(200, { count: 0, include_deleted: false, groups: [] }),
    });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    await screen.findByRole("button", { name: "Vocabulario" });
    expect(calls.some((c) => c.key.startsWith("GET /glossary"))).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Vocabulario" }));
    expect(screen.getByRole("heading", { level: 1, name: "Vocabulario" })).toBeTruthy();
    expect(await screen.findByText(/El glosario está vacío/)).toBeTruthy();
    expect(await screen.findByText(/Todavía no hay grupos de sinónimos/)).toBeTruthy();
  });

  it("al volver a «Vocabulario» se pide de nuevo: muestra lo agregado desde «Buscar fuentes»", async () => {
    let entries: unknown[] = [];
    const { fetch, calls } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 0, documents: [] }),
      "GET /glossary": () => json(200, { count: entries.length, proposed: 0, include_deleted: false, entries }),
      "GET /synonyms": () => json(200, { count: 0, include_deleted: false, groups: [] }),
    });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    await userEvent.click(await screen.findByRole("button", { name: "Vocabulario" }));
    expect(await screen.findByText(/El glosario está vacío/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Buscar fuentes" }));
    entries = [
      { id: 242, term_es: "arquitectura", term_en: "architecture", note: null, status: "confirmed", origin: "user",
        confirmed_at: "2026-12-28T06:58:57+00:00", confirmed_by: "investigador", edited_at: null, deleted_at: null,
        deleted_by: null, created_at: "2026-12-28T06:58:57+00:00" },
    ];
    await userEvent.click(screen.getByRole("button", { name: "Vocabulario" }));
    expect(await screen.findByRole("listitem", { name: "«arquitectura» → «architecture»" })).toBeTruthy();
    expect(calls.filter((c) => c.key === "GET /glossary")).toHaveLength(2);
    expect(calls.filter((c) => c.key === "GET /synonyms")).toHaveLength(2);
  });
});

describe("navegación", () => {
  function routes() {
    return fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "GET /documents": () => json(200, { count: 0, documents: [] }),
      "POST /auth/logout": () => new Response(null, { status: 204 }),
    });
  }

  it("las pestañas van en dos grupos con su nombre", async () => {
    const { fetch } = routes();
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    const library = await screen.findByRole("group", { name: "En mi biblioteca" });
    expect(within(library).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Mi biblioteca", "Buscar", "Verificar cita", "Mis evidencias",
    ]);
    const web = screen.getByRole("group", { name: "En internet" });
    expect(within(web).getAllByRole("button").map((b) => b.textContent)).toEqual(["Buscar fuentes", "Vocabulario"]);
  });

  it("cada sección abre con su título y una línea que dice para qué sirve", async () => {
    const { fetch } = routes();
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    const title = await screen.findByRole("heading", { level: 1, name: "Mi biblioteca" });
    expect(title.parentElement!.className).toContain("section-head");
    expect(title.parentElement!.textContent).toMatch(/ficha, el PDF/);
    await userEvent.click(screen.getByRole("button", { name: "Verificar cita" }));
    const verify = screen.getByRole("heading", { level: 1, name: "Verificar cita" });
    expect(verify.parentElement!.className).toContain("section-head");
  });

  it("en pantalla estrecha, «Menú» abre las secciones; elegir una la muestra, cierra el menú y deja el foco en «Menú»", async () => {
    const { fetch } = routes();
    const { container } = render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    const menu = await screen.findByRole("button", { name: "Menú" });
    expect(menu.getAttribute("aria-expanded")).toBe("false");
    expect(container.querySelector(".mobile-title")!.textContent).toBe("Mi biblioteca");
    await userEvent.click(menu);
    expect(menu.getAttribute("aria-expanded")).toBe("true");
    const panel = screen.getByRole("navigation", { name: "Menú de secciones" });
    expect(menu.getAttribute("aria-controls")).toBe(panel.id);
    expect(within(panel).getByText("Investigador Pérez")).toBeTruthy();
    expect(within(panel).getByRole("button", { name: "Mi biblioteca" }).getAttribute("aria-current")).toBe("page");
    await userEvent.click(within(panel).getByRole("button", { name: "Buscar fuentes" }));
    expect(screen.queryByRole("navigation", { name: "Menú de secciones" })).toBeNull();
    expect(menu.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(menu);
    expect(screen.getByRole("heading", { level: 1, name: "Buscar fuentes en internet" })).toBeTruthy();
    expect(container.querySelector(".mobile-title")!.textContent).toBe("Buscar fuentes");
  });

  it("el menú se cierra con Escape (el foco vuelve a «Menú») y al tocar fuera", async () => {
    const { fetch } = routes();
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    const menu = await screen.findByRole("button", { name: "Menú" });
    await userEvent.click(menu);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("navigation", { name: "Menú de secciones" })).toBeNull();
    expect(document.activeElement).toBe(menu);
    await userEvent.click(menu);
    await userEvent.click(screen.getByRole("heading", { level: 1, name: "Mi biblioteca" }));
    expect(screen.queryByRole("navigation", { name: "Menú de secciones" })).toBeNull();
  });

  it("desde el menú también se cierra sesión", async () => {
    const { fetch, calls } = routes();
    const storage = storageWith("t1");
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.click(await screen.findByRole("button", { name: "Menú" }));
    const panel = screen.getByRole("navigation", { name: "Menú de secciones" });
    await userEvent.click(within(panel).getByRole("button", { name: "Cerrar sesión" }));
    await screen.findByLabelText("Usuario");
    expect(calls.map((c) => c.key)).toContain("POST /auth/logout");
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });
});
