// Mi biblioteca: lista de documentos, ficha y apertura del PDF.
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Api } from "./api";
import { isNarrow } from "./layout";
import { confidenceText, documentName, plural, thousands } from "./logic";
import type { OpenWindow } from "./openPdf";
import { BackToList, errorText, PdfButton, SectionHead } from "./parts";
import { normText } from "./vocabularyLogic";
import type { DocumentDetail, DocumentSummary, PrintedSummary } from "./types";

interface Props {
  api: Api;
  /** ``null`` mientras cargan. */
  documents: DocumentSummary[] | null;
  documentsError?: string | null;
  openWindow?: OpenWindow;
  /** Avisa de una ficha cambiada, para que la lista muestre el título nuevo. */
  onDocumentChanged?: (doc: DocumentSummary) => void;
}

function toReview(summary: PrintedSummary | null): number {
  return summary?.needs_review ?? 0;
}

/** ¿El documento coincide con el filtro? Todas las palabras escritas, sin tildes ni mayúsculas, en el título
 * (o el archivo), los autores, el año, la institución o el DOC_ID. */
export function documentMatches(doc: DocumentSummary, filter: string): boolean {
  const words = normText(filter).split(" ").filter(Boolean);
  if (words.length === 0) return true;
  const text = normText(
    [documentName(doc), doc.source_file, doc.doc_id, doc.authors, doc.year_period, doc.institution].filter(Boolean).join(" "),
  );
  return words.every((w) => text.includes(w));
}

export function Library({ api, documents, documentsError, openWindow, onDocumentChanged }: Props) {
  const [selected, setSelected] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const listRef = useRef<HTMLUListElement>(null);
  const backRef = useRef<HTMLButtonElement>(null);
  // Pantalla estrecha: la lista y la ficha van una a la vez. Al abrir una ficha el foco va a «Volver a la lista»;
  // al volver, al documento que estaba abierto.
  const focusNext = useRef<"back" | string | null>(null);

  useEffect(() => {
    const target = focusNext.current;
    if (target === null) return;
    focusNext.current = null;
    if (target === "back") backRef.current?.focus();
    else listRef.current?.querySelector<HTMLElement>(`[data-doc="${target}"]`)?.focus();
  }, [selected]);

  function open(docId: string) {
    if (isNarrow()) focusNext.current = "back";
    setSelected(docId);
  }

  function back() {
    focusNext.current = selected;
    setSelected(null);
  }

  const shown = documents?.filter((d) => documentMatches(d, filter)) ?? [];
  const filtering = filter.trim() !== "";

  return (
    <div className="library-page">
      <SectionHead title="Mi biblioteca">Tus documentos cargados, con su ficha, el PDF y las páginas impresas por verificar.</SectionHead>
      <div className={selected ? "library has-selection" : "library"}>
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
              Todavía no hay documentos. Se suben desde el PC con el programa «Enviar a mi biblioteca»; cuando termine la
              subida aparecen aquí.
            </p>
          ) : (
            <>
              <div className="list-filter">
                <label htmlFor="doc-filter">Filtrar por título, autor o DOC_ID</label>
                <input
                  id="doc-filter"
                  type="search"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                  autoComplete="off"
                  spellCheck={false}
                />
                {filtering && (
                  <p className="muted" role="status">
                    {shown.length === 0
                      ? `Ningún documento coincide con «${filter.trim()}».`
                      : `Se muestran ${shown.length} de ${plural(documents.length, "documento", "documentos")}.`}
                  </p>
                )}
              </div>
              <ul ref={listRef}>
                {shown.map((doc) => {
                  const review = toReview(doc.printed_page_summary);
                  const active = doc.doc_id === selected;
                  return (
                    <li key={doc.doc_id}>
                      <button
                        type="button"
                        className={active ? "doc-item active" : "doc-item"}
                        aria-pressed={active}
                        data-doc={doc.doc_id}
                        onClick={() => open(doc.doc_id)}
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
                        {review > 0 && (
                          <span className="doc-review">
                            {plural(review, "página impresa por verificar", "páginas impresas por verificar")}
                          </span>
                        )}
                        {!doc.has_pdf && <span className="doc-review">Sin PDF en el almacenamiento</span>}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </section>
        {selected ? (
          <div className="detail-column">
            <BackToList onClick={back} buttonRef={backRef} />
            <DocumentCard key={selected} api={api} docId={selected} openWindow={openWindow} onDocumentChanged={onDocumentChanged} />
          </div>
        ) : (
          documents !== null &&
          documents.length > 0 && <p className="panel hint">Elige un documento para ver su ficha y abrir el PDF.</p>
        )}
      </div>
    </div>
  );
}

function DocumentCard({
  api, docId, openWindow, onDocumentChanged,
}: {
  api: Api;
  docId: string;
  openWindow?: OpenWindow;
  onDocumentChanged?: (doc: DocumentSummary) => void;
}) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const focusHeading = useRef(false);

  // Al cerrar el formulario, el botón que tenía el foco ya no existe: el foco va al título de la ficha.
  useEffect(() => {
    if (!editing && focusHeading.current) {
      focusHeading.current = false;
      headingRef.current?.focus();
    }
  }, [editing]);

  function closeForm() {
    focusHeading.current = true;
    setEditing(false);
  }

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
        <h2 id="card-heading" ref={headingRef} tabIndex={-1}>
          {documentName(doc)}
        </h2>
        <span className="doc-id">{doc.doc_id}</span>
      </div>
      <p className="muted">
        {plural(doc.page_count, "página", "páginas")} · {plural(doc.chunk_count, "fragmento", "fragmentos")}
      </p>
      {editing ? (
        <FormEditor
          api={api}
          doc={doc}
          onCancel={closeForm}
          onSaved={(updated, text) => {
            setDoc(updated);
            setSaved(text);
            onDocumentChanged?.(updated);
            closeForm();
          }}
        />
      ) : (
        <>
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
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setSaved(null);
                setEditing(true);
              }}
            >
              Editar ficha
            </button>
            {!doc.has_pdf && <span className="muted">El PDF de este documento no está guardado en el almacenamiento.</span>}
          </div>
          {saved && (
            <div className="done" role="status">
              <p>{saved}</p>
            </div>
          )}
        </>
      )}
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

/** Campos de la ficha que se editan desde la web, con su nombre y su largo máximo (los del servidor). */
const FORM_FIELDS = [
  { name: "title", label: "Título", maxLength: 1000, help: "Si queda vacío, se muestra el nombre del archivo." },
  { name: "authors", label: "Autor(es) / institución", maxLength: 500 },
  { name: "year_period", label: "Año / período", maxLength: 100 },
  { name: "institution", label: "Organismo / institución / revista", maxLength: 500 },
] as const;

type FormName = (typeof FORM_FIELDS)[number]["name"];

const SAVED_NAMES: Record<string, string> = {
  title: "título",
  authors: "autores",
  year_period: "año o período",
  institution: "institución",
};

function FormEditor({
  api, doc, onCancel, onSaved,
}: {
  api: Api;
  doc: DocumentDetail;
  onCancel: () => void;
  onSaved: (doc: DocumentDetail, text: string) => void;
}) {
  const original = Object.fromEntries(FORM_FIELDS.map((f) => [f.name, doc[f.name] ?? ""])) as Record<FormName, string>;
  const [values, setValues] = useState(original);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const formRef = useRef<HTMLFormElement>(null);
  // «Editar ficha» desaparece al abrir el formulario: el foco pasa al primer campo.
  useEffect(() => {
    formRef.current?.querySelector<HTMLElement>("input")?.focus();
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    // Solo se envían los campos cambiados; uno vaciado va como "" y el servidor lo borra.
    const changes: Partial<Record<FormName, string>> = {};
    for (const f of FORM_FIELDS) {
      if (values[f.name].trim() !== original[f.name].trim()) changes[f.name] = values[f.name].trim();
    }
    if (Object.keys(changes).length === 0) {
      setError("No cambiaste nada.");
      return;
    }
    busy.current = true;
    setSaving(true);
    setError(null);
    try {
      const result = await api.patch<{ document: DocumentDetail; changed: string[] }>(
        `/documents/${encodeURIComponent(doc.doc_id)}`,
        changes,
      );
      const names = result.changed.map((n) => SAVED_NAMES[n] ?? n).join(", ");
      onSaved(result.document, names ? `Ficha guardada: ${names}.` : "La ficha no cambió.");
    } catch (err) {
      setError(errorText(err));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  return (
    <form ref={formRef} className="edit-form" onSubmit={submit} noValidate aria-label={`Editar la ficha de ${doc.doc_id}`}>
      <p className="help muted">Cambia solo la ficha de este sistema: tu matriz de Excel no cambia.</p>
      <div className="form-grid">
        {FORM_FIELDS.map((f) => {
          const id = `form-${f.name}`;
          const help = "help" in f ? f.help : null;
          return (
            <div key={f.name} className={f.name === "title" ? "field field-wide" : "field"}>
              <label htmlFor={id}>{f.label}</label>
              <input
                id={id}
                type="text"
                maxLength={f.maxLength}
                value={values[f.name]}
                aria-describedby={help ? `${id}-help` : undefined}
                onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
              />
              {help && (
                <p className="help muted" id={`${id}-help`}>
                  {help}
                </p>
              )}
            </div>
          );
        })}
      </div>
      {error && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="primary" aria-disabled={saving || undefined}>
          Guardar ficha
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
