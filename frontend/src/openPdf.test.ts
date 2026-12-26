import { describe, expect, it, vi } from "vitest";
import { ApiError, type Api } from "./api";
import { openPdf, type OpenWindow } from "./openPdf";

const LINK = {
  doc_id: "DOC-901",
  filename: "respuestas.pdf",
  url: "https://s3.us-east-005.backblazeb2.com/investigacion-docs/docs/abc/original.pdf?X-Amz-Signature=f1",
  expires_in: 300,
  expires_at: "2026-12-26T12:05:00+00:00",
};

interface FakeTab {
  opener: unknown;
  closed: boolean;
  location: { href: string };
  close: () => void;
}

function fakeTab(): FakeTab {
  const tab: FakeTab = {
    opener: window, // como window.open sin noopener: la pestaña nueva conoce a la del sistema
    closed: false,
    location: { href: "about:blank" },
    close: vi.fn(() => {
      tab.closed = true;
    }),
  };
  return tab;
}

function apiReturning(get: () => Promise<unknown>): Api {
  return { get: vi.fn(get), post: vi.fn(), patch: vi.fn() } as unknown as Api;
}

describe("abrir el PDF", () => {
  it("abre la pestaña en el mismo clic, sin noopener, y corta el vínculo antes de pedir el enlace", async () => {
    const tab = fakeTab();
    const open = vi.fn(() => tab) as unknown as OpenWindow;
    let openerWhenAsked: unknown = "sin pedir";
    const api = apiReturning(async () => {
      openerWhenAsked = tab.opener;
      return LINK;
    });
    const pending = openPdf(api, "DOC-901", 40, open);
    // Todavía dentro del clic (sin esperar a la API): la pestaña ya existe y ya no conoce al sistema.
    expect(open).toHaveBeenCalledTimes(1);
    expect(open).toHaveBeenCalledWith("", "_blank");
    expect(tab.opener).toBeNull();
    await pending;
    expect(openerWhenAsked).toBeNull();
    expect(tab.opener).toBeNull();
  });

  it("lleva la pestaña al enlace firmado con #page de la página del PDF", async () => {
    const tab = fakeTab();
    const api = apiReturning(async () => LINK);
    const result = await openPdf(api, "DOC-901", 40, (() => tab) as unknown as OpenWindow);
    expect(api.get).toHaveBeenCalledWith("/documents/DOC-901/pdf");
    expect(tab.location.href).toBe(`${LINK.url}#page=40`);
    expect(result).toEqual({ opened: true, url: `${LINK.url}#page=40` });
  });

  it("sin página abre el documento al principio", async () => {
    const tab = fakeTab();
    await openPdf(apiReturning(async () => LINK), "DOC-901", null, (() => tab) as unknown as OpenWindow);
    expect(tab.location.href).toBe(LINK.url);
  });

  it("si el navegador bloquea la pestaña, devuelve el enlace para abrirlo a mano", async () => {
    const result = await openPdf(apiReturning(async () => LINK), "DOC-901", 40, (() => null) as unknown as OpenWindow);
    expect(result).toEqual({ opened: false, url: `${LINK.url}#page=40` });
  });

  it("si la persona cerró la pestaña mientras llegaba el enlace, también lo devuelve", async () => {
    const tab = fakeTab();
    const api = apiReturning(async () => {
      tab.closed = true;
      return LINK;
    });
    const result = await openPdf(api, "DOC-901", 40, (() => tab) as unknown as OpenWindow);
    expect(result.opened).toBe(false);
    expect(tab.location.href).toBe("about:blank");
  });

  it("si la API falla, cierra la pestaña vacía y deja pasar el error en español", async () => {
    const tab = fakeTab();
    const error = new ApiError(503, "El almacenamiento de archivos no está configurado.", null);
    const api = apiReturning(async () => {
      throw error;
    });
    await expect(openPdf(api, "DOC-901", 40, (() => tab) as unknown as OpenWindow)).rejects.toBe(error);
    expect(tab.close).toHaveBeenCalled();
    expect(tab.location.href).toBe("about:blank");
  });

  it("codifica el DOC_ID en la ruta", async () => {
    const api = apiReturning(async () => LINK);
    await openPdf(api, "DOC 1/2", null, (() => fakeTab()) as unknown as OpenWindow);
    expect(api.get).toHaveBeenCalledWith("/documents/DOC%201%2F2/pdf");
  });
});
