// Mis evidencias (Paso 4, tarea 6): lista (activas por defecto), detalle con historial, editar
// (sin tocar cita, DOC_ID ni páginas), descartar con motivo y restaurar.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { Api } from "./api";
import { EvidenceFieldsForm } from "./EvidenceFields";
import { ExportMatrix, type SaveFile } from "./ExportMatrix";
import {
  bogotaTime,
  changedFields,
  fieldLabel,
  fieldsFromEvidence,
  historyText,
  statusLabel,
} from "./evidenceLogic";
import { documentName, percent, plural } from "./logic";
import type { OpenWindow } from "./openPdf";
import { isNarrow } from "./layout";
import { BackToList, errorText, PageBadge, PdfButton, SectionHead } from "./parts";
import type { DocumentSummary, Evidence, EvidenceFields, EvidenceResult, EvidencesResponse, FieldName, Lists } from "./types";

interface Props {
  api: Api;
  lists: Lists | null;
  documents: DocumentSummary[] | null;
  focus: string | null; // EVID_ID que se abre al llegar (la recién guardada)
  reloadKey: number;
  openWindow?: OpenWindow;
  saveFile?: SaveFile;
}

const SNIPPET = 160;

function snippet(text: string): string {
  return text.length > SNIPPET ? `${text.slice(0, SNIPPET).trimEnd()}…` : text;
}

function pageLabel(e: Evidence): string {
  return e.page_locator ?? "sin página";
}

function listPath(includeDiscarded: boolean, doc: string): string {
  const params = new URLSearchParams();
  if (includeDiscarded) params.set("include_discarded", "true");
  if (doc) params.set("doc", doc);
  const query = params.toString();
  return query ? `/evidences?${query}` : "/evidences";
}

type Mode = "view" | "edit" | "discard" | "restore";

export function Evidences({ api, lists, documents, focus, reloadKey, openWindow, saveFile }: Props) {
  const [exporting, setExporting] = useState(false);
  const exportButton = useRef<HTMLButtonElement>(null);
  const focusExport = useRef(false);
  const [includeDiscarded, setIncludeDiscarded] = useState(false);
  const [doc, setDoc] = useState("");
  const [items, setItems] = useState<Evidence[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [listVersion, setListVersion] = useState(0);
  const [selected, setSelected] = useState<string | null>(focus);
  const [detail, setDetail] = useState<Evidence | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("view");
  const [message, setMessage] = useState<{ text: string; warnings: string[] } | null>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const backRef = useRef<HTMLButtonElement>(null);
  // Pantalla estrecha: la lista y el detalle van uno a la vez (como en «Mi biblioteca»).
  const focusNext = useRef<"back" | string | null>(null);

  useEffect(() => {
    const target = focusNext.current;
    if (target === null) return;
    focusNext.current = null;
    if (target === "back") backRef.current?.focus();
    else listRef.current?.querySelector<HTMLElement>(`[data-evid="${target}"]`)?.focus();
  }, [selected]);

  useEffect(() => {
    if (!exporting && focusExport.current) {
      focusExport.current = false;
      exportButton.current?.focus();
    }
  }, [exporting]);

  useEffect(() => {
    if (focus) {
      setExporting(false);
      setSelected(focus);
      setMode("view");
      setMessage(null);
    }
  }, [focus, reloadKey]);

  useEffect(() => {
    let active = true;
    setListError(null);
    api
      .get<EvidencesResponse>(listPath(includeDiscarded, doc))
      .then((r) => active && setItems(r.evidences))
      .catch((e) => active && setListError(errorText(e)));
    return () => {
      active = false;
    };
  }, [api, includeDiscarded, doc, reloadKey, listVersion]);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      return;
    }
    let active = true;
    setDetailError(null);
    api
      .get<Evidence>(`/evidences/${encodeURIComponent(selected)}`)
      .then((e) => active && setDetail(e))
      .catch((e) => active && setDetailError(errorText(e)));
    return () => {
      active = false;
    };
  }, [api, selected, reloadKey]);

  function open(evidId: string) {
    if (isNarrow()) focusNext.current = "back";
    setSelected(evidId);
    setMode("view");
    setMessage(null);
  }

  function back() {
    focusNext.current = selected;
    setSelected(null);
    setMode("view");
    setMessage(null);
  }

  // Tras editar, descartar o restaurar: la evidencia que devolvió la API y el historial al día.
  async function applied(result: EvidenceResult, text: string) {
    setMode("view");
    setMessage({ text, warnings: result.warnings });
    setDetail({ ...result.evidence, history: detail?.history });
    setListVersion((v) => v + 1);
    try {
      const fresh = await api.get<Evidence>(`/evidences/${encodeURIComponent(result.evidence.evid_id)}`);
      setDetail({ ...result.evidence, history: fresh.history });
    } catch {
      // el historial se verá al volver a abrirla
    }
  }

  const hasPdf = new Map((documents ?? []).map((d) => [d.doc_id, d.has_pdf]));

  function closeExport() {
    focusExport.current = true;
    setExporting(false);
    setListVersion((v) => v + 1);
  }

  if (exporting) {
    return (
      <div className="evidences">
        <SectionHead title="Mis evidencias">Las evidencias que guardaste, listas para revisar, editar o descartar.</SectionHead>
        <ExportMatrix api={api} onBack={closeExport} saveFile={saveFile} />
      </div>
    );
  }

  return (
    <div className={selected ? "evidences has-selection" : "evidences"}>
      <SectionHead title="Mis evidencias">Las evidencias que guardaste, listas para revisar, editar o descartar.</SectionHead>
      <div className="panel filters">
        <label className="check">
          <input type="checkbox" checked={includeDiscarded} onChange={(e) => setIncludeDiscarded(e.target.checked)} />
          Mostrar también las descartadas
        </label>
        <div className="field inline-field">
          <label htmlFor="evidence-doc">Documento</label>
          <select id="evidence-doc" value={doc} onChange={(e) => setDoc(e.target.value)}>
            <option value="">Todos los documentos</option>
            {(documents ?? []).map((d) => (
              <option key={d.doc_id} value={d.doc_id}>
                {`${documentName(d)} (${d.doc_id})`}
              </option>
            ))}
          </select>
        </div>
        <button ref={exportButton} type="button" className="export-open" onClick={() => setExporting(true)}>
          Exportar a mi matriz
        </button>
      </div>

      <div className="library">
        <section className="doc-list" aria-label="Lista de evidencias">
          {listError ? (
            <p className="alert" role="alert">
              {listError}
            </p>
          ) : items === null ? (
            <p className="muted">Cargando las evidencias…</p>
          ) : items.length === 0 ? (
            <EmptyList includeDiscarded={includeDiscarded} filtered={doc !== ""} />
          ) : (
            <>
              <p className="muted">{plural(items.length, "evidencia", "evidencias")}</p>
              <ul ref={listRef}>
                {items.map((e) => (
                  <li key={e.evid_id}>
                    <button
                      type="button"
                      className={e.evid_id === selected ? "doc-item active" : "doc-item"}
                      aria-pressed={e.evid_id === selected}
                      data-evid={e.evid_id}
                      onClick={() => open(e.evid_id)}
                    >
                      <span className="doc-title">
                        {e.evid_id} <span className="doc-id">{e.doc_id}</span>
                      </span>
                      <span className="tags">
                        <PageBadge label={pageLabel(e)} pages={e.pages} pdfPage={e.pdf_page_start} />
                        {e.discarded && <span className="source discarded">Descartada: {e.discard_reason}</span>}
                      </span>
                      <span className="doc-meta">{snippet(e.quote)}</span>
                      <span className="doc-meta">
                        {[
                          e.evidence_status && lists ? statusLabel(e.evidence_status, lists) : e.evidence_status,
                          e.theory_code,
                          e.verification_status,
                          e.registered_on,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>

        <div className="detail-column">
          {selected && <BackToList onClick={back} buttonRef={backRef} />}
          {detailError && (
            <p className="alert" role="alert">
              {detailError}
            </p>
          )}
          {selected && detail && detail.evid_id === selected && (
            <Detail
              key={detail.evid_id}
              api={api}
              lists={lists}
              documents={documents}
              evidence={detail}
              mode={mode}
              setMode={setMode}
              message={message}
              hasPdf={hasPdf.get(detail.doc_id)}
              openWindow={openWindow}
              onApplied={applied}
            />
          )}
          {!selected && items && items.length > 0 && <p className="muted">Elige una evidencia para ver todos sus datos.</p>}
        </div>
      </div>
    </div>
  );
}

/** Lista vacía: si solo se ven las activas, no dice que no haya evidencias (puede haber descartadas). */
function EmptyList({ includeDiscarded, filtered }: { includeDiscarded: boolean; filtered: boolean }) {
  const text = includeDiscarded
    ? filtered
      ? "No hay evidencias de este documento."
      : "Todavía no hay evidencias guardadas."
    : filtered
      ? "No hay evidencias activas de este documento."
      : "Todavía no hay evidencias activas.";
  return (
    <div className="panel empty">
      <p>{text}</p>
      {!includeDiscarded && <p className="help">Las descartadas no se muestran: marca «Mostrar también las descartadas».</p>}
    </div>
  );
}

interface DetailProps {
  api: Api;
  lists: Lists | null;
  documents: DocumentSummary[] | null;
  evidence: Evidence;
  mode: Mode;
  setMode: (m: Mode) => void;
  message: { text: string; warnings: string[] } | null;
  hasPdf?: boolean;
  openWindow?: OpenWindow;
  onApplied: (result: EvidenceResult, text: string) => Promise<void>;
}

function Value({ value }: { value: string | null }) {
  return value ? <>{value}</> : <span className="muted">Sin llenar</span>;
}

function Detail({ api, lists, documents, evidence: e, mode, setMode, message, hasPdf, openWindow, onApplied }: DetailProps) {
  const heading = `evidence-${e.evid_id}`;
  // Al cerrar un formulario (guardado o cancelado) su botón desaparece: el foco vuelve al título.
  const headingRef = useRef<HTMLHeadingElement>(null);
  const previousMode = useRef(mode);
  useEffect(() => {
    if (previousMode.current !== "view" && mode === "view") headingRef.current?.focus();
    previousMode.current = mode;
  }, [mode]);
  const label = (name: string) => fieldLabel(name, lists);
  const code = lists?.theory_codes.find((c) => c.code === e.theory_code);
  const rows: [string, ReactNode][] = [
    ["DOC_ID", `${e.doc_id} · ${documentName(e)}`],
    [label("registered_on"), e.registered_on],
    [label("evidence_status"), <Value value={e.evidence_status && lists ? statusLabel(e.evidence_status, lists) : e.evidence_status} />],
    [label("primary_source_consulted"), <Value value={e.primary_source_consulted} />],
    [
      "Cita / extracto probatorio",
      <>
        {!e.has_chunk && e.verifier_passage && <span className="help">Tal como la escribiste:</span>}
        <blockquote className="passage">{e.quote}</blockquote>
      </>,
    ],
  ];
  if (e.verifier_passage) {
    rows.push([
      `Pasaje encontrado por el verificador · parecido ${percent(e.verifier_similarity ?? 0)}`,
      <blockquote className="passage">{e.verifier_passage}</blockquote>,
    ]);
  }
  rows.push(
    ["Página / párrafo", <PageBadge label={pageLabel(e)} pages={e.pages} pdfPage={e.pdf_page_start} />],
    [label("claim"), <Value value={e.claim} />],
    [label("theory_code"), <Value value={code?.category ? `${e.theory_code} · ${code.category}` : e.theory_code} />],
    [label("hypothesis"), <Value value={e.hypothesis} />],
    [label("contrast_doc_id"), <Value value={e.contrast_doc_id} />],
    [label("verification_status"), e.verification_status],
    [label("support_strength"), <Value value={e.support_strength} />],
    [label("epistemic_risk"), <Value value={e.epistemic_risk} />],
    [label("locator"), <Value value={e.locator} />],
    [label("notes"), <Value value={e.notes} />],
  );

  return (
    <section className="panel evidence-detail enter" aria-labelledby={heading}>
      <div className="card-head">
        <h2 id={heading} ref={headingRef} tabIndex={-1}>
          {e.evid_id}
        </h2>
        {e.discarded && <span className="source discarded">Descartada: {e.discard_reason}</span>}
      </div>
      {e.exported_at && <p className="note">Exportada a la matriz el {bogotaTime(e.exported_at)}.</p>}
      {e.ocr_review_pages && e.ocr_review_pages.length > 0 && (
        <p className="ocr-review" role="note">
          <strong>Guardada desde una página con OCR por verificar (PDF {e.ocr_review_pages.join(", ")}).</strong> El OCR
          dejó líneas sin leer en esa página: compara la cita con la imagen del PDF.
        </p>
      )}
      {message && (
        <div className="done" role="status">
          <p>{message.text}</p>
          {message.warnings.map((w) => (
            <p key={w} className="note">
              {w}
            </p>
          ))}
        </div>
      )}

      {mode === "edit" && lists ? (
        <EditForm api={api} lists={lists} documents={documents} evidence={e} onCancel={() => setMode("view")} onApplied={onApplied} />
      ) : (
        <>
          <dl className="fields">
            {rows.map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <div className="actions">
            <PdfButton
              api={api}
              docId={e.doc_id}
              pdfPage={e.pdf_page_start}
              label="Abrir PDF en esa página"
              openWindow={openWindow}
              disabled={hasPdf === false}
            />
            {!e.discarded && lists && (
              <button type="button" className="secondary" onClick={() => setMode("edit")}>
                Editar
              </button>
            )}
            {e.discarded ? (
              <button type="button" className="secondary" onClick={() => setMode("restore")}>
                Restaurar
              </button>
            ) : (
              <button type="button" className="secondary" onClick={() => setMode("discard")}>
                Descartar
              </button>
            )}
          </div>
          {e.discarded && <p className="help">Restáurala para editarla.</p>}
          {mode === "discard" && <DecisionForm kind="discard" api={api} evidence={e} onCancel={() => setMode("view")} onApplied={onApplied} />}
          {mode === "restore" && <DecisionForm kind="restore" api={api} evidence={e} onCancel={() => setMode("view")} onApplied={onApplied} />}
        </>
      )}

      <h3>Historial</h3>
      {e.history && e.history.length > 0 ? (
        <ol className="history" aria-label="Historial">
          {e.history.map((h, i) => (
            <li key={`${h.action}-${h.at}-${i}`}>
              {historyText(h, lists)} · {h.username ?? "sin usuario"} · {bogotaTime(h.at)}
            </li>
          ))}
        </ol>
      ) : (
        <p className="muted">Sin decisiones registradas todavía.</p>
      )}
    </section>
  );
}

function EditForm({
  api, lists, documents, evidence: e, onCancel, onApplied,
}: {
  api: Api;
  lists: Lists;
  documents: DocumentSummary[] | null;
  evidence: Evidence;
  onCancel: () => void;
  onApplied: (result: EvidenceResult, text: string) => Promise<void>;
}) {
  const original = fieldsFromEvidence(e);
  const [values, setValues] = useState<EvidenceFields>(original);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const formRef = useRef<HTMLFormElement>(null);
  // «Editar» desaparece al abrir el formulario: el foco pasa a su primer campo.
  useEffect(() => {
    formRef.current?.querySelector<HTMLElement>("input, select, textarea")?.focus();
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    const changes = changedFields(original, values);
    if (Object.keys(changes).length === 0) {
      setError("No cambiaste nada.");
      return;
    }
    busy.current = true;
    setSaving(true);
    setError(null);
    try {
      const result = await api.patch<EvidenceResult>(`/evidences/${encodeURIComponent(e.evid_id)}`, changes);
      const names = result.changed.map((n) => fieldLabel(n, lists)).join(", ");
      await onApplied(result, `Cambios guardados en ${e.evid_id}: ${names}.`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  return (
    <form ref={formRef} className="edit-form" onSubmit={submit} noValidate aria-label={`Editar ${e.evid_id}`}>
      <div className="locked">
        <p className="help">
          La cita, el DOC_ID y las páginas no se editan (trazabilidad): si están mal, descarta la evidencia y guarda otra.
        </p>
        <p className="field-name">Cita / extracto probatorio · {e.doc_id}</p>
        <blockquote className="passage">{e.quote}</blockquote>
        <PageBadge label={pageLabel(e)} pages={e.pages} pdfPage={e.pdf_page_start} />
      </div>
      <EvidenceFieldsForm
        lists={lists}
        values={values}
        onChange={(name: FieldName, value: string) => setValues((v) => ({ ...v, [name]: value }))}
        mode="edit"
        documents={documents}
      />
      {error && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="primary" aria-disabled={saving || undefined}>
          Guardar cambios
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

function DecisionForm({
  kind, api, evidence: e, onCancel, onApplied,
}: {
  kind: "discard" | "restore";
  api: Api;
  evidence: Evidence;
  onCancel: () => void;
  onApplied: (result: EvidenceResult, text: string) => Promise<void>;
}) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const discard = kind === "discard";
  const fieldId = `${kind}-${e.evid_id}`;
  const textRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => textRef.current?.focus(), []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    const value = text.trim();
    if (discard && !value) {
      setError("Escribe el motivo del descarte.");
      return;
    }
    busy.current = true;
    setSaving(true);
    setError(null);
    try {
      const path = `/evidences/${encodeURIComponent(e.evid_id)}/${kind}`;
      const body = discard ? { reason: value } : value ? { note: value } : {};
      const result = await api.post<EvidenceResult>(path, body);
      await onApplied(result, discard ? `${e.evid_id} descartada.` : `${e.evid_id} restaurada.`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  return (
    <form className="decision-form" onSubmit={submit} noValidate>
      <label htmlFor={fieldId}>{discard ? "Motivo del descarte" : "Nota (opcional)"}</label>
      <textarea ref={textRef} id={fieldId} rows={3} value={text} onChange={(ev) => setText(ev.target.value)} />
      <p className="help">
        {discard
          ? "La evidencia no se borra: queda descartada, con su EVID_ID, y la decisión pasa al historial."
          : "La evidencia vuelve a las activas; la decisión pasa al historial."}
      </p>
      {error && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="primary" aria-disabled={saving || undefined}>
          {discard ? "Confirmar descarte" : "Confirmar restauración"}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
