import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { documentSummary, INFERRED_PAGE, page, quoteMatch, verifyResponse } from "./fixtures";
import { percent, verdictText } from "./logic";
import type { OpenWindow } from "./openPdf";
import { fakeApi, json } from "./testing";
import { Verify } from "./Verify";

const DOCS = [documentSummary(), documentSummary({ doc_id: "DOC-902", title: "El oficio de sociólogo", source_file: "oficio.pdf" })];
const QUOTE = "el campo es un espacio de posiciones";

afterEach(cleanup);

async function verifyQuote(text: string) {
  await userEvent.click(screen.getByLabelText("Cita que quieres verificar"));
  await userEvent.paste(text);
  await userEvent.click(screen.getByRole("button", { name: "Verificar" }));
}

function bodyOf(init: RequestInit | undefined) {
  return JSON.parse(String(init?.body));
}

describe("textos del veredicto", () => {
  it("escribe el parecido con coma decimal", () => {
    expect(percent(93)).toBe("93,0 %");
    expect(percent(99.64)).toBe("99,6 %");
    expect(percent(100)).toBe("100,0 %");
  });

  it("nombra cada veredicto como la API, con mayúscula inicial", () => {
    expect(verdictText("match")).toBe("Coincide");
    expect(verdictText("partial")).toBe("Coincide en parte: revisar");
    expect(verdictText("not_found")).toBe("No encontrada: no verificada");
  });
});

describe("Verificar cita", () => {
  it("envía la cita y muestra el veredicto, la aparición con su página y el pasaje real", async () => {
    const bodies: unknown[] = [];
    const { api, calls } = fakeApi({
      "POST /verify": (_url, init) => {
        bodies.push(bodyOf(init));
        return json(200, verifyResponse());
      },
    });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote(QUOTE);
    const verdict = await screen.findByRole("status");
    expect(verdict.textContent).toContain("Coincide · 99,6 %");
    expect(calls[0].method).toBe("POST");
    expect(bodies[0]).toEqual({ quote: QUOTE });
    const [card] = screen.getAllByRole("article");
    expect(card.querySelector(".page-badge")!.textContent).toBe("p. 44 · PDF 40");
    expect(card.querySelector(".page-badge")!.className).toContain("page-sure");
    expect(within(card).getByText("Coincide · 99,6 %")).toBeTruthy();
    expect(within(card).getByText(QUOTE)).toBeTruthy();
    expect(screen.getByText(/no usa sinónimos/)).toBeTruthy();
  });

  it("cada aparición lleva su propio veredicto, aunque la cita salga «coincide»", async () => {
    const { api } = fakeApi({
      "POST /verify": () =>
        json(200, verifyResponse({ matches: [quoteMatch(), quoteMatch({ similarity: 93, verdict_code: "partial", verdict: "coincide en parte: revisar" })] })),
    });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote(QUOTE);
    await screen.findByRole("status");
    const cards = screen.getAllByRole("article");
    expect(cards).toHaveLength(2);
    expect(within(cards[1]).getByText("Coincide en parte: revisar · 93,0 %")).toBeTruthy();
    expect(cards[1].querySelector(".verdict")!.className).toContain("verdict-partial");
  });

  it("una aparición en una página inferida nunca se ve segura", async () => {
    const { api } = fakeApi({
      "POST /verify": () => json(200, verifyResponse({ matches: [quoteMatch({ pages: [INFERRED_PAGE], page_label: INFERRED_PAGE.label })] })),
    });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote(QUOTE);
    const badge = (await screen.findByRole("article")).querySelector(".page-badge")!;
    expect(badge.textContent).toBe("p. 45 (inferida; se leyó «4 5») · por verificar · PDF 41");
    expect(badge.className).toContain("page-unsure");
  });

  it("si no la encuentra, lo dice (R2) y muestra lo más parecido solo como pista", async () => {
    const closest = quoteMatch({ similarity: 61.2, verdict_code: "not_found", verdict: "no encontrada: no verificada" });
    const { api } = fakeApi({
      "POST /verify": () => json(200, verifyResponse({ similarity: 61.2, verdict_code: "not_found", verdict: "no encontrada: no verificada", matches: [], closest })),
    });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote("una cita inventada");
    expect((await screen.findByRole("status")).textContent).toContain("No encontrada: no verificada · 61,2 %");
    expect(screen.getByText(/no la uses como verificada/i)).toBeTruthy();
    const hint = screen.getByRole("region", { name: /Lo más parecido/ });
    expect(hint.textContent).toContain("solo una pista");
    expect(within(hint).getByRole("article").querySelector(".verdict")!.textContent).toBe("No encontrada: no verificada · 61,2 %");
  });

  it("sin nada parecido, lo dice", async () => {
    const { api } = fakeApi({
      "POST /verify": () => json(200, verifyResponse({ similarity: 0, verdict_code: "not_found", verdict: "no encontrada: no verificada", matches: [], closest: null })),
    });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote("xqzw");
    await screen.findByRole("status");
    expect(screen.getByText(/ningún pasaje parecido/)).toBeTruthy();
    expect(screen.queryAllByRole("article")).toHaveLength(0);
  });

  it("una cita larga dice en cuántos trozos se comparó", async () => {
    const { api } = fakeApi({ "POST /verify": () => json(200, verifyResponse({ pieces: 3 })) });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote(QUOTE);
    await screen.findByRole("status");
    expect(screen.getByText(/se comparó en 3 trozos/)).toBeTruthy();
  });

  it("verifica solo en los documentos elegidos", async () => {
    const bodies: unknown[] = [];
    const { api } = fakeApi({
      "POST /verify": (_url, init) => {
        bodies.push(bodyOf(init));
        return json(200, verifyResponse());
      },
    });
    render(<Verify api={api} documents={DOCS} />);
    await userEvent.click(screen.getByText(/Verificar solo en algunos documentos/));
    await userEvent.click(screen.getByLabelText(/El oficio de sociólogo/));
    await verifyQuote(QUOTE);
    await screen.findByRole("status");
    expect(bodies[0]).toEqual({ quote: QUOTE, doc_ids: ["DOC-902"] });
  });

  it("«Abrir PDF en esa página» abre en la página del PDF de la aparición", async () => {
    const t = { opener: window as unknown, closed: false, location: { href: "about:blank" }, close: vi.fn() };
    const { api } = fakeApi({
      "POST /verify": () => json(200, verifyResponse()),
      "GET /documents/DOC-901/pdf": () =>
        json(200, { doc_id: "DOC-901", filename: "respuestas.pdf", url: "https://b2.example/a.pdf?sig=1", expires_in: 300, expires_at: "x" }),
    });
    render(<Verify api={api} documents={DOCS} openWindow={(() => t) as unknown as OpenWindow} />);
    await verifyQuote(QUOTE);
    await userEvent.click(await screen.findByRole("button", { name: "Abrir PDF en esa página" }));
    expect(t.opener).toBeNull();
    await vi.waitFor(() => expect(t.location.href).toBe("https://b2.example/a.pdf?sig=1#page=40"));
  });

  it("no envía una cita vacía ni una demasiado larga", async () => {
    const { api, calls } = fakeApi({});
    render(<Verify api={api} documents={DOCS} />);
    await userEvent.click(screen.getByRole("button", { name: "Verificar" }));
    expect(screen.getByRole("alert").textContent).toBe("Pega la cita que quieres verificar.");
    await verifyQuote("a".repeat(20_001));
    expect(screen.getByRole("alert").textContent).toBe("La cita es demasiado larga: como máximo 20.000 caracteres.");
    expect(calls).toHaveLength(0);
  });

  it("un error de la API se muestra en español y quita el resultado anterior", async () => {
    let fail = false;
    const { api } = fakeApi({
      "POST /verify": () => (fail ? json(400, { error: "No está cargado el documento DOC-999." }) : json(200, verifyResponse())),
    });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote(QUOTE);
    await screen.findByRole("status");
    fail = true;
    await userEvent.click(screen.getByRole("button", { name: "Verificar" }));
    expect((await screen.findByRole("alert")).textContent).toBe("No está cargado el documento DOC-999.");
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryAllByRole("article")).toHaveLength(0);
  });
});

describe("teclado mientras verifica", () => {
  it("el botón conserva el foco y no manda otra petición mientras compara", async () => {
    let answer: (r: Response) => void = () => {};
    const { api, calls } = fakeApi({ "POST /verify": () => new Promise<Response>((r) => (answer = r)) });
    render(<Verify api={api} documents={DOCS} />);
    await userEvent.click(screen.getByLabelText("Cita que quieres verificar"));
    await userEvent.paste(QUOTE);
    const button = screen.getByRole("button", { name: "Verificar" });
    button.focus();
    await userEvent.keyboard("{Enter}");
    await screen.findByText("Comparando la cita con tus documentos…");
    expect(document.activeElement).toBe(button);
    expect(button.getAttribute("aria-disabled")).toBe("true");
    await userEvent.keyboard("{Enter}");
    expect(calls).toHaveLength(1);
    answer(json(200, verifyResponse()));
    await screen.findByRole("status");
    expect(document.activeElement).toBe(button);
    expect(button.getAttribute("aria-disabled")).toBeNull();
  });
});

describe("Guardar como evidencia desde una aparición", () => {
  it("cada aparición de 75 % o más tiene el botón y entrega la cita escrita y esa aparición", async () => {
    const onSave = vi.fn();
    const { api } = fakeApi({ "POST /verify": () => json(200, verifyResponse()) });
    render(<Verify api={api} documents={DOCS} onSaveEvidence={onSave} />);
    await verifyQuote(`  ${QUOTE}  `);
    const card = await screen.findByRole("article");
    await userEvent.click(within(card).getByRole("button", { name: "Guardar como evidencia" }));
    expect(onSave).toHaveBeenCalledWith({ kind: "quote", quote: QUOTE, match: verifyResponse().matches[0] });
  });

  it("«Lo más parecido» no se puede guardar: no es una cita verificada", async () => {
    const { api } = fakeApi({
      "POST /verify": () =>
        json(200, verifyResponse({ similarity: 61.2, verdict: "no encontrada: no verificada", verdict_code: "not_found",
          matches: [], closest: quoteMatch({ similarity: 61.2, verdict_code: "not_found" }) })),
    });
    render(<Verify api={api} documents={DOCS} onSaveEvidence={() => {}} />);
    await verifyQuote(QUOTE);
    await screen.findByRole("region", { name: /Lo más parecido/ });
    expect(screen.queryByRole("button", { name: "Guardar como evidencia" })).toBeNull();
  });

  it("marca con texto una aparición en una página con OCR por verificar", async () => {
    const m = quoteMatch({ pages: [page({ ocr_review: true })] });
    const { api } = fakeApi({ "POST /verify": () => json(200, verifyResponse({ matches: [m] })) });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote(QUOTE);
    const [card] = await screen.findAllByRole("article");
    expect(within(card).getByRole("note").textContent).toContain("OCR por verificar (PDF 40)");
  });

  it("sin apariciones, si la pista cae en una página con OCR por verificar, avisa que puede deberse al escaneo", async () => {
    const closest = quoteMatch({ similarity: 61.2, verdict_code: "not_found", verdict: "no encontrada: no verificada", pages: [page({ ocr_review: true })] });
    const { api } = fakeApi({
      "POST /verify": () =>
        json(200, verifyResponse({ similarity: 61.2, verdict_code: "not_found", verdict: "no encontrada: no verificada", matches: [], closest })),
    });
    render(<Verify api={api} documents={DOCS} />);
    await verifyQuote(QUOTE);
    const region = await screen.findByRole("region", { name: /Lo más parecido/ });
    const note = within(region).getByRole("note");
    expect(note.textContent).toContain("OCR por verificar (PDF 40)");
    expect(note.textContent).toContain("«no encontrada» puede deberse al escaneo");
  });
});
