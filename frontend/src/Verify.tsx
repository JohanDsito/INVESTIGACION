// Verificar cita: ¿está esta cita en mis documentos, y en qué página? Sin sinónimos (R2).
import { useRef, useState, type FormEvent } from "react";
import type { Api } from "./api";
import { documentName, percent, plural, thousands, verdictText } from "./logic";
import type { OpenWindow } from "./openPdf";
import { DocFilter, errorText, OcrReviewNote, PageBadge, PdfButton, SectionHead } from "./parts";
import type { DocumentSummary, EvidenceSource, QuoteMatch, VerdictCode, VerifyResponse } from "./types";

export const MAX_QUOTE = 20_000; // el máximo que acepta la API (MAX_QUOTE)

interface Props {
  api: Api;
  documents: DocumentSummary[] | null;
  openWindow?: OpenWindow;
  onSaveEvidence?: (source: EvidenceSource) => void;
}

function Verdict({ code, similarity }: { code: VerdictCode; similarity: number }) {
  return <span className={`verdict verdict-${code}`}>{`${verdictText(code)} · ${percent(similarity)}`}</span>;
}

function MatchCard({ match, api, openWindow, hasPdf, onSave }: {
  match: QuoteMatch;
  api: Api;
  openWindow?: OpenWindow;
  hasPdf?: boolean;
  onSave?: () => void;
}) {
  const pdfPage = match.pages[0]?.pdf_page ?? null;
  return (
    <article className="hit enter">
      <header className="hit-head">
        <h3>
          {documentName(match)} <span className="doc-id">{match.doc_id}</span>
        </h3>
        <div className="tags">
          <PageBadge label={match.page_label} pages={match.pages} pdfPage={pdfPage} />
          <Verdict code={match.verdict_code} similarity={match.similarity} />
        </div>
      </header>
      <OcrReviewNote pages={match.pages} />
      <blockquote className="passage">{match.passage}</blockquote>
      <div className="actions">
        <PdfButton api={api} docId={match.doc_id} pdfPage={pdfPage} label="Abrir PDF en esa página" openWindow={openWindow} disabled={hasPdf === false} />
        {onSave && (
          <button type="button" className="secondary" onClick={onSave}>
            Guardar como evidencia
          </button>
        )}
      </div>
    </article>
  );
}

export function Verify({ api, documents, openWindow, onSaveEvidence }: Props) {
  const [quote, setQuote] = useState("");
  const [docs, setDocs] = useState<string[]>([]);
  const [result, setResult] = useState<VerifyResponse | null>(null);
  // La cita tal como se verificó (recortada): la que se guarda, aunque luego cambie el cuadro.
  const [verified, setVerified] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef(0);
  // aria-disabled y no disabled mientras compara, para que el botón conserve el foco del teclado.
  const busyNow = useRef(false);
  const hasPdf = new Map((documents ?? []).map((d) => [d.doc_id, d.has_pdf]));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busyNow.current) return;
    const text = quote.trim();
    if (!text) {
      setError("Pega la cita que quieres verificar.");
      return;
    }
    if (text.length > MAX_QUOTE) {
      setError(`La cita es demasiado larga: como máximo ${thousands(MAX_QUOTE)} caracteres.`);
      return;
    }
    const id = ++request.current;
    setError(null);
    busyNow.current = true;
    setBusy(true);
    try {
      const body = docs.length > 0 ? { quote: text, doc_ids: docs } : { quote: text };
      const response = await api.post<VerifyResponse>("/verify", body);
      if (id === request.current) {
        setResult(response);
        setVerified(text);
      }
    } catch (e) {
      if (id === request.current) {
        setResult(null);
        setError(errorText(e));
      }
    } finally {
      if (id === request.current) {
        busyNow.current = false;
        setBusy(false);
      }
    }
  }

  return (
    <div className="search">
      <SectionHead title="Verificar cita">Pega una cita y comprueba en qué documento y página está.</SectionHead>
      <form className="panel search-form" onSubmit={submit} noValidate>
        <label htmlFor="quote">Cita que quieres verificar</label>
        <textarea
          id="quote"
          rows={5}
          value={quote}
          onChange={(e) => setQuote(e.target.value)}
          aria-describedby="quote-help"
          spellCheck={false}
        />
        <p id="quote-help" className="help">
          Pega la cita tal como la tienes en tu texto. El verificador la compara letra por letra con tus documentos, sin
          sinónimos ni palabras de la misma familia, y dice si está y en qué página.
          {quote.length > 0 && ` ${plural(quote.length, "carácter", "caracteres")} de ${thousands(MAX_QUOTE)}.`}
        </p>
        <DocFilter
          documents={documents}
          selected={docs}
          onChange={setDocs}
          summary="Verificar solo en algunos documentos"
          legend="Documentos en los que verificar"
        />
        <div className="actions">
          <button type="submit" className="primary" aria-disabled={busy || undefined}>
            Verificar
          </button>
          {busy && <span className="muted">Comparando la cita con tus documentos…</span>}
        </div>
        {error && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
      </form>

      {result && (
        <section className="results" aria-label="Resultado de la verificación">
          <div className={`panel verdict-panel verdict-panel-${result.verdict_code}`} role="status">
            <p className="verdict-line">
              <Verdict code={result.verdict_code} similarity={result.similarity} />
            </p>
            {result.verdict_code === "match" && <p>La cita está en tus documentos. Revisa la página de cada aparición.</p>}
            {result.verdict_code === "partial" && (
              <p>Hay un pasaje muy parecido pero no igual: compáralo con la imagen de la página antes de citarlo.</p>
            )}
            {result.verdict_code === "not_found" && (
              <p>La cita no se encontró en tus documentos: no la uses como verificada.</p>
            )}
            {result.pieces > 1 && <p className="muted">Por su largo, la cita se comparó en {result.pieces} trozos.</p>}
            <p className="muted">El verificador no usa sinónimos.</p>
          </div>

          {result.matches.length > 0 ? (
            <>
              <h2>{plural(result.matches.length, "aparición", "apariciones")} de 75 % o más</h2>
              <ol className="hits">
                {result.matches.map((m, i) => (
                  <li key={`${m.doc_id}-${m.pages[0]?.pdf_page ?? i}-${i}`}>
                    <MatchCard
                      match={m}
                      api={api}
                      openWindow={openWindow}
                      hasPdf={hasPdf.get(m.doc_id)}
                      onSave={onSaveEvidence && (() => onSaveEvidence({ kind: "quote", quote: verified, match: m }))}
                    />
                  </li>
                ))}
              </ol>
            </>
          ) : result.closest ? (
            <section className="closest" aria-labelledby="closest-heading">
              <h2 id="closest-heading">Lo más parecido</h2>
              <p className="muted">Es solo una pista para buscar a mano: no verifica la cita.</p>
              <MatchCard match={result.closest} api={api} openWindow={openWindow} hasPdf={hasPdf.get(result.closest.doc_id)} />
            </section>
          ) : (
            <p className="panel empty">No hay ningún pasaje parecido en los documentos.</p>
          )}
        </section>
      )}
    </div>
  );
}
