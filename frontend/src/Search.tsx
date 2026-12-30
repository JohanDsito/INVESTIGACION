// Buscar en mi biblioteca: consulta, opciones, resultados con su página y "mostrar más".
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Api } from "./api";
import { appendHits, documentName, MAX_RESULTS, nextLimit, PAGE_SIZE, pdfPageFor, plural, searchPath, type SearchOptions } from "./logic";
import type { OpenWindow } from "./openPdf";
import { isNarrow } from "./layout";
import { DocFilter, errorText, Highlighted, OcrReviewNote, PageBadge, PdfButton, SectionHead } from "./parts";
import type { DocCount, DocumentSummary, EvidenceSource, Hit, SearchResponse } from "./types";

interface Props {
  api: Api;
  documents: DocumentSummary[] | null;
  openWindow?: OpenWindow;
  onSaveEvidence?: (source: EvidenceSource) => void;
}

type Mode = "new" | "more";

export function summaryText(r: SearchResponse): string {
  const parts = [`${r.total_is_upper_bound ? "hasta " : ""}${plural(r.total, "coincidencia exacta", "coincidencias exactas")}`];
  if (r.approximate_status === "done") parts.push(plural(r.approximate_total ?? 0, "aproximada", "aproximadas"));
  else if (r.approximate_status === "cut") parts.push("aproximada cortada");
  else if (r.approximate_status === "not_needed") parts.push("aproximadas sin calcular");
  parts.push(r.order_label);
  return parts.join(" · ");
}

function sourceText(hit: Hit): string {
  if (hit.source === "approximate") {
    return hit.similarity === null ? "Aproximada" : `Aproximada · parecido ${Math.round(hit.similarity * 100)} %`;
  }
  return "Coincidencia exacta";
}

export function Search({ api, documents, openWindow, onSaveEvidence }: Props) {
  const [text, setText] = useState("");
  const [synonyms, setSynonyms] = useState(true);
  const [approximate, setApproximate] = useState(true);
  const [docs, setDocs] = useState<string[]>([]);
  // Las opciones van en un recuadro: abierto en pantalla ancha, cerrado en el celular (la consulta queda a la vista).
  const [optionsOpen, setOptionsOpen] = useState(() => !isNarrow());
  const [last, setLast] = useState<SearchOptions | null>(null);
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [hits, setHits] = useState<Hit[]>([]);
  const [loading, setLoading] = useState<Mode | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [moreError, setMoreError] = useState<string | null>(null);
  const [fullDoc, setFullDoc] = useState("");
  const request = useRef(0);

  const hasPdf = new Map((documents ?? []).map((d) => [d.doc_id, d.has_pdf]));

  // Mientras carga, los botones se marcan con aria-disabled y no con disabled: así conservan el
  // foco del teclado (un botón desactivado lo pierde y el foco salta al principio de la página).
  const loadingNow = useRef<Mode | null>(null);

  // «Buscar solo aquí» desaparece con la búsqueda nueva: el foco pasa al resumen (o al campo de
  // búsqueda si falló) para que no caiga al principio de la página.
  const summaryRef = useRef<HTMLParagraphElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const focusAfter = useRef(false);
  useEffect(() => {
    if (!focusAfter.current || loading !== null) return;
    focusAfter.current = false;
    (summaryRef.current ?? inputRef.current)?.focus();
  }, [result, error, loading]);

  function onlyIn(docId: string) {
    if (!last || loadingNow.current !== null) return;
    setDocs([docId]);
    setFullDoc(docId);
    focusAfter.current = true;
    void run({ ...last, docs: [docId], limit: PAGE_SIZE }, "new");
  }

  async function run(options: SearchOptions, mode: Mode) {
    const id = ++request.current;
    loadingNow.current = mode;
    setLoading(mode);
    setMoreError(null);
    if (mode === "new") setError(null);
    try {
      const response = await api.get<SearchResponse>(searchPath(options));
      if (id !== request.current) return; // llegó otra búsqueda después
      setHits((prev) => (mode === "more" ? appendHits(prev, response.hits) : response.hits));
      setResult(response);
      setLast(options);
    } catch (e) {
      if (id !== request.current) return;
      if (mode === "more") {
        setMoreError(errorText(e));
      } else {
        setError(errorText(e));
        setResult(null);
        setHits([]);
        setLast(null);
      }
    } finally {
      if (id === request.current) {
        loadingNow.current = null;
        setLoading(null);
      }
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (loadingNow.current === "new") return;
    const q = text.trim();
    if (!q) {
      setError("Escribe qué quieres buscar.");
      return;
    }
    setFullDoc(docs.length === 1 ? docs[0] : "");
    void run({ q, docs, limit: PAGE_SIZE, synonyms, approximate }, "new");
  }

  const more = last && result && result.hits.length >= last.limit ? nextLimit(last.limit) : null;
  const atMax = last !== null && result !== null && last.limit >= MAX_RESULTS && result.hits.length >= MAX_RESULTS;

  return (
    <div className="search">
      <SectionHead title="Buscar en mi biblioteca">
        Busca palabras o frases dentro de tus documentos y obtén cada fragmento con su página.
      </SectionHead>
      <form className="panel search-form" onSubmit={submit} noValidate>
        <div className="search-row">
          <label htmlFor="q" className="sr-only">
            Buscar en los documentos
          </label>
          <input
            id="q"
            ref={inputRef}
            type="search"
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-describedby="q-help"
            autoComplete="off"
            spellCheck={false}
          />
          <button type="submit" className="primary" aria-disabled={loading === "new" || undefined}>
            Buscar
          </button>
        </div>
        <p id="q-help" className="help">
          Las palabras deben aparecer todas. «Frase exacta» o "frase exacta" entre comillas. Un guion delante excluye: -habitus.
        </p>
        <details className="search-options" open={optionsOpen} onToggle={(e) => setOptionsOpen(e.currentTarget.open)}>
          <summary>
            <strong>Opciones de búsqueda:</strong> <span className="muted">{searchOptionsText(synonyms, approximate, docs.length)}</span>
          </summary>
          <div className="options">
            <label className="check">
              <input type="checkbox" checked={synonyms} onChange={(e) => setSynonyms(e.target.checked)} />
              Buscar también los sinónimos de la lista
            </label>
            <label className="check">
              <input type="checkbox" checked={approximate} onChange={(e) => setApproximate(e.target.checked)} />
              Incluir la búsqueda aproximada (tolera errores de OCR)
            </label>
          </div>
          <DocFilter
            documents={documents}
            selected={docs}
            onChange={setDocs}
            summary="Buscar solo en algunos documentos"
            legend="Documentos en los que buscar"
          />
        </details>
        {error && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
      </form>

      <section className="results" aria-label="Resultados" aria-busy={loading !== null}>
        {loading === "new" && <p className="muted loading">Buscando…</p>}
        {result && (
          <>
            <p className="summary" role="status" ref={summaryRef} tabIndex={-1}>
              {summaryText(result)}
            </p>
            {result.warnings.map((w) => (
              <p key={w} className="notice">
                {w}
              </p>
            ))}
            {(result.doc_counts ?? []).length > 0 && (
              <DocCounts
                counts={result.doc_counts ?? []}
                upperBound={result.total_is_upper_bound}
                busy={loading !== null}
                onOnly={onlyIn}
              />
            )}
            {result.notes.map((n) => (
              <p key={n} className="note">
                {n}
              </p>
            ))}
            {result.approximate_status === "cut" && documents && documents.length > 0 && (
              <div className="panel full-approx">
                <label htmlFor="full-doc">Documento para la búsqueda aproximada completa</label>
                <div className="search-row">
                  <select id="full-doc" value={fullDoc} onChange={(e) => setFullDoc(e.target.value)}>
                    <option value="">Elige un documento</option>
                    {documents.map((d) => (
                      <option key={d.doc_id} value={d.doc_id}>
                        {documentName(d)} ({d.doc_id})
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="secondary"
                    disabled={!fullDoc || loading !== null}
                    onClick={() =>
                      last && run({ ...last, docs: [fullDoc], limit: PAGE_SIZE, approximate: true, approximateFull: true }, "new")
                    }
                  >
                    Buscar aproximada completa en un documento
                  </button>
                </div>
              </div>
            )}
            {hits.length === 0 ? (
              <p className="panel empty">
                No se encontró nada. Prueba con menos palabras, sin comillas, con los sinónimos activados o con la búsqueda
                aproximada.
              </p>
            ) : (
              <ol className="hits">
                {hits.map((h) => (
                  <li key={h.ref}>
                    <HitCard hit={h} api={api} openWindow={openWindow} hasPdf={hasPdf.get(h.doc_id)} onSave={onSaveEvidence} />
                  </li>
                ))}
              </ol>
            )}
            {more !== null && last && (
              <div className="more">
                <button
                  type="button"
                  className="secondary"
                  aria-disabled={loading !== null || undefined}
                  onClick={() => {
                    if (loadingNow.current === null) void run({ ...last, limit: more }, "more");
                  }}
                >
                  {loading === "more" ? "Cargando…" : `Mostrar más (${PAGE_SIZE} más)`}
                </button>
                {moreError && (
                  <span className="inline-error" role="alert">
                    {moreError}
                  </span>
                )}
              </div>
            )}
            {atMax && (
              <p className="muted">
                Se muestran como máximo {MAX_RESULTS} resultados. Para ver otros, añade una palabra o elige un documento.
              </p>
            )}
          </>
        )}
      </section>
    </div>
  );
}

/** Sin ordenar: cuántas coincidencias hay en cada documento, con un botón para buscar solo en él. */
function DocCounts({ counts, upperBound, busy, onOnly }: {
  counts: DocCount[];
  upperBound: boolean;
  busy: boolean;
  onOnly: (docId: string) => void;
}) {
  return (
    <div className="panel doc-counts">
      <h2 id="doc-counts-title">Coincidencias por documento</h2>
      <ul aria-labelledby="doc-counts-title">
        {counts.map((c) => (
          <li key={c.doc_id}>
            <span>
              {documentName(c)} <span className="doc-id">{c.doc_id}</span>: {upperBound ? "hasta " : ""}
              {plural(c.count, "fragmento", "fragmentos")}
            </span>
            <button
              type="button"
              className="secondary"
              aria-label={`Buscar solo aquí: ${documentName(c)} (${c.doc_id})`}
              aria-disabled={busy || undefined}
              onClick={() => onOnly(c.doc_id)}
            >
              Buscar solo aquí
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function HitCard({ hit, api, openWindow, hasPdf, onSave }: {
  hit: Hit;
  api: Api;
  openWindow?: OpenWindow;
  hasPdf?: boolean;
  onSave?: (source: EvidenceSource) => void;
}) {
  const pages = hit.match_pages.length ? hit.match_pages : hit.pages;
  const pdfPage = pdfPageFor(hit);
  return (
    <article className="hit enter" data-ref={hit.ref}>
      <header className="hit-head">
        <h3>
          {documentName(hit)} <span className="doc-id">{hit.doc_id}</span>
        </h3>
        <div className="tags">
          <PageBadge label={hit.page_label} pages={pages} pdfPage={pdfPage} />
          <span className={hit.source === "approximate" ? "source source-approx" : "source"}>{sourceText(hit)}</span>
        </div>
      </header>
      <OcrReviewNote pages={pages} />
      <p className="hit-text">
        <Highlighted text={hit.text} spans={hit.highlights} />
      </p>
      <div className="actions">
        <PdfButton api={api} docId={hit.doc_id} pdfPage={pdfPage} label="Abrir PDF en esa página" openWindow={openWindow} disabled={hasPdf === false} />
        {onSave && (
          <button type="button" className="secondary" onClick={() => onSave({ kind: "chunk", hit })}>
            Guardar como evidencia
          </button>
        )}
      </div>
    </article>
  );
}

/** Resumen de las opciones, para verlas con el recuadro cerrado. */
export function searchOptionsText(synonyms: boolean, approximate: boolean, docs: number): string {
  return [
    synonyms ? "con sinónimos" : "sin sinónimos",
    approximate ? "con aproximada" : "sin aproximada",
    docs === 0 ? "en todos los documentos" : `en ${plural(docs, "documento", "documentos")}`,
  ].join(" · ");
}
