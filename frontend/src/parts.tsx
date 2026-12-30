// Piezas compartidas por la biblioteca y el buscador.
import { useState, type ReactNode, type Ref } from "react";
import { ApiError, type Api } from "./api";
import { documentName, ocrReviewPages, pageBadgeText, pagesAreSure, plural, splitHighlights } from "./logic";
import { openPdf, type OpenWindow } from "./openPdf";
import type { DocumentSummary, PageInfo } from "./types";

/** Página de un resultado. Una página dudosa lo dice con texto y con un estilo propio (borde
 * discontinuo), nunca solo con color, y nunca transparente ni atenuada. */
export function PageBadge({ label, pages, pdfPage }: { label: string; pages: readonly PageInfo[]; pdfPage: number | null }) {
  const sure = pagesAreSure(pages);
  return (
    <span className={sure ? "page-badge page-sure" : "page-badge page-unsure"}>{pageBadgeText(label, pages, pdfPage)}</span>
  );
}

/** Aviso de las páginas cuyo OCR dejó líneas sin leer. Va con texto y borde punteado, aparte de
 * la etiqueta de la página: el número puede ser seguro aunque falte texto. */
export function OcrReviewNote({ pages }: { pages: readonly PageInfo[] }) {
  const marked = ocrReviewPages(pages);
  if (marked.length === 0) return null;
  return (
    <p className="ocr-review" role="note">
      <strong>OCR por verificar (PDF {marked.join(", ")}):</strong> el OCR dejó líneas sin leer en esta página y puede
      faltar texto; una cita «no encontrada» puede deberse al escaneo. Mira la imagen de la página.
    </p>
  );
}

export function Highlighted({ text, spans }: { text: string; spans: ReadonlyArray<readonly [number, number]> }) {
  return (
    <>
      {splitHighlights(text, spans).map((part, i) => (part.mark ? <mark key={i}>{part.text}</mark> : <span key={i}>{part.text}</span>))}
    </>
  );
}

/** Encabezado de cada sección: el título y una línea que dice para qué sirve. */
export function SectionHead({ title, children }: { title: string; children: ReactNode }) {
  return (
    <header className="section-head">
      <h1>{title}</h1>
      <p>{children}</p>
    </header>
  );
}

/** Botón «Volver a la lista»: solo se ve en pantalla estrecha, donde la lista y el detalle van uno a la vez. */
export function BackToList({ onClick, buttonRef }: { onClick: () => void; buttonRef?: Ref<HTMLButtonElement> }) {
  return (
    <button type="button" className="secondary back-to-list" onClick={onClick} ref={buttonRef}>
      Volver a la lista
    </button>
  );
}

export function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : "Algo falló. Inténtalo de nuevo.";
}

interface PdfButtonProps {
  api: Api;
  docId: string;
  pdfPage: number | null;
  label: string;
  openWindow?: OpenWindow;
  disabled?: boolean;
  className?: string;
}

/** Botón que abre el PDF en otra pestaña. Si el navegador bloquea la pestaña, ofrece el enlace
 * (vale 5 minutos); si la API falla, muestra el error. */
export function PdfButton({ api, docId, pdfPage, label, openWindow, disabled, className }: PdfButtonProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [manualUrl, setManualUrl] = useState<string | null>(null);

  async function click() {
    if (busy) return;
    setError(null);
    setManualUrl(null);
    setBusy(true);
    try {
      const result = await openPdf(api, docId, pdfPage, openWindow);
      if (!result.opened) setManualUrl(result.url);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="pdf-action">
      <button type="button" className={className ?? "secondary"} onClick={click} disabled={disabled} aria-disabled={busy || undefined} aria-busy={busy || undefined}>
        {label}
      </button>
      {manualUrl && (
        <span className="pdf-manual">
          El navegador no dejó abrir otra pestaña.{" "}
          <a href={manualUrl} target="_blank" rel="noopener noreferrer">
            Abrir el PDF
          </a>{" "}
          (el enlace vale 5 minutos).
        </span>
      )}
      {error && (
        <span className="inline-error" role="alert">
          {error}
        </span>
      )}
    </span>
  );
}

interface DocFilterProps {
  documents: DocumentSummary[] | null;
  selected: string[];
  onChange: (next: string[]) => void;
  summary: string;
  legend: string;
}

/** Elegir en qué documentos buscar o verificar (ninguno elegido: en todos). */
export function DocFilter({ documents, selected, onChange, summary, legend }: DocFilterProps) {
  function toggle(docId: string) {
    onChange(selected.includes(docId) ? selected.filter((d) => d !== docId) : [...selected, docId]);
  }
  return (
    <details className="doc-filter">
      <summary>
        {summary}
        {selected.length > 0 ? ` (${plural(selected.length, "elegido", "elegidos")})` : ""}
      </summary>
      {documents === null ? (
        <p className="muted">Cargando los documentos…</p>
      ) : (
        <fieldset>
          <legend className="sr-only">{legend}</legend>
          {documents.map((d) => (
            <label key={d.doc_id} className="check">
              <input type="checkbox" checked={selected.includes(d.doc_id)} onChange={() => toggle(d.doc_id)} />
              {documentName(d)} ({d.doc_id})
            </label>
          ))}
        </fieldset>
      )}
    </details>
  );
}
