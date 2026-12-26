// Abrir el PDF de un documento en otra pestaña, con el enlace firmado (vence en 5 minutos).
import type { Api } from "./api";
import { withPdfPage } from "./logic";
import type { PdfLink } from "./types";

export type OpenWindow = (url: string, target: string) => Window | null;

export interface OpenResult {
  /** Falso si el navegador bloqueó la pestaña o la persona la cerró: ``url`` se ofrece a mano. */
  opened: boolean;
  url: string;
}

/**
 * La pestaña se abre en el mismo clic (si se abriera después de esperar a la API, el navegador
 * podría bloquearla), sin ``noopener`` para conservar la referencia, y se le quita ``opener`` en
 * seguida: la página del PDF no puede tocar la del sistema. Cuando llega el enlace firmado, se le
 * pone con ``#page=N`` (página del PDF, nunca la impresa). Si la API falla, se cierra la pestaña
 * vacía y el error sigue su curso.
 */
export async function openPdf(
  api: Api,
  docId: string,
  pdfPage: number | null,
  open: OpenWindow = (url, target) => window.open(url, target),
): Promise<OpenResult> {
  const tab = open("", "_blank");
  if (tab) tab.opener = null;
  let link: PdfLink;
  try {
    link = await api.get<PdfLink>(`/documents/${encodeURIComponent(docId)}/pdf`);
  } catch (error) {
    tab?.close();
    throw error;
  }
  const url = withPdfPage(link.url, pdfPage);
  if (tab && !tab.closed) {
    tab.location.href = url;
    return { opened: true, url };
  }
  return { opened: false, url };
}
