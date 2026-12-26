// Mi biblioteca: lista de documentos, ficha y apertura del PDF.
import { useEffect, useState } from "react";
import type { Api } from "./api";
import { confidenceText, plural, thousands } from "./logic";
import type { OpenWindow } from "./openPdf";
import { errorText, PdfButton } from "./parts";
import type { DocumentDetail, DocumentSummary, PrintedSummary } from "./types";

interface Props {
  api: Api;
  /** ``null`` mientras cargan. */
  documents: DocumentSummary[] | null;
  documentsError?: string | null;
  openWindow?: OpenWindow;
}

export function documentName(doc: Pick<DocumentSummary, "title" | "source_file">): string {
  return doc.title?.trim() || doc.source_file;
}

function toReview(summary: PrintedSummary | null): number {
  return summary?.needs_review ?? 0;
}

export function Library({ api, documents, documentsError, openWindow }: Props) {
  const [selected, setSelected] = useState<string | null>(null);

  return (
    <div className="library">
      <section className="panel doc-list" aria-labelledby="docs-heading">
        <h2 id="docs-heading">Documentos</h2>
        {documentsError ? (
          <p className="alert" role="alert">
            {documentsError}
          </p>
        ) : documents === null ? (
          <p className="muted">Cargando los documentos…</p>
        ) : documents.length === 0 ? (
          <p className="empty">
            Todavía no hay documentos. Se suben desde el PC con el procesador; cuando termine la subida aparecen aquí.
          </p>
        ) : (
          <ul>
            {documents.map((doc) => {
              const review = toReview(doc.printed_page_summary);
              const active = doc.doc_id === selected;
              return (
                <li key={doc.doc_id}>
                  <button
                    type="button"
                    className={active ? "doc-item active" : "doc-item"}
                    aria-pressed={active}
                    onClick={() => setSelected(doc.doc_id)}
                  >
                    <span className="doc-title">{documentName(doc)}</span>
                    <span className="doc-meta">
                      <span className="doc-id">{doc.doc_id}</span>
                      {[doc.authors, doc.year_period, plural(doc.page_count, "página", "páginas")]
                        .filter(Boolean)
                        .map((part) => (
                          <span key={part}> · {part}</span>
                        ))}
                    </span>
                    {review > 0 && <span className="doc-review">{plural(review, "página impresa por verificar", "páginas impresas por verificar")}</span>}
                    {!doc.has_pdf && <span className="doc-review">Sin PDF en el almacenamiento</span>}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>
      {selected ? (
        <DocumentCard key={selected} api={api} docId={selected} openWindow={openWindow} />
      ) : (
        documents !== null &&
        documents.length > 0 && <p className="panel hint">Elige un documento para ver su ficha y abrir el PDF.</p>
      )}
    </div>
  );
}

function DocumentCard({ api, docId, openWindow }: { api: Api; docId: string; openWindow?: OpenWindow }) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .get<DocumentDetail>(`/documents/${encodeURIComponent(docId)}`)
      .then((d) => active && setDoc(d))
      .catch((e) => active && setError(errorText(e)));
    return () => {
      active = false;
    };
  }, [api, docId]);

  if (error)
    return (
      <p className="panel alert" role="alert">
        {error}
      </p>
    );
  if (!doc) return <p className="panel muted">Cargando la ficha…</p>;

  const summary = doc.printed_page_summary ?? {};
  const fields: Array<[string, string | null]> = [
    ["Autor(es) / institución", doc.authors],
    ["Año / período", doc.year_period],
    ["Tipo de fuente", doc.source_type],
    ["Organismo / institución / revista", doc.institution],
    ["Categoría del corpus", doc.corpus_category],
    ["Período al que se refiere", doc.referenced_period],
    ["Archivo", doc.source_file],
  ];

  return (
    <section className="panel doc-card enter" aria-labelledby="card-heading">
      <div className="card-head">
        <h2 id="card-heading">{documentName(doc)}</h2>
        <span className="doc-id">{doc.doc_id}</span>
      </div>
      <p className="muted">
        {plural(doc.page_count, "página", "páginas")} · {plural(doc.chunk_count, "fragmento", "fragmentos")}
      </p>
      <dl className="fields">
        {fields
          .filter(([, value]) => value)
          .map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>
      <div className="actions">
        <PdfButton api={api} docId={doc.doc_id} pdfPage={null} label="Abrir PDF" openWindow={openWindow} disabled={!doc.has_pdf} className="primary" />
        {!doc.has_pdf && <span className="muted">El PDF de este documento no está guardado en el almacenamiento.</span>}
      </div>
      <h3>Páginas impresas</h3>
      <p className="muted">
        {thousands(summary.high ?? 0)} con confianza alta · {thousands(summary.inferred ?? 0)} inferidas · {thousands(summary.none ?? 0)} sin
        número · {thousands(summary.manual ?? 0)} con ajuste manual.
      </p>
      {doc.pages_to_review.length === 0 ? (
        <p>No hay páginas impresas por verificar.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <caption>{plural(doc.pages_to_review.length, "página por verificar", "páginas por verificar")}</caption>
            <thead>
              <tr>
                <th scope="col">Página del PDF</th>
                <th scope="col">Página impresa</th>
                <th scope="col">Confianza</th>
                <th scope="col">Se leyó</th>
              </tr>
            </thead>
            <tbody>
              {doc.pages_to_review.map((p) => (
                <tr key={p.pdf_page}>
                  <td>PDF {p.pdf_page}</td>
                  <td>{p.printed_page ? `p. ${p.printed_page}` : ""}</td>
                  <td>{confidenceText(p.confidence)}</td>
                  <td>{p.raw ? `«${p.raw}»` : "Sin lectura"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
