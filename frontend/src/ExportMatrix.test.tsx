import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { attachmentName } from "./api";
import { Evidences } from "./Evidences";
import { ExportMatrix } from "./ExportMatrix";
import { documentSummary, evidence, lists } from "./fixtures";
import { fakeApi, json } from "./testing";
import type { ExportSummary } from "./types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AT = "2026-12-30T15:00:00.123456+00:00";

function summary(overrides: Partial<ExportSummary> = {}): ExportSummary {
  return {
    documents: [{ doc_id: "DOC-064", title: "Informe nuevo", source_file: "informe.pdf", authors: "MEN", year_period: "2024", updated_at: AT }],
    new: [evidence()],
    changed: [evidence({ evid_id: "EVID-002", exported_at: "2026-12-29T15:00:00+00:00" })],
    discarded: [],
    warnings: [],
    rows: { sheet09_last: 5, sheet09_limit: 803, sheet01_last: 67, sheet01_limit: 500 },
    snapshot: {
      evidences: [
        { evid_id: "EVID-001", updated_at: AT },
        { evid_id: "EVID-002", updated_at: AT },
      ],
      documents: [{ doc_id: "DOC-064", updated_at: AT }],
    },
    ...overrides,
  };
}

function xlsx(status = 200) {
  return new Response("PK", {
    status,
    headers: { "Content-Disposition": 'attachment; filename="para_mi_matriz_2026-12-30.xlsx"' },
  });
}

function bodyOf(init: RequestInit | undefined) {
  return JSON.parse(String(init?.body ?? "{}"));
}

describe("Exportar a mi matriz", () => {
  it("muestra primero las fichas nuevas, luego las evidencias nuevas y las que cambiaron, con los avisos", async () => {
    const { api } = fakeApi({ "GET /export/matrix": () => json(200, summary({ warnings: ["Tu hoja 09 llegaría hasta la fila 760, aprox."] })) });
    render(<ExportMatrix api={api} onBack={() => {}} />);
    const headings = await screen.findAllByRole("heading", { level: 3 });
    expect(headings.map((h) => h.textContent)).toEqual([
      "Fichas nuevas para la hoja 01 (1)",
      "Evidencias nuevas para la hoja 09 (1)",
      "Evidencias que cambiaron después de exportarse (1)",
    ]);
    expect(screen.getByText(/fila 760/)).toBeTruthy();
    expect(screen.getByText("Informe nuevo", { exact: false })).toBeTruthy();
    expect(screen.getByText(/Ya están en tu matriz: búscalas/)).toBeTruthy();
    expect(document.activeElement?.textContent).toBe("Exportar a mi matriz");
  });

  it("descargar entrega el archivo y no marca nada; «Ya las pegué» solo aparece después", async () => {
    const saveFile = vi.fn();
    const { api, calls } = fakeApi({
      "GET /export/matrix": () => json(200, summary()),
      "POST /export/matrix/file": () => xlsx(),
    });
    render(<ExportMatrix api={api} onBack={() => {}} saveFile={saveFile} />);
    await screen.findByRole("button", { name: "Descargar el archivo para Excel" });
    expect(screen.queryByRole("button", { name: "Ya las pegué en mi matriz" })).toBeNull();
    expect(screen.getByText("Primero descarga el archivo.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Descargar el archivo para Excel" }));
    await screen.findByText(/Se descargó «para_mi_matriz_2026-12-30.xlsx»/);
    expect(saveFile).toHaveBeenCalledTimes(1);
    expect(saveFile.mock.calls[0][0].filename).toBe("para_mi_matriz_2026-12-30.xlsx");
    expect(calls.map((c) => `${c.method} ${c.url.pathname}`)).toEqual(["GET /export/matrix", "POST /export/matrix/file"]);
    expect(screen.getByRole("button", { name: "Ya las pegué en mi matriz" })).toBeTruthy();
  });

  it("confirmar pregunta antes y envía lo que iba en el archivo descargado", async () => {
    let confirmBody: unknown = null;
    let pending = summary();
    const { api } = fakeApi({
      "GET /export/matrix": () => json(200, pending),
      "POST /export/matrix/file": () => xlsx(),
      "POST /export/matrix/confirm": (_url, init) => {
        confirmBody = bodyOf(init);
        pending = summary({ documents: [], new: [], changed: [], snapshot: { evidences: [], documents: [] } });
        return json(200, { evidences: ["EVID-001"], documents: ["DOC-064"], skipped: ["EVID-002"], warnings: ["EVID-002 cambió después de descargar el archivo (o ya estaba marcada): no se marcó. Vuelve a exportarla."] });
      },
    });
    render(<ExportMatrix api={api} onBack={() => {}} saveFile={() => {}} />);
    await userEvent.click(await screen.findByRole("button", { name: "Descargar el archivo para Excel" }));
    await userEvent.click(await screen.findByRole("button", { name: "Ya las pegué en mi matriz" }));
    expect(screen.getByText(/las 3 filas del archivo/)).toBeTruthy();
    expect(document.activeElement?.textContent).toBe("Todavía no");
    await userEvent.click(screen.getByRole("button", { name: "Sí, ya las pegué" }));
    const done = await screen.findByRole("status", { name: "" });
    expect(done.textContent).toContain("Listo: 1 ficha y 1 evidencia quedaron marcadas como exportadas.");
    expect(done.textContent).toContain("EVID-002 cambió");
    expect(confirmBody).toEqual(summary().snapshot);
    expect(await screen.findByText("No hay nada pendiente: tu matriz está al día con el sistema.")).toBeTruthy();
  });

  it("si algo cambió desde que se abrió la pantalla, lo dice y deja actualizar la lista", async () => {
    let gets = 0;
    const { api } = fakeApi({
      "GET /export/matrix": () => {
        gets += 1;
        return json(200, summary());
      },
      "POST /export/matrix/file": () => json(409, { error: "Algo cambió desde que abriste esta pantalla (EVID-001): actualiza la lista y vuelve a descargar el archivo." }),
    });
    render(<ExportMatrix api={api} onBack={() => {}} saveFile={() => {}} />);
    await userEvent.click(await screen.findByRole("button", { name: "Descargar el archivo para Excel" }));
    expect((await screen.findByRole("alert")).textContent).toContain("EVID-001");
    expect(screen.queryByRole("button", { name: "Ya las pegué en mi matriz" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Actualizar la lista" }));
    await vi.waitFor(() => expect(gets).toBe(2));
  });

  it("las descartadas después de exportarse avisan hasta «Ya actualicé mi matriz»", async () => {
    let ackBody: unknown = null;
    const discarded = [{ evid_id: "EVID-003", doc_id: "DOC-016", discarded_at: AT, discard_reason: "Repetida", exported_at: AT }];
    const { api } = fakeApi({
      "GET /export/matrix": () =>
        json(200, summary({ documents: [], new: [], changed: [], discarded: ackBody ? [] : discarded, snapshot: { evidences: [], documents: [] } })),
      "POST /export/matrix/discards/ack": (_url, init) => {
        ackBody = bodyOf(init);
        return json(200, { acknowledged: ["EVID-003"], skipped: [], warnings: [] });
      },
    });
    render(<ExportMatrix api={api} onBack={() => {}} />);
    expect(await screen.findByText("Descartadas después de exportarse (1)")).toBeTruthy();
    expect(screen.getByText("Motivo: Repetida")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Descargar el archivo para Excel" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Ya actualicé mi matriz" }));
    expect((await screen.findByRole("status")).textContent).toContain("1 evidencia descartada");
    expect(ackBody).toEqual({ items: [{ evid_id: "EVID-003", discarded_at: AT }] });
    expect(await screen.findByText(/No hay nada pendiente/)).toBeTruthy();
  });
});

describe("Exportar desde «Mis evidencias»", () => {
  it("el botón abre la pantalla y «Volver» devuelve el foco al botón", async () => {
    const { api } = fakeApi({
      "GET /evidences": () => json(200, { count: 0, include_discarded: false, evidences: [] }),
      "GET /export/matrix": () => json(200, summary()),
    });
    render(<Evidences api={api} lists={lists()} documents={[documentSummary()]} focus={null} reloadKey={0} />);
    await userEvent.click(await screen.findByRole("button", { name: "Exportar a mi matriz" }));
    expect(await screen.findByRole("heading", { name: "Exportar a mi matriz" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Volver a mis evidencias" }));
    const button = await screen.findByRole("button", { name: "Exportar a mi matriz" });
    await vi.waitFor(() => expect(document.activeElement).toBe(button));
  });
});

describe("Descarga de archivos en el cliente de la API", () => {
  it("toma el nombre de Content-Disposition", () => {
    expect(attachmentName('attachment; filename="para_mi_matriz_2026-12-30.xlsx"', "x")).toBe("para_mi_matriz_2026-12-30.xlsx");
    expect(attachmentName(null, "archivo")).toBe("archivo");
  });

  it("devuelve el archivo y su nombre, y un error en español si falla", async () => {
    const { api } = fakeApi({
      "POST /ok": () => xlsx(),
      "POST /mal": () => json(400, { error: "No hay nada para exportar." }),
    });
    const file = await api.download("/ok", {});
    expect(file.filename).toBe("para_mi_matriz_2026-12-30.xlsx");
    expect(await file.blob.text()).toBe("PK");
    await expect(api.download("/mal", {})).rejects.toThrow("No hay nada para exportar.");
  });
});
