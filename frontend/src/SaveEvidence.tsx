// Guardar evidencia (Paso 4, tarea 6): desde un fragmento de la búsqueda (el investigador marca
// el trozo que cita) o desde una aparición del verificador (la cita escrita y su pasaje real).
// La página se ve antes de guardar, con su confianza (R2): una página dudosa nunca se ve segura.
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Api } from "./api";
import { EvidenceFieldsForm } from "./EvidenceFields";
import { EMPTY_FIELDS, fieldsToSave, selectedExcerpt } from "./evidenceLogic";
import { documentName, percent, verdictText } from "./logic";
import { errorText, PageBadge } from "./parts";
import type {
  DocumentSummary,
  EvidenceFields,
  EvidenceResult,
  EvidenceSource,
  FieldName,
  Lists,
  Located,
  PageInfo,
} from "./types";

interface Props {
  api: Api;
  lists: Lists | null;
  listsError: string | null;
  documents: DocumentSummary[] | null;
  source: EvidenceSource;
  onBack: () => void;
  onOpenEvidence: (evidId: string) => void;
}

function Warnings({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <ul className="warnings">
      {items.map((w) => (
        <li key={w} className="note">
          {w}
        </li>
      ))}
    </ul>
  );
}

function unsureWarning(pages: PageInfo[]): string[] {
  return pages.some((p) => !p.is_sure) ? ["Página dudosa: compruébala en el PDF antes de citarla."] : [];
}

export function SaveEvidence({ api, lists, listsError, documents, source, onBack, onOpenEvidence }: Props) {
  const area = useRef<HTMLTextAreaElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const next = useRef<HTMLButtonElement>(null);
  const [located, setLocated] = useState<Located | null>(null);
  const [locating, setLocating] = useState(false);
  const [locateError, setLocateError] = useState<string | null>(null);
  const [values, setValues] = useState<EvidenceFields>(EMPTY_FIELDS);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState<EvidenceResult | null>(null);
  const busy = useRef(false);

  const doc = source.kind === "chunk" ? source.hit : source.match;

  // Al abrir, el foco va al título: el teclado empieza aquí y la pantalla se ve desde arriba.
  useEffect(() => {
    if (document.scrollingElement) document.scrollingElement.scrollTop = 0;
    heading.current?.focus({ preventScroll: true });
  }, []);
  // Al guardar, el formulario se sustituye por la confirmación: el foco pasa a «Ver en Mis evidencias».
  useEffect(() => {
    if (saved) next.current?.focus();
  }, [saved]);

  async function locate(excerpt: string, start: number) {
    if (source.kind !== "chunk" || busy.current) return;
    busy.current = true;
    setLocating(true);
    setLocateError(null);
    try {
      const body = { doc_id: source.hit.doc_id, chunk_index: source.hit.chunk_index, excerpt, start };
      setLocated(await api.post<Located>("/evidences/locate", body));
    } catch (e) {
      setLocated(null);
      setLocateError(errorText(e));
    } finally {
      busy.current = false;
      setLocating(false);
    }
  }

  function useMarked() {
    const el = area.current;
    const marked = el && source.kind === "chunk" ? selectedExcerpt(source.hit.text, el.selectionStart, el.selectionEnd) : null;
    if (!marked) {
      setLocated(null);
      setLocateError("Marca en el fragmento el trozo que citas (con el ratón o con Mayús + flechas) y pulsa «Usar lo marcado».");
      return;
    }
    void locate(marked.excerpt, marked.start);
  }

  function useWhole() {
    if (source.kind !== "chunk") return;
    const whole = selectedExcerpt(source.hit.text, 0, source.hit.text.length);
    if (whole) void locate(whole.excerpt, whole.start);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    const fields = fieldsToSave(values);
    let body: Record<string, unknown>;
    if (source.kind === "chunk") {
      if (!located) return;
      body = { doc_id: located.doc_id, chunk_index: located.chunk_index, excerpt: located.excerpt, start: located.start, fields };
    } else {
      body = { doc_id: source.match.doc_id, quote: source.quote, pdf_page: source.match.pages[0]?.pdf_page, fields };
    }
    busy.current = true;
    setSaving(true);
    setSaveError(null);
    try {
      setSaved(await api.post<EvidenceResult>("/evidences", body));
    } catch (e) {
      setSaveError(errorText(e));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  const set = (name: FieldName, value: string) => setValues((v) => ({ ...v, [name]: value }));
  const ready = source.kind === "quote" || located !== null;

  return (
    <div className="save-evidence">
      <div className="screen-head">
        <button type="button" className="link-back" onClick={onBack}>
          <span aria-hidden="true">← </span>Volver a los resultados
        </button>
        <h1 ref={heading} tabIndex={-1}>
          Guardar evidencia
        </h1>
        <p className="muted">La cita, la página y el localizador se llenan solos. El estatuto, el código y lo demás los decides tú.</p>
      </div>

      <section className="panel" aria-labelledby="source-heading">
        <h2 id="source-heading" className="small-heading">
          {documentName(doc)} <span className="doc-id">{doc.doc_id}</span>
        </h2>

        {source.kind === "chunk" && (
          <div className="excerpt-picker">
            <label htmlFor="chunk-text">Fragmento (marca el trozo que citas)</label>
            <textarea id="chunk-text" ref={area} readOnly rows={7} value={source.hit.text} aria-describedby="chunk-help" />
            <p id="chunk-help" className="help">
              Marca con el ratón, o con Mayús + flechas, el trozo exacto que citas. Solo se guarda texto que está en el fragmento.
            </p>
            {/* Ya guardada, el trozo no se cambia: lo que se ve abajo es lo que quedó guardado. */}
            {!saved && (
              <div className="actions">
                <button type="button" className="primary" onClick={useMarked} aria-disabled={locating || undefined}>
                  Usar lo marcado
                </button>
                <button type="button" className="secondary" onClick={useWhole} aria-disabled={locating || undefined}>
                  Usar todo el fragmento
                </button>
                {locating && <span className="muted">Buscando la página del trozo…</span>}
              </div>
            )}
            {locateError && (
              <p className="alert" role="alert">
                {locateError}
              </p>
            )}
          </div>
        )}
      </section>

      {source.kind === "chunk" && located && (
        <section className="panel quote-panel" aria-label="Cita / extracto probatorio">
          <h2 className="small-heading">Cita / extracto probatorio</h2>
          <blockquote className="passage">{located.excerpt}</blockquote>
          <div className="tags">
            <PageBadge label={located.page_label} pages={located.pages} pdfPage={located.pages[0]?.pdf_page ?? null} />
          </div>
          <Warnings items={located.warnings} />
        </section>
      )}

      {source.kind === "quote" && (
        <section className="panel quote-panel" aria-label="Cita / extracto probatorio">
          <h2 className="small-heading">Cita / extracto probatorio</h2>
          <p className="help">La cita tal como la escribiste:</p>
          <blockquote className="passage">{source.quote}</blockquote>
          <p className="help">Pasaje encontrado por el verificador (se guarda también, como traza):</p>
          <blockquote className="passage">{source.match.passage}</blockquote>
          <div className="tags">
            <PageBadge label={source.match.page_label} pages={source.match.pages} pdfPage={source.match.pages[0]?.pdf_page ?? null} />
            <span className={`verdict verdict-${source.match.verdict_code}`}>
              {`${verdictText(source.match.verdict_code)} · ${percent(source.match.similarity)}`}
            </span>
          </div>
          <Warnings
            items={[
              ...(source.match.verdict_code !== "match"
                ? ["La cita no es idéntica al pasaje: revisa el PDF antes de usarla."]
                : []),
              ...unsureWarning(source.match.pages),
            ]}
          />
        </section>
      )}

      {saved ? (
        <section className="panel verdict-panel verdict-panel-match" role="status">
          <p className="verdict-line">
            <strong>
              Guardada como {saved.evidence.evid_id} · {saved.evidence.page_locator}
            </strong>
          </p>
          <Warnings items={saved.warnings} />
          <div className="actions">
            <button ref={next} type="button" className="primary" onClick={() => onOpenEvidence(saved.evidence.evid_id)}>
              Ver en Mis evidencias
            </button>
          </div>
        </section>
      ) : !lists ? (
        listsError ? (
          <p className="alert" role="alert">
            No se pudieron cargar las listas de la matriz ({listsError}): sin ellas no se puede guardar. Vuelve a intentarlo más tarde.
          </p>
        ) : (
          <p className="muted">Cargando las listas de la matriz…</p>
        )
      ) : (
        <form className="panel" onSubmit={save} noValidate aria-label="Datos de la evidencia">
          <EvidenceFieldsForm lists={lists} values={values} onChange={set} mode="save" documents={documents} />
          {saveError && (
            <p className="alert" role="alert">
              {saveError}
            </p>
          )}
          {ready ? (
            <div className="actions">
              <button type="submit" className="primary" aria-disabled={saving || undefined}>
                Guardar evidencia
              </button>
              {saving && <span className="muted">Guardando…</span>}
            </div>
          ) : (
            <p className="help">Para guardar, marca primero el trozo que citas y pulsa «Usar lo marcado».</p>
          )}
        </form>
      )}
    </div>
  );
}
