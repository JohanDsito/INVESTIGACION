import { fireEvent, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { Vocabulary } from "./Vocabulary";
import { changedFields, entryMatches, normText, parseTerms, pairText } from "./vocabularyLogic";
import { fakeApi, json, type Handler } from "./testing";
import type { GlossaryEntry, SynonymGroup, SynonymTerm } from "./types";

afterEach(cleanup);

function entry(over: Partial<GlossaryEntry> = {}): GlossaryEntry {
  return {
    id: 1,
    term_es: "evaluación docente",
    term_en: "teacher evaluation",
    note: null,
    status: "proposed",
    origin: "seed",
    confirmed_at: null,
    confirmed_by: null,
    edited_at: null,
    deleted_at: null,
    deleted_by: null,
    created_at: "2026-12-28T10:00:00+00:00",
    ...over,
  };
}

const CONFIRMED = entry({
  id: 2,
  term_es: "calidad de la educación",
  term_en: "education quality",
  status: "confirmed",
  origin: "user",
  note: "término central",
  confirmed_at: "2026-12-28T15:00:00+00:00",
  confirmed_by: "investigador",
});

function term(over: Partial<SynonymTerm> = {}): SynonymTerm {
  return {
    id: 11,
    group_id: 1,
    term: "calidad",
    period: null,
    note: null,
    status: "confirmed",
    created_at: "2026-12-28T10:00:00+00:00",
    deleted_at: null,
    deleted_by: null,
    ...over,
  };
}

function group(over: Partial<SynonymGroup> = {}): SynonymGroup {
  return {
    id: 1,
    label: "Calidad",
    note: null,
    terms: [term(), term({ id: 12, term: "eficiencia interna", period: "1970–1990", status: "proposed" })],
    created_at: "2026-12-28T10:00:00+00:00",
    updated_at: "2026-12-28T10:00:00+00:00",
    deleted_at: null,
    deleted_by: null,
    ...over,
  };
}

interface Posted {
  method: string;
  path: string;
  body: unknown;
}

/** API falsa con estado: el glosario y los grupos cambian con cada acción, como en el servidor. */
function vocabularyApi(entries: GlossaryEntry[] = [entry(), CONFIRMED], groups: SynonymGroup[] = [group()], extra: Record<string, Handler> = {}) {
  const sent: Posted[] = [];
  const record = (method: string, url: URL, init: RequestInit) => {
    const body = init.body ? JSON.parse(String(init.body)) : null;
    sent.push({ method, path: url.pathname, body });
    return body;
  };
  const glossaryList = (url: URL) => {
    const deleted = url.searchParams.get("deleted") === "true";
    const shown = entries.filter((e) => deleted || !e.deleted_at);
    return json(200, {
      count: shown.length,
      proposed: shown.filter((e) => e.status === "proposed" && !e.deleted_at).length,
      include_deleted: deleted,
      entries: shown,
    });
  };
  const synonymsList = (url: URL) => {
    const deleted = url.searchParams.get("deleted") === "true";
    const shown = groups
      .filter((g) => deleted || !g.deleted_at)
      .map((g) => ({ ...g, terms: g.terms.filter((t) => deleted || !t.deleted_at) }));
    return json(200, { count: shown.length, include_deleted: deleted, groups: shown });
  };
  const handlers: Record<string, Handler> = {
    "GET /glossary": glossaryList,
    "GET /synonyms": synonymsList,
    ...extra,
  };
  const { api, calls } = fakeApi(
    new Proxy(handlers, {
      get(target, key: string) {
        if (key in target) return target[key];
        const [method, path] = key.split(" ");
        return (url: URL, init: RequestInit) => {
          const body = record(method, url, init) as Record<string, unknown> | null;
          let m: RegExpMatchArray | null;
          if (method === "POST" && path === "/glossary") {
            const old = entries.find((e) => e.term_es === body?.term_es && e.term_en === body?.term_en);
            if (old && !old.deleted_at) return json(400, { error: `El par «${old.term_es}» → «${old.term_en}» ya está en el glosario.` });
            const made = entry({ ...(old ?? {}), id: old?.id ?? 99, term_es: String(body?.term_es), term_en: String(body?.term_en), note: (body?.note as string) ?? null, status: "confirmed", origin: old?.origin ?? "user", confirmed_by: "investigador", confirmed_at: "2026-12-28T16:00:00+00:00", deleted_at: null, deleted_by: null });
            entries = old ? entries.map((e) => (e.id === old.id ? made : e)) : [...entries, made];
            return json(200, made);
          }
          if ((m = path.match(/^\/glossary\/(\d+)\/confirm$/)) && method === "POST") {
            const id = Number(m[1]);
            entries = entries.map((e) => (e.id === id ? { ...e, status: "confirmed", confirmed_by: "investigador", confirmed_at: "2026-12-28T16:00:00+00:00" } : e));
            return json(200, entries.find((e) => e.id === id));
          }
          if ((m = path.match(/^\/glossary\/(\d+)$/))) {
            const id = Number(m[1]);
            if (method === "PATCH") entries = entries.map((e) => (e.id === id ? { ...e, ...body, status: "confirmed", confirmed_by: e.confirmed_by ?? "investigador" } : e));
            if (method === "DELETE") entries = entries.map((e) => (e.id === id ? { ...e, deleted_at: "2026-12-28T17:00:00+00:00", deleted_by: "investigador" } : e));
            return json(200, entries.find((e) => e.id === id));
          }
          if (method === "POST" && path === "/synonyms") {
            const old = groups.find((g) => g.label === body?.label);
            if (old) {
              groups = groups.map((g) => (g.id === old.id ? { ...g, deleted_at: null, deleted_by: null } : g));
              return json(200, groups.find((g) => g.id === old.id));
            }
            const made = group({ id: 5, label: String(body?.label), note: (body?.note as string) ?? null, terms: ((body?.terms as { term: string }[]) ?? []).map((t, i) => term({ id: 50 + i, group_id: 5, term: t.term })) });
            groups = [...groups, made];
            return json(200, made);
          }
          if ((m = path.match(/^\/synonyms\/(\d+)\/terms$/)) && method === "POST") {
            const gid = Number(m[1]);
            const made = term({ id: 70, group_id: gid, term: String(body?.term), period: (body?.period as string) ?? null });
            groups = groups.map((g) => (g.id === gid ? { ...g, terms: [...g.terms.filter((t) => t.term !== made.term), made] } : g));
            return json(200, made);
          }
          if ((m = path.match(/^\/synonyms\/terms\/(\d+)(\/confirm)?$/))) {
            const id = Number(m[1]);
            const change = method === "DELETE" ? { deleted_at: "2026-12-28T17:00:00+00:00", deleted_by: "investigador" } : method === "POST" ? { status: "confirmed" as const } : { ...body, status: "confirmed" as const };
            groups = groups.map((g) => ({ ...g, terms: g.terms.map((t) => (t.id === id ? { ...t, ...change } : t)) }));
            return json(200, method === "DELETE" ? { deleted: true, id } : groups.flatMap((g) => g.terms).find((t) => t.id === id));
          }
          if ((m = path.match(/^\/synonyms\/(\d+)$/))) {
            const id = Number(m[1]);
            const change = method === "DELETE" ? { deleted_at: "2026-12-28T17:00:00+00:00", deleted_by: "investigador" } : body;
            groups = groups.map((g) => (g.id === id ? { ...g, ...change } : g));
            return json(200, groups.find((g) => g.id === id));
          }
          return json(404, { error: "No existe esa dirección." });
        };
      },
      has() {
        return true;
      },
    }),
  );
  return { api, calls, sent };
}

function glossarySection() {
  return screen.getByRole("region", { name: "Glosario español–inglés" });
}

/** La sección de sinónimos está en su propia pestaña: se abre si hace falta, como lo haría el investigador. */
function synonymsSection() {
  const tab = screen.getByRole("tab", { name: /Sinónimos/ });
  if (tab.getAttribute("aria-selected") !== "true") fireEvent.click(tab);
  return screen.getByRole("region", { name: "Sinónimos históricos" });
}

async function pairRow(text: string) {
  return within(glossarySection()).findByRole("listitem", { name: text });
}

describe("lógica del vocabulario", () => {
  it("filtra sin tildes ni mayúsculas, en español, inglés y nota", () => {
    expect(normText("  Educación   DOCENTE ")).toBe("educacion docente");
    expect(entryMatches(CONFIRMED, "EDUCACION")).toBe(true);
    expect(entryMatches(CONFIRMED, "quality")).toBe(true);
    expect(entryMatches(CONFIRMED, "central")).toBe(true);
    expect(entryMatches(CONFIRMED, "docente")).toBe(false);
    expect(entryMatches(CONFIRMED, "")).toBe(true);
  });

  it("los términos van uno por línea, sin vacíos ni repetidos", () => {
    expect(parseTerms(" calidad \n\neficiencia interna\nCalidad\n")).toEqual(["calidad", "eficiencia interna"]);
  });

  it("solo se envían los campos que cambiaron; un campo opcional vacío queda en nulo", () => {
    expect(changedFields({ term_es: "a", term_en: "b", note: null }, { term_es: "a", term_en: " c ", note: "" })).toEqual({ term_en: "c" });
    expect(changedFields({ note: "x" }, { note: "  " })).toEqual({ note: null });
    expect(changedFields({ note: null }, { note: "" })).toEqual({});
  });

  it("un par se escribe con comillas latinas", () => {
    expect(pairText(CONFIRMED)).toBe("«calidad de la educación» → «education quality»");
  });
});

describe("Vocabulario: glosario", () => {
  it("muestra los pares con su estado en texto, y cuántos están por revisar", async () => {
    const { api } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const proposed = await pairRow("«evaluación docente» → «teacher evaluation»");
    expect(within(proposed).getByText("propuesto, por revisar").className).toContain("proposed");
    const confirmed = await pairRow("«calidad de la educación» → «education quality»");
    expect(within(confirmed).getByText(/confirmado por investigador/).className).toContain("confirmed");
    expect(within(confirmed).getByText("término central")).toBeTruthy();
    expect(within(glossarySection()).getByText("2 pares · 1 propuesto, por revisar")).toBeTruthy();
    expect(within(confirmed).queryByRole("button", { name: "Confirmar" })).toBeNull();
  });

  it("confirmar un par propuesto lo deja confirmado a tu nombre", async () => {
    const { api, sent } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const row = await pairRow("«evaluación docente» → «teacher evaluation»");
    await userEvent.click(within(row).getByRole("button", { name: "Confirmar" }));
    expect(await within(glossarySection()).findByText("Confirmado: «evaluación docente» → «teacher evaluation».")).toBeTruthy();
    expect(sent).toEqual([{ method: "POST", path: "/glossary/1/confirm", body: null }]);
    const after = await pairRow("«evaluación docente» → «teacher evaluation»");
    expect(within(after).getByText(/confirmado por investigador/)).toBeTruthy();
    expect(within(glossarySection()).getByText("2 pares · ninguno por revisar")).toBeTruthy();
  });

  it("agregar un par: pide los dos términos, lo envía y lo muestra; un error de la API se dice", async () => {
    const { api, sent } = vocabularyApi();
    render(<Vocabulary api={api} />);
    await pairRow("«evaluación docente» → «teacher evaluation»");
    await userEvent.click(within(glossarySection()).getByRole("button", { name: "Agregar un par" }));
    const form = within(glossarySection()).getByRole("form", { name: "Agregar un par" });
    expect(document.activeElement).toBe(within(form).getByLabelText("En español"));
    await userEvent.click(within(form).getByRole("button", { name: "Guardar" }));
    expect(within(form).getByRole("alert").textContent).toBe("Escribe el término en español y su traducción al inglés.");
    await userEvent.type(within(form).getByLabelText("En español"), "calidad de la educación");
    await userEvent.type(within(form).getByLabelText("En inglés"), "education quality");
    await userEvent.click(within(form).getByRole("button", { name: "Guardar" }));
    expect((await within(form).findByRole("alert")).textContent).toBe(
      "El par «calidad de la educación» → «education quality» ya está en el glosario.",
    );
    await userEvent.clear(within(form).getByLabelText("En español"));
    await userEvent.type(within(form).getByLabelText("En español"), "gestión escolar");
    await userEvent.clear(within(form).getByLabelText("En inglés"));
    await userEvent.type(within(form).getByLabelText("En inglés"), "school management");
    await userEvent.type(within(form).getByLabelText("Nota (opcional)"), "de la tesis");
    await userEvent.click(within(form).getByRole("button", { name: "Guardar" }));
    expect(await within(glossarySection()).findByText("Se agregó «gestión escolar» → «school management».")).toBeTruthy();
    expect(sent.at(-1)).toEqual({ method: "POST", path: "/glossary", body: { term_es: "gestión escolar", term_en: "school management", note: "de la tesis" } });
    expect(await pairRow("«gestión escolar» → «school management»")).toBeTruthy();
  });

  it("editar envía solo lo que cambió", async () => {
    const { api, sent } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const row = await pairRow("«calidad de la educación» → «education quality»");
    await userEvent.click(within(row).getByRole("button", { name: "Editar" }));
    const form = within(row).getByRole("form", { name: "Editar «calidad de la educación» → «education quality»" });
    const en = within(form).getByLabelText("En inglés");
    expect(document.activeElement).toBe(within(form).getByLabelText("En español"));
    await userEvent.clear(en);
    await userEvent.type(en, "quality of education");
    await userEvent.click(within(form).getByRole("button", { name: "Guardar cambios" }));
    expect(await within(glossarySection()).findByText("Guardado: «calidad de la educación» → «quality of education».")).toBeTruthy();
    expect(sent).toEqual([{ method: "PATCH", path: "/glossary/2", body: { term_en: "quality of education" } }]);
  });

  it("editar sin cambios no envía nada", async () => {
    const { api, sent } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const row = await pairRow("«calidad de la educación» → «education quality»");
    await userEvent.click(within(row).getByRole("button", { name: "Editar" }));
    await userEvent.click(within(row).getByRole("button", { name: "Guardar cambios" }));
    expect(within(row).getByRole("alert").textContent).toBe("No hay cambios que guardar.");
    expect(sent).toEqual([]);
  });

  it("borrar pide confirmación; lo borrado se ve aparte y se recupera", async () => {
    const { api, sent, calls } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const row = await pairRow("«evaluación docente» → «teacher evaluation»");
    await userEvent.click(within(row).getByRole("button", { name: "Borrar" }));
    expect(within(row).getByText(/Deja de usarse en la búsqueda en inglés/)).toBeTruthy();
    await userEvent.click(within(row).getByRole("button", { name: "Cancelar" }));
    expect(sent).toEqual([]);
    await userEvent.click(within(row).getByRole("button", { name: "Borrar" }));
    await userEvent.click(within(row).getByRole("button", { name: "Sí, borrar" }));
    expect(await within(glossarySection()).findByText("Borrado: «evaluación docente» → «teacher evaluation».")).toBeTruthy();
    expect(sent).toEqual([{ method: "DELETE", path: "/glossary/1", body: null }]);
    expect(within(glossarySection()).queryByRole("listitem", { name: "«evaluación docente» → «teacher evaluation»" })).toBeNull();

    await userEvent.click(within(glossarySection()).getByRole("checkbox", { name: "Mostrar los borrados" }));
    const deleted = await pairRow("«evaluación docente» → «teacher evaluation»");
    expect(calls.some((c) => c.url.pathname === "/glossary" && c.url.searchParams.get("deleted") === "true")).toBe(true);
    expect(within(deleted).getByText(/borrado por investigador/).className).toContain("deleted");
    expect(within(deleted).queryByRole("button", { name: "Editar" })).toBeNull();
    await userEvent.click(within(deleted).getByRole("button", { name: "Recuperar" }));
    expect(await within(glossarySection()).findByText("Recuperado: «evaluación docente» → «teacher evaluation».")).toBeTruthy();
    expect(sent.at(-1)).toEqual({ method: "POST", path: "/glossary", body: { term_es: "evaluación docente", term_en: "teacher evaluation", note: null } });
  });

  it("el filtro busca sin tildes y se puede limitar a los propuestos", async () => {
    const { api } = vocabularyApi();
    render(<Vocabulary api={api} />);
    await pairRow("«evaluación docente» → «teacher evaluation»");
    const filter = within(glossarySection()).getByLabelText("Filtrar el glosario");
    await userEvent.type(filter, "educacion");
    expect(within(glossarySection()).queryByRole("listitem", { name: /evaluación docente/ })).toBeNull();
    expect(within(glossarySection()).getByText("Se muestran 1 de 2 pares.")).toBeTruthy();
    await userEvent.clear(filter);
    await userEvent.click(within(glossarySection()).getByRole("checkbox", { name: "Solo los propuestos, por revisar" }));
    expect(within(glossarySection()).getAllByRole("listitem")).toHaveLength(1);
  });

  it("un error al cargar se muestra en español", async () => {
    const { api } = vocabularyApi(undefined, undefined, { "GET /glossary": () => json(503, { error: "La base de datos no responde." }) });
    render(<Vocabulary api={api} />);
    expect((await within(glossarySection()).findByRole("alert")).textContent).toBe("La base de datos no responde.");
  });
});

describe("Vocabulario: sinónimos históricos", () => {
  it("muestra cada grupo con sus términos, su época y su estado", async () => {
    const { api } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const g = await within(synonymsSection()).findByRole("listitem", { name: "Grupo «Calidad»" });
    const t = within(g).getByRole("listitem", { name: "«eficiencia interna»" });
    expect(within(t).getByText("época: 1970–1990")).toBeTruthy();
    expect(within(t).getByText("propuesto, por revisar")).toBeTruthy();
    expect(within(synonymsSection()).getByText("1 grupo")).toBeTruthy();
    expect(within(synonymsSection()).getByText(/amplían la búsqueda en tu biblioteca/)).toBeTruthy();
  });

  it("sin grupos lo dice", async () => {
    const { api } = vocabularyApi(undefined, []);
    render(<Vocabulary api={api} />);
    expect(await within(synonymsSection()).findByText(/Todavía no hay grupos de sinónimos/)).toBeTruthy();
  });

  it("agregar un grupo con sus términos, uno por línea", async () => {
    const { api, sent } = vocabularyApi(undefined, []);
    render(<Vocabulary api={api} />);
    await within(synonymsSection()).findByText(/Todavía no hay grupos/);
    await userEvent.click(within(synonymsSection()).getByRole("button", { name: "Agregar un grupo" }));
    const form = within(synonymsSection()).getByRole("form", { name: "Agregar un grupo" });
    await userEvent.click(within(form).getByRole("button", { name: "Guardar" }));
    expect(within(form).getByRole("alert").textContent).toBe("Escribe el nombre del grupo.");
    await userEvent.type(within(form).getByLabelText("Nombre del grupo"), "Rendimiento");
    await userEvent.type(within(form).getByLabelText("Términos (uno por línea)"), "rendimiento escolar{enter}logro académico");
    await userEvent.click(within(form).getByRole("button", { name: "Guardar" }));
    expect(await within(synonymsSection()).findByText("Se agregó el grupo «Rendimiento».")).toBeTruthy();
    expect(sent).toEqual([
      { method: "POST", path: "/synonyms", body: { label: "Rendimiento", note: null, terms: [{ term: "rendimiento escolar" }, { term: "logro académico" }] } },
    ]);
    const g = await within(synonymsSection()).findByRole("listitem", { name: "Grupo «Rendimiento»" });
    expect(within(g).getByRole("listitem", { name: "«logro académico»" })).toBeTruthy();
  });

  it("agregar, confirmar y borrar términos de un grupo", async () => {
    const { api, sent } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const g = await within(synonymsSection()).findByRole("listitem", { name: "Grupo «Calidad»" });
    await userEvent.click(within(g).getByRole("button", { name: "Agregar término" }));
    const form = within(g).getByRole("form", { name: "Agregar término a «Calidad»" });
    await userEvent.type(within(form).getByLabelText("Término"), "rendimiento escolar");
    await userEvent.type(within(form).getByLabelText("Época (opcional)"), "1980");
    await userEvent.click(within(form).getByRole("button", { name: "Guardar" }));
    expect(await within(synonymsSection()).findByText("Se agregó «rendimiento escolar» a «Calidad».")).toBeTruthy();
    expect(sent[0]).toEqual({ method: "POST", path: "/synonyms/1/terms", body: { term: "rendimiento escolar", period: "1980", note: null } });

    let t = await within(synonymsSection()).findByRole("listitem", { name: "«eficiencia interna»" });
    await userEvent.click(within(t).getByRole("button", { name: "Confirmar" }));
    expect(await within(synonymsSection()).findByText("Confirmado: «eficiencia interna».")).toBeTruthy();
    expect(sent[1]).toEqual({ method: "POST", path: "/synonyms/terms/12/confirm", body: null });

    t = await within(synonymsSection()).findByRole("listitem", { name: "«eficiencia interna»" });
    await userEvent.click(within(t).getByRole("button", { name: "Borrar" }));
    expect(within(t).getByText(/La búsqueda en tu biblioteca deja de usarlo/)).toBeTruthy();
    await userEvent.click(within(t).getByRole("button", { name: "Sí, borrar" }));
    expect(await within(synonymsSection()).findByText("Borrado: «eficiencia interna».")).toBeTruthy();
    expect(sent[2]).toEqual({ method: "DELETE", path: "/synonyms/terms/12", body: null });
    expect(within(synonymsSection()).queryByRole("listitem", { name: "«eficiencia interna»" })).toBeNull();
  });

  it("editar un término envía solo lo que cambió", async () => {
    const { api, sent } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const t = await within(synonymsSection()).findByRole("listitem", { name: "«eficiencia interna»" });
    await userEvent.click(within(t).getByRole("button", { name: "Editar" }));
    const period = within(t).getByLabelText("Época (opcional)");
    await userEvent.clear(period);
    await userEvent.click(within(t).getByRole("button", { name: "Guardar cambios" }));
    expect(await within(synonymsSection()).findByText("Guardado: «eficiencia interna».")).toBeTruthy();
    expect(sent).toEqual([{ method: "PATCH", path: "/synonyms/terms/12", body: { period: null } }]);
  });

  it("cambiar el nombre de un grupo, borrarlo con confirmación y recuperarlo", async () => {
    const { api, sent } = vocabularyApi();
    render(<Vocabulary api={api} />);
    let g = await within(synonymsSection()).findByRole("listitem", { name: "Grupo «Calidad»" });
    await userEvent.click(within(g).getByRole("button", { name: "Editar grupo" }));
    const name = within(g).getByLabelText("Nombre del grupo");
    await userEvent.clear(name);
    await userEvent.type(name, "Calidad educativa");
    await userEvent.click(within(g).getByRole("button", { name: "Guardar cambios" }));
    expect(await within(synonymsSection()).findByText("Guardado: grupo «Calidad educativa».")).toBeTruthy();
    expect(sent[0]).toEqual({ method: "PATCH", path: "/synonyms/1", body: { label: "Calidad educativa" } });

    g = await within(synonymsSection()).findByRole("listitem", { name: "Grupo «Calidad educativa»" });
    await userEvent.click(within(g).getByRole("button", { name: "Borrar grupo" }));
    expect(within(g).getByText(/¿Borrar el grupo «Calidad educativa» y sus 2 términos\?/)).toBeTruthy();
    await userEvent.click(within(g).getByRole("button", { name: "Sí, borrar" }));
    expect(await within(synonymsSection()).findByText("Borrado: grupo «Calidad educativa».")).toBeTruthy();
    expect(sent[1]).toEqual({ method: "DELETE", path: "/synonyms/1", body: null });
    expect(within(synonymsSection()).queryByRole("listitem", { name: "Grupo «Calidad educativa»" })).toBeNull();

    await userEvent.click(within(synonymsSection()).getByRole("checkbox", { name: "Mostrar los borrados" }));
    g = await within(synonymsSection()).findByRole("listitem", { name: "Grupo «Calidad educativa»" });
    expect(within(g).getByText(/borrado por investigador/)).toBeTruthy();
    expect(within(g).queryByRole("button", { name: "Agregar término" })).toBeNull();
    await userEvent.click(within(g).getByRole("button", { name: "Recuperar el grupo" }));
    expect(await within(synonymsSection()).findByText("Recuperado: grupo «Calidad educativa».")).toBeTruthy();
    expect(sent[2]).toEqual({ method: "POST", path: "/synonyms", body: { label: "Calidad educativa", note: null, terms: [] } });
  });

  it("un término borrado se ve con los borrados y se recupera", async () => {
    const withDeleted = group({ terms: [term(), term({ id: 12, term: "eficiencia interna", deleted_at: "2026-12-28T17:00:00+00:00", deleted_by: "investigador" })] });
    const { api, sent } = vocabularyApi(undefined, [withDeleted]);
    render(<Vocabulary api={api} />);
    await within(synonymsSection()).findByRole("listitem", { name: "Grupo «Calidad»" });
    expect(within(synonymsSection()).queryByRole("listitem", { name: "«eficiencia interna»" })).toBeNull();
    await userEvent.click(within(synonymsSection()).getByRole("checkbox", { name: "Mostrar los borrados" }));
    const t = await within(synonymsSection()).findByRole("listitem", { name: "«eficiencia interna»" });
    await userEvent.click(within(t).getByRole("button", { name: "Recuperar" }));
    expect(await within(synonymsSection()).findByText("Recuperado: «eficiencia interna».")).toBeTruthy();
    expect(sent).toEqual([{ method: "POST", path: "/synonyms/1/terms", body: { term: "eficiencia interna", period: null, note: null } }]);
  });
});

describe("Vocabulario: pestañas", () => {
  it("el glosario y los sinónimos van en dos pestañas; se cambia con clic o con las flechas", async () => {
    const { api } = vocabularyApi();
    render(<Vocabulary api={api} />);
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Glosario español–inglés", "Sinónimos históricos"]);
    const [glossaryTab, synonymsTab] = tabs;
    expect(glossaryTab.getAttribute("aria-selected")).toBe("true");
    expect(glossaryTab.getAttribute("tabindex")).toBe("0");
    expect(synonymsTab.getAttribute("tabindex")).toBe("-1");
    expect(screen.getByRole("tabpanel", { name: "Glosario español–inglés" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Sinónimos históricos" })).toBeNull();

    glossaryTab.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(synonymsTab.getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(synonymsTab);
    expect(await screen.findByRole("region", { name: "Sinónimos históricos" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Glosario español–inglés" })).toBeNull();

    await userEvent.keyboard("{ArrowLeft}");
    expect(glossaryTab.getAttribute("aria-selected")).toBe("true");
    await userEvent.click(synonymsTab);
    expect(synonymsTab.getAttribute("aria-selected")).toBe("true");
  });

  it("al cambiar de pestaña no se pierde lo que se estaba escribiendo", async () => {
    const { api } = vocabularyApi();
    render(<Vocabulary api={api} />);
    await within(glossarySection()).findByRole("listitem", { name: /calidad/ });
    const filter = within(glossarySection()).getByLabelText(/Filtrar/);
    await userEvent.type(filter, "calidad");
    await userEvent.click(screen.getByRole("tab", { name: /Sinónimos/ }));
    await userEvent.click(screen.getByRole("tab", { name: /Glosario/ }));
    expect((within(glossarySection()).getByLabelText(/Filtrar/) as HTMLInputElement).value).toBe("calidad");
  });
});
